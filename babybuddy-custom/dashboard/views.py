# -*- coding: utf-8 -*-
import calendar
import json
import re
from collections import defaultdict
from datetime import date
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.core import signing
from django.db import transaction
from django.http import (
    HttpResponseBadRequest,
    HttpResponseForbidden,
    HttpResponseRedirect,
    JsonResponse,
)
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.db.models import Sum
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.utils.translation import gettext as _
from django.views.generic.base import TemplateView
from django.views.generic.detail import DetailView
from django.views import View

from babybuddy.mixins import LoginRequiredMixin, PermissionRequiredMixin
from core.models import (
    Child,
    DiaperChange,
    Feeding,
    FoodCatalogItem,
    FoodReaction,
    Medication,
    Note,
    Sleep,
    SolidFoodDetail,
    SolidFoodItem,
    Timer,
)
from control_tower.presenters.dashboard import control_tower_context


ACTIVE_SLEEP_MAXIMUM = timezone.timedelta(hours=16)

FOOD_CATEGORY_LABELS = {
    FoodCatalogItem.CATEGORY_VEGETABLE: "蔬菜",
    FoodCatalogItem.CATEGORY_PROTEIN: "肉蛋鱼",
    FoodCatalogItem.CATEGORY_STAPLE: "主食",
    FoodCatalogItem.CATEGORY_FRUIT: "水果",
    FoodCatalogItem.CATEGORY_OTHER: "其他",
}


def default_quick_actions():
    return [
        {"id": "milk", "kind": "milk", "label": "喝奶"},
        {"id": "diaper", "kind": "diaper", "label": "尿片"},
        {"id": "supplement", "kind": "supplement", "label": "保健品"},
        {"id": "solid-food", "kind": "solid_food", "label": "辅食"},
    ]


def quick_action_display(action):
    """Map saved one-tap actions to the matching confirm sheet and presets."""
    item = dict(action)
    kind = item.get("kind")
    if kind in {"formula", "breast_milk"}:
        item["dialog_kind"] = "milk"
        item["preset_amount"] = item.get("value", "")
        item["preset_feeding_type"] = (
            "breast milk" if kind == "breast_milk" else "formula"
        )
    elif kind == "medication":
        item["dialog_kind"] = "supplement"
        item["preset_name"] = item.get("label", "")
    elif kind in {"wet_diaper", "solid_diaper", "mixed_diaper"}:
        item["dialog_kind"] = "diaper"
        item["preset_diaper_type"] = {
            "wet_diaper": "wet",
            "solid_diaper": "solid",
            "mixed_diaper": "mixed",
        }[kind]
    else:
        item["dialog_kind"] = kind
    return item


CARD_METRICS = {
    "feeding_count",
    "feeding_amount",
    "sleep_duration",
    "diaper_count",
    "last_feeding",
    "last_sleep",
    "last_diaper",
}
CARD_PERIODS = {"day", "week", "month"}


def _compact_duration(value):
    """Return a dashboard-friendly duration without seconds."""
    if not value:
        return "暂无记录"
    minutes = max(0, int(value.total_seconds() // 60))
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f"{hours}小时 {minutes}分"
    return f"{minutes}分"


def _relative_time(value, now):
    if not value:
        return "暂无记录"
    minutes = max(0, int((now - timezone.localtime(value)).total_seconds() // 60))
    if minutes < 1:
        return "刚刚"
    if minutes < 60:
        return f"距今 {minutes} 分钟"
    hours, minutes = divmod(minutes, 60)
    if minutes:
        return f"距今 {hours}小时 {minutes}分"
    return f"距今 {hours}小时"


def _display_name(child):
    """Use a natural, short name in the dashboard chrome.

    Baby Buddy currently stores a first and last name.  The getattr calls make
    this presenter compatible with installations that add a nickname or a
    display name without requiring a model change in the upstream project.
    """
    for attribute in ("nickname", "first_name", "given_name", "display_name"):
        value = getattr(child, attribute, "")
        if value and str(value).strip():
            return str(value).strip()
    return str(child)


def _display_number(value, precision=0):
    """Format dashboard statistics without noisy floating point precision."""
    if value is None:
        return "暂无记录"
    rounded = round(float(value), precision)
    if precision:
        return f"{rounded:.{precision}f}".rstrip("0").rstrip(".")
    return f"{rounded:.0f}"


def _active_sleep_timer(child, now):
    """Return a plausible active sleep timer, ignoring stale accidental timers."""
    timer = (
        Timer.objects.filter(child=child, active=True, name__in=("Sleep", "睡眠"))
        .order_by("-start")
        .first()
    )
    if not timer:
        return None
    if now - timezone.localtime(timer.start) > ACTIVE_SLEEP_MAXIMUM:
        return None
    return timer


def _memory_photos(child):
    """Collect existing, user-supplied photos for the optional memory strip."""
    photos, seen = [], set()

    def append_photo(image):
        if not image:
            return
        try:
            url = reverse("control_tower:family-media", kwargs={"path": image.name})
        except (AttributeError, ValueError):
            return
        if url not in seen:
            seen.add(url)
            photos.append({"url": url})

    append_photo(child.picture)
    for note in Note.objects.filter(child=child, image__isnull=False).exclude(image="")[:4]:
        append_photo(note.image)
    return photos


def _dashboard_timeline(child, start, now):
    """Present today’s raw records as concise caregiver-facing events."""
    events = []
    for feeding in Feeding.objects.filter(child=child, start__range=(start, now)).order_by("-end"):
        details = []
        solid_food = getattr(feeding, "solid_food_detail", None)
        if solid_food:
            names = list(solid_food.items.values_list("catalog_item__name", flat=True))
            details.extend(names)
            if solid_food.total_amount_g is not None:
                details.append(f"{solid_food.total_amount_g:g} g")
        elif feeding.amount:
            details.append(f"{feeding.amount:g} ml")
        if feeding.duration.total_seconds() > 0:
            details.append(_("%(start)s–%(end)s") % {"start": timezone.localtime(feeding.start).strftime("%H:%M"), "end": timezone.localtime(feeding.end).strftime("%H:%M")})
        events.append({"time": timezone.localtime(feeding.end), "title": "辅食" if solid_food else "喂奶", "details": " · ".join(details) or "已记录", "href": reverse("core:feeding-update", args=[feeding.id]), "record_id": feeding.id, "icon": "feeding", "kind": "feeding"})
    for change in DiaperChange.objects.filter(child=child, time__range=(start, now)).order_by("-time"):
        details = []
        if change.wet:
            details.append("湿尿片")
        if change.solid:
            details.append("有排便")
        events.append({"time": timezone.localtime(change.time), "title": "更换尿片", "details": " · ".join(details) or "已记录", "href": reverse("core:diaperchange-update", args=[change.id]), "record_id": change.id, "icon": "diaperchange", "kind": "diaper"})
    for sleep in Sleep.objects.filter(child=child, start__range=(start, now)).order_by("-end"):
        events.append({"time": timezone.localtime(sleep.end), "title": "睡眠", "details": f"{timezone.localtime(sleep.start).strftime('%H:%M')}–{timezone.localtime(sleep.end).strftime('%H:%M')} · {_compact_duration(sleep.duration)}", "href": reverse("core:sleep-update", args=[sleep.id]), "record_id": sleep.id, "icon": "sleep", "kind": "sleep"})
    for medication in Medication.objects.filter(child=child, time__range=(start, now)).order_by("-time"):
        details = medication.name
        if medication.dosage:
            details += _(" · %(amount)s %(unit)s") % {"amount": medication.dosage, "unit": medication.get_dosage_unit_display()}
        events.append({"time": timezone.localtime(medication.time), "title": "保健品" if medication.kind == Medication.KIND_SUPPLEMENT else "药品", "details": details, "href": reverse("core:medication-update", args=[medication.id]), "record_id": medication.id, "icon": "medication", "kind": "medication"})
    return sorted(events, key=lambda item: item["time"], reverse=True)


def _posted_time(request):
    raw_value = request.POST.get("time", "").strip()
    if not raw_value:
        return timezone.localtime()
    value = parse_datetime(raw_value)
    if value is None:
        raise ValueError("Invalid time")
    if timezone.is_naive(value):
        value = timezone.make_aware(value, timezone.get_current_timezone())
    return value


def default_dashboard_cards():
    return [
        {"id": "feeding-amount", "metric": "feeding_amount", "period": "day", "size": "wide"},
        {"id": "sleep", "metric": "sleep_duration", "period": "day", "size": "normal"},
        {"id": "diapers", "metric": "diaper_count", "period": "day", "size": "normal"},
        {"id": "last-feeding", "metric": "last_feeding", "period": "day", "size": "normal"},
        {"id": "feeding-week", "metric": "feeding_amount", "period": "week", "size": "normal"},
        {"id": "sleep-week", "metric": "sleep_duration", "period": "week", "size": "normal"},
    ]


def valid_dashboard_cards(cards):
    if not isinstance(cards, list) or len(cards) > 12:
        return None
    result, ids = [], set()
    for index, card in enumerate(cards):
        if not isinstance(card, dict):
            return None
        card_id = str(card.get("id", ""))[:50]
        metric, period = card.get("metric"), card.get("period")
        if not card_id or card_id in ids or metric not in CARD_METRICS or period not in CARD_PERIODS:
            return None
        ids.add(card_id)
        result.append({"id": card_id, "metric": metric, "period": period, "size": "wide" if card.get("size") == "wide" else "normal"})
    return result


class Dashboard(LoginRequiredMixin, TemplateView):
    # TODO: Use .card-deck in this template once BS4 is finalized.
    template_name = "dashboard/dashboard.html"

    # Show the overall dashboard or a child dashboard if one Child instance.
    def get(self, request, *args, **kwargs):
        children = Child.objects.count()
        if children == 0:
            return HttpResponseRedirect(reverse("babybuddy:welcome"))
        elif children == 1:
            return HttpResponseRedirect(
                reverse("dashboard:dashboard-child", args={Child.objects.first().slug})
            )
        return super(Dashboard, self).get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super(Dashboard, self).get_context_data(**kwargs)
        context["objects"] = Child.objects.all().order_by(
            "last_name", "first_name", "id"
        )
        return context


class ChildDashboard(PermissionRequiredMixin, DetailView):
    model = Child
    permission_required = ("core.view_child",)
    template_name = "dashboard/child.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["control_tower"] = control_tower_context(self.object)
        context["dashboard_display_name"] = _display_name(self.object)
        context["memory_photos"] = _memory_photos(self.object)
        # The control-tower surface stays category-first: one large touch target
        # opens each confirmation sheet. Saved one-tap presets remain available
        # inside those sheets instead of replacing the four primary categories.
        context["quick_actions_display"] = [
            quick_action_display(action) for action in default_quick_actions()
        ]
        context["food_catalog_groups"] = {
            category: FoodCatalogItem.objects.filter(
                active=True, category=category
            ).prefetch_related("potential_allergens")
            for category in (
                FoodCatalogItem.CATEGORY_VEGETABLE,
                FoodCatalogItem.CATEGORY_PROTEIN,
                FoodCatalogItem.CATEGORY_STAPLE,
                FoodCatalogItem.CATEGORY_FRUIT,
                FoodCatalogItem.CATEGORY_OTHER,
            )
        }
        recent_amounts = Feeding.objects.filter(
            child=self.object,
            type__in=("formula", "breast milk", "fortified breast milk"),
            amount__isnull=False,
        ).order_by("-start").values_list("amount", flat=True)[:30]
        context["milk_amount_options"] = list(
            dict.fromkeys(int(amount) if float(amount).is_integer() else amount for amount in recent_amounts)
        )[:7] or [120, 150, 180, 200, 210]
        context["supplement_names"] = list(
            Medication.objects.filter(
                child=self.object, kind=Medication.KIND_SUPPLEMENT
            )
            .exclude(name="")
            .order_by("name")
            .values_list("name", flat=True)
            .distinct()
        )[:8] or ["维生素D3", "益生菌"]
        context["dashboard_cards"] = self.request.user.settings.dashboard_cards or default_dashboard_cards()
        context["dashboard_cards_json"] = json.dumps(context["dashboard_cards"])
        now = timezone.localtime()
        context["quick_record_default_time"] = now.strftime("%Y-%m-%dT%H:%M")
        context["quick_record_timezone"] = timezone.get_current_timezone_name()
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week = now - timezone.timedelta(days=7)
        today_feedings = Feeding.objects.filter(child=self.object, start__range=(today, now))
        today_sleeps = Sleep.objects.filter(child=self.object, start__range=(today, now))
        today_diapers = DiaperChange.objects.filter(child=self.object, time__range=(today, now))
        last_feeding = Feeding.objects.filter(child=self.object).order_by("-end").first()
        last_diaper = DiaperChange.objects.filter(child=self.object).order_by("-time").first()
        active_sleep = _active_sleep_timer(self.object, now)
        # The control-tower service is the single source of truth for web and
        # Home Assistant sleep sessions. Keep legacy cards aligned with it.
        if context["control_tower"]["sleep"]["active"]:
            active_sleep = Timer.objects.filter(child=self.object, active=True, name__in=("Sleep", "睡眠")).order_by("-start").first()
        today_sleep_duration = today_sleeps.aggregate(total=Sum("duration"))["total"] or timezone.timedelta()
        week_feedings = Feeding.objects.filter(child=self.object, start__range=(week, now))
        week_amount = week_feedings.aggregate(total=Sum("amount"))["total"] or 0
        context["dashboard_status_cards"] = [
            {"title": "最近喂养", "icon": "feeding", "kind": "feeding", "value": timezone.localtime(last_feeding.end).strftime("%H:%M") if last_feeding else "暂无记录", "meta": _relative_time(last_feeding.end, now) if last_feeding else "暂无记录"},
            {"title": "当前睡眠", "icon": "sleep", "kind": "sleep", "value": _compact_duration(now - timezone.localtime(active_sleep.start)) if active_sleep else "未在睡眠", "meta": f"开始于 {timezone.localtime(active_sleep.start).strftime('%H:%M')}" if active_sleep else "暂无记录", "is_text_status": not bool(active_sleep)},
            {"title": "最近尿片", "icon": "diaperchange", "kind": "diaper", "value": timezone.localtime(last_diaper.time).strftime("%H:%M") if last_diaper else "暂无记录", "meta": _relative_time(last_diaper.time, now) if last_diaper else "暂无记录"},
        ]
        context["dashboard_summary_cards"] = [
            {"title": "今日奶量", "icon": "feeding", "kind": "feeding", "value": _display_number(today_feedings.aggregate(total=Sum('amount'))['total'] or 0), "unit": "ml"},
            {"title": "今日睡眠", "icon": "sleep", "kind": "sleep", "value": _compact_duration(today_sleep_duration), "unit": "", "is_empty": not bool(today_sleep_duration)},
            {"title": "今日尿片", "icon": "diaperchange", "kind": "diaper", "value": str(today_diapers.count()), "unit": "次"},
            {"title": "7 日平均奶量", "icon": "feeding", "kind": "feeding", "value": _display_number(week_amount / 7, 1) if week_amount else "暂无记录", "unit": "ml" if week_amount else "", "is_empty": not bool(week_amount)},
        ]
        context["today_timeline"] = _dashboard_timeline(self.object, today, now)
        return context


class SolidFoodCalendar(PermissionRequiredMixin, TemplateView):
    permission_required = ("core.view_child",)
    template_name = "dashboard/solid_food_calendar.html"

    def _selected_child(self):
        children = Child.objects.all().order_by("last_name", "first_name", "id")
        slug = self.request.GET.get("child")
        child = children.filter(slug=slug).first() if slug else children.first()
        return children, child

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        children, child = self._selected_child()
        context.update({"children": children, "object": child, "child": child})
        if child is None:
            return context

        today = timezone.localdate()
        try:
            month_start = date.fromisoformat(
                f"{self.request.GET.get('month', today.strftime('%Y-%m'))}-01"
            )
        except ValueError:
            month_start = today.replace(day=1)
        next_month = (
            month_start.replace(year=month_start.year + 1, month=1)
            if month_start.month == 12
            else month_start.replace(month=month_start.month + 1)
        )
        previous_month = (
            month_start.replace(year=month_start.year - 1, month=12)
            if month_start.month == 1
            else month_start.replace(month=month_start.month - 1)
        )
        month_end = next_month - timezone.timedelta(days=1)
        try:
            selected_date = date.fromisoformat(
                self.request.GET.get("date", today.isoformat())
            )
        except ValueError:
            selected_date = today
        if (
            selected_date.month != month_start.month
            or selected_date.year != month_start.year
        ):
            selected_date = month_start

        all_items = list(
            SolidFoodItem.objects.filter(detail__feeding__child=child)
            .select_related("catalog_item", "detail__feeding")
            .order_by("detail__feeding__start", "position")
        )
        first_dates = {}
        profile_data = {}
        for item in all_items:
            introduced = timezone.localtime(item.detail.feeding.start).date()
            first_dates.setdefault(item.catalog_item_id, introduced)
            profile = profile_data.setdefault(
                item.catalog_item_id,
                {
                    "food": item.catalog_item,
                    "first_date": introduced,
                    "last_date": introduced,
                    "meal_ids": set(),
                },
            )
            profile["first_date"] = min(profile["first_date"], introduced)
            profile["last_date"] = max(profile["last_date"], introduced)
            profile["meal_ids"].add(item.detail_id)

        details = list(
            SolidFoodDetail.objects.filter(
                feeding__child=child,
                feeding__start__date__range=(month_start, month_end),
            )
            .select_related("feeding")
            .prefetch_related("items__catalog_item", "reactions")
            .order_by("feeding__start")
        )
        meals_by_date = defaultdict(list)
        for detail in details:
            local_start = timezone.localtime(detail.feeding.start)
            items = list(detail.items.all())
            meals_by_date[local_start.date()].append(
                {
                    "detail": detail,
                    "time": local_start,
                    "items": items,
                    "name": "＋".join(item.catalog_item.name for item in items),
                    "is_first": any(
                        first_dates.get(item.catalog_item_id) == local_start.date()
                        for item in items
                    ),
                    "has_reaction": bool(list(detail.reactions.all())),
                }
            )

        calendar_weeks = []
        for week in calendar.Calendar(firstweekday=0).monthdatescalendar(
            month_start.year, month_start.month
        ):
            calendar_weeks.append(
                [
                    {
                        "date": day,
                        "day": day.day,
                        "in_month": day.month == month_start.month,
                        "is_today": day == today,
                        "is_selected": day == selected_date,
                        "meals": meals_by_date.get(day, []),
                    }
                    for day in week
                ]
            )

        reactions = list(
            FoodReaction.objects.filter(child=child)
            .select_related("solid_food_detail__feeding")
            .prefetch_related("suspected_items")
            .order_by("-observed_at")
        )
        reaction_counts = defaultdict(int)
        for reaction in reactions:
            for food in reaction.suspected_items.all():
                reaction_counts[food.pk] += 1
        food_profiles = []
        for profile in profile_data.values():
            profile["meal_count"] = len(profile.pop("meal_ids"))
            profile["reaction_count"] = reaction_counts[profile["food"].pk]
            profile["category_label"] = FOOD_CATEGORY_LABELS.get(
                profile["food"].category, "其他"
            )
            food_profiles.append(profile)
        food_profiles.sort(
            key=lambda item: (-item["last_date"].toordinal(), item["food"].name)
        )

        tab = self.request.GET.get("view", "calendar")
        if tab not in {"calendar", "foods", "reactions"}:
            tab = "calendar"
        now = timezone.localtime()
        context.update(
            {
                "active_tab": tab,
                "calendar_weeks": calendar_weeks,
                "month_start": month_start,
                "month_label": f"{month_start.year}年 {month_start.month}月",
                "previous_month": previous_month.strftime("%Y-%m"),
                "next_month": next_month.strftime("%Y-%m"),
                "selected_date": selected_date,
                "selected_weekday": (
                    "周一",
                    "周二",
                    "周三",
                    "周四",
                    "周五",
                    "周六",
                    "周日",
                )[selected_date.weekday()],
                "selected_meals": meals_by_date.get(selected_date, []),
                "food_profiles": food_profiles,
                "reactions": reactions,
                "food_count": len(food_profiles),
                "new_food_count": sum(
                    1
                    for item in food_profiles
                    if month_start <= item["first_date"] <= month_end
                ),
                "month_reaction_count": sum(
                    1
                    for item in reactions
                    if month_start
                    <= timezone.localtime(item.observed_at).date()
                    <= month_end
                ),
                "food_catalog_groups": {
                    category: FoodCatalogItem.objects.filter(
                        active=True, category=category
                    ).order_by("sort_order", "name")
                    for category in FOOD_CATEGORY_LABELS
                },
                "quick_record_default_time": now.strftime("%Y-%m-%dT%H:%M"),
                "quick_record_timezone": timezone.get_current_timezone_name(),
                "solid_food_return_to": "solid-food",
            }
        )
        return context


class SolidFoodReactionCreate(PermissionRequiredMixin, View):
    permission_required = ("core.add_foodreaction",)

    @transaction.atomic
    def post(self, request, slug):
        child = get_object_or_404(Child, slug=slug)
        foods = list(
            FoodCatalogItem.objects.filter(
                active=True, id__in=request.POST.getlist("food_ids")
            )
        )
        if not foods:
            return HttpResponseBadRequest(_("请至少选择一种疑似食材。"))
        severity = request.POST.get("severity", FoodReaction.SEVERITY_MILD)
        if severity not in dict(FoodReaction.SEVERITY_CHOICES):
            return HttpResponseBadRequest(_("反应程度无效。"))
        try:
            observed_at = _posted_time(request)
        except ValueError:
            return HttpResponseBadRequest(_("时间格式无效。"))
        detail = None
        if request.POST.get("detail_id"):
            detail = get_object_or_404(
                SolidFoodDetail,
                pk=request.POST["detail_id"],
                feeding__child=child,
            )
        symptoms = [
            item.strip()
            for item in re.split(r"[、,，]+", request.POST.get("symptoms", ""))
            if item.strip()
        ]
        reaction = FoodReaction.objects.create(
            child=child,
            solid_food_detail=detail,
            observed_at=observed_at,
            severity=severity,
            symptoms=symptoms,
            notes=request.POST.get("notes", "").strip() or None,
        )
        reaction.suspected_items.set(foods)
        messages.success(request, _("食物反应已记录。"))
        return redirect(
            f"{reverse('dashboard:solid-food-calendar')}?child={child.slug}&view=reactions"
        )


class DashboardCardSettings(LoginRequiredMixin, View):
    """Persist an account's card composition without changing Baby Buddy data."""

    def post(self, request, slug):
        get_object_or_404(Child, slug=slug)
        try:
            cards = json.loads(request.POST.get("cards", "[]"))
        except json.JSONDecodeError:
            return HttpResponseBadRequest(_("看板卡片配置格式无效。"))
        cards = valid_dashboard_cards(cards)
        if cards is None:
            return HttpResponseBadRequest(_("看板卡片配置格式无效。"))
        request.user.settings.dashboard_cards = cards
        request.user.settings.save(update_fields=["dashboard_cards"])
        return JsonResponse({"cards": cards})


class DashboardQuickAction(LoginRequiredMixin, View):
    """Record a saved dashboard shortcut without leaving the dashboard."""

    def post(self, request, slug):
        child = get_object_or_404(Child, slug=slug)
        action_id = request.POST.get("action")
        actions = request.user.settings.quick_actions or default_quick_actions()
        action = next((item for item in actions if item.get("id") == action_id), None)
        if not action:
            return HttpResponseBadRequest(_("未找到这个快捷操作。"))

        now = timezone.localtime()
        kind = action.get("kind")
        permission_by_kind = {
            "formula": "core.add_feeding",
            "breast_milk": "core.add_feeding",
            "medication": "core.add_medication",
            "wet_diaper": "core.add_diaperchange",
            "solid_diaper": "core.add_diaperchange",
            "mixed_diaper": "core.add_diaperchange",
        }
        required_permission = permission_by_kind.get(kind)
        if required_permission and not request.user.has_perm(required_permission):
            return HttpResponseForbidden(_("当前账号没有写入权限。"))
        if kind == "formula":
            try:
                amount = float(action.get("value") or 0)
            except (TypeError, ValueError):
                return HttpResponseBadRequest(_("奶量必须是数字。"))
            Feeding.objects.create(child=child, start=now, end=now, type="formula", method="bottle", amount=amount)
        elif kind == "medication":
            Medication.objects.create(child=child, time=now, name=action.get("label") or _("Medication"))
        elif kind == "wet_diaper":
            DiaperChange.objects.create(child=child, time=now, wet=True, solid=False)
        elif kind == "solid_diaper":
            DiaperChange.objects.create(child=child, time=now, wet=False, solid=True)
        elif kind == "mixed_diaper":
            DiaperChange.objects.create(child=child, time=now, wet=True, solid=True)
        elif kind == "breast_milk":
            try:
                amount = float(action.get("value") or 0)
            except (TypeError, ValueError):
                return HttpResponseBadRequest(_("奶量必须是数字。"))
            Feeding.objects.create(child=child, start=now, end=now, type="breast milk", method="bottle", amount=amount)
        else:
            return HttpResponseBadRequest(_("暂不支持这个快捷操作。"))

        messages.success(request, _("%(label)s 已记录。") % {"label": action.get("label")})
        return redirect("dashboard:dashboard-child", slug=child.slug)


class DashboardQuickRecord(LoginRequiredMixin, View):
    """Create a confirmed record from one of the dashboard entry dialogs."""

    @transaction.atomic
    def post(self, request, slug):
        child = get_object_or_404(Child, slug=slug)
        record_type = request.POST.get("record_type", "")
        permission_by_type = {
            "milk": "core.add_feeding",
            "solid_food": "core.add_feeding",
            "diaper": "core.add_diaperchange",
            "supplement": "core.add_medication",
        }
        required_permission = permission_by_type.get(record_type)
        if required_permission and not request.user.has_perm(required_permission):
            return HttpResponseForbidden(_("当前账号没有写入权限。"))
        try:
            when = _posted_time(request)
        except ValueError:
            return HttpResponseBadRequest(_("时间格式无效。"))

        if record_type == "milk":
            amount_unit = request.POST.get("amount_unit", Feeding.AMOUNT_UNIT_ML)
            if amount_unit != Feeding.AMOUNT_UNIT_ML:
                return HttpResponseBadRequest(_("奶量单位必须是 ml。"))
            try:
                amount = Decimal(request.POST.get("amount", ""))
            except InvalidOperation:
                return HttpResponseBadRequest(_("奶量必须是数字。"))
            feeding_type = request.POST.get("feeding_type", "formula")
            if feeding_type not in {"formula", "breast milk", "fortified breast milk"}:
                return HttpResponseBadRequest(_("暂不支持这个奶种。"))
            if not Decimal("0") < amount <= Decimal("1000"):
                return HttpResponseBadRequest(_("奶量应大于 0 且不超过 1000 ml。"))
            created_record = Feeding.objects.create(
                child=child,
                start=when,
                end=when,
                type=feeding_type,
                method="bottle",
                amount=float(amount),
                amount_unit=Feeding.AMOUNT_UNIT_ML,
            )
            label = "奶量"
        elif record_type == "diaper":
            diaper_type = request.POST.get("diaper_type")
            choices = {
                "wet": (True, False),
                "solid": (False, True),
                "mixed": (True, True),
            }
            if diaper_type not in choices:
                return HttpResponseBadRequest(_("请选择尿片类型。"))
            wet, solid = choices[diaper_type]
            created_record = DiaperChange.objects.create(
                child=child, time=when, wet=wet, solid=solid
            )
            label = "换尿片"
        elif record_type == "supplement":
            name = request.POST.get("name", "").strip()
            if not name:
                return HttpResponseBadRequest(_("请填写保健品名称。"))
            raw_dosage = request.POST.get("dosage", "").strip()
            try:
                dosage = float(raw_dosage) if raw_dosage else None
            except ValueError:
                return HttpResponseBadRequest(_("剂量必须是数字。"))
            dosage_unit = request.POST.get("dosage_unit", "")
            allowed_units = {choice[0] for choice in Medication._meta.get_field("dosage_unit").choices}
            if dosage_unit not in allowed_units:
                return HttpResponseBadRequest(_("暂不支持这个剂量单位。"))
            created_record = Medication.objects.create(
                child=child,
                kind=Medication.KIND_SUPPLEMENT,
                name=name[:255],
                dosage=dosage,
                dosage_unit=dosage_unit,
                time=when,
            )
            label = "保健品"
        elif record_type == "solid_food":
            try:
                total_amount = Decimal(request.POST.get("total_amount_g", ""))
            except InvalidOperation:
                return HttpResponseBadRequest(_("辅食总量必须是数字。"))
            if not Decimal("0") < total_amount <= Decimal("2000"):
                return HttpResponseBadRequest(_("辅食总量应大于 0 且不超过 2000 g。"))

            selected_ids = request.POST.getlist("item_ids")
            selected = list(
                FoodCatalogItem.objects.filter(active=True, id__in=selected_ids)
            )
            categories = {
                "new_vegetable": FoodCatalogItem.CATEGORY_VEGETABLE,
                "new_protein": FoodCatalogItem.CATEGORY_PROTEIN,
                "new_staple": FoodCatalogItem.CATEGORY_STAPLE,
                "new_fruit": FoodCatalogItem.CATEGORY_FRUIT,
                "new_other": FoodCatalogItem.CATEGORY_OTHER,
            }
            for field_name, category in categories.items():
                for name in request.POST.get(field_name, "").split("、"):
                    name = name.strip()
                    if not name:
                        continue
                    food = FoodCatalogItem.resolve_name(name, category=category)
                    if food not in selected:
                        selected.append(food)
            new_food_category = request.POST.get(
                "new_food_category", FoodCatalogItem.CATEGORY_OTHER
            )
            if new_food_category not in FOOD_CATEGORY_LABELS:
                return HttpResponseBadRequest(_("新增食材分类无效。"))
            for name in re.split(
                r"[、,，+＋]+", request.POST.get("new_food_names", "")
            ):
                name = name.strip()
                if not name:
                    continue
                food = FoodCatalogItem.resolve_name(
                    name, category=new_food_category
                )
                if food not in selected:
                    selected.append(food)
            if not selected:
                return HttpResponseBadRequest(_("请至少选择或新增一种食材。"))

            feeding = Feeding.objects.create(
                child=child,
                start=when,
                end=when,
                type="solid food",
                method="parent fed",
            )
            created_record = feeding
            detail = SolidFoodDetail.objects.create(
                feeding=feeding,
                total_amount_g=total_amount,
                raw_text="",
                entry_source=SolidFoodDetail.SOURCE_WEB,
                parse_status=SolidFoodDetail.STATUS_CONFIRMED,
            )
            SolidFoodItem.objects.bulk_create(
                [
                    SolidFoodItem(
                        detail=detail,
                        catalog_item=food,
                        category_snapshot=food.category,
                        position=position,
                    )
                    for position, food in enumerate(selected)
                ]
            )
            label = "辅食"
        else:
            return HttpResponseBadRequest(_("暂不支持这个记录类型。"))

        success_message = _("%(label)s已记录。") % {"label": label}
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            undo_token = signing.dumps(
                {
                    "child_id": child.pk,
                    "record_type": record_type,
                    "record_id": created_record.pk,
                },
                salt="dashboard-quick-record-undo",
            )
            return JsonResponse(
                {
                    "message": success_message,
                    "undo_url": reverse(
                        "dashboard:dashboard-quick-record-undo",
                        kwargs={"slug": child.slug},
                    ),
                    "undo_token": undo_token,
                }
            )
        messages.success(request, success_message)
        if request.POST.get("return_to") == "solid-food":
            return redirect(
                f"{reverse('dashboard:solid-food-calendar')}?child={child.slug}"
            )
        return redirect("dashboard:dashboard-child", slug=child.slug)


class DashboardQuickRecordUndo(LoginRequiredMixin, View):
    """Undo a newly created dashboard record using a short-lived signed token."""

    model_by_type = {
        "milk": Feeding,
        "solid_food": Feeding,
        "diaper": DiaperChange,
        "supplement": Medication,
    }

    @transaction.atomic
    def post(self, request, slug):
        child = get_object_or_404(Child, slug=slug)
        try:
            payload = signing.loads(
                request.POST.get("token", ""),
                salt="dashboard-quick-record-undo",
                max_age=120,
            )
        except signing.BadSignature:
            return HttpResponseBadRequest(_("撤销链接已失效。"))
        if payload.get("child_id") != child.pk:
            return HttpResponseBadRequest(_("撤销链接无效。"))
        model = self.model_by_type.get(payload.get("record_type"))
        if model is None:
            return HttpResponseBadRequest(_("撤销链接无效。"))
        record = get_object_or_404(
            model, pk=payload.get("record_id"), child=child
        )
        record.delete()
        return JsonResponse({"message": _("记录已撤销。")})


class DashboardQuickActionSettings(LoginRequiredMixin, View):
    """Save up to fifteen user-managed, one-tap dashboard shortcuts."""

    allowed_kinds = {"formula", "breast_milk", "medication", "wet_diaper", "solid_diaper", "mixed_diaper"}

    def post(self, request, slug):
        child = get_object_or_404(Child, slug=slug)
        actions = []
        for index in range(15):
            kind = request.POST.get(f"quick_{index}_kind", "")
            label = request.POST.get(f"quick_{index}_label", "").strip()
            value = request.POST.get(f"quick_{index}_value", "").strip()
            if not label:
                continue
            if kind not in self.allowed_kinds:
                return HttpResponseBadRequest(_("暂不支持这个快捷操作。"))
            if kind in {"formula", "breast_milk"}:
                try:
                    float(value)
                except ValueError:
                    return HttpResponseBadRequest(_("奶量必须是数字。"))
            actions.append({"id": f"custom-{index}", "kind": kind, "label": label[:80], "value": value[:20]})
        request.user.settings.quick_actions = actions
        request.user.settings.save(update_fields=["quick_actions"])
        messages.success(request, _("快捷操作已更新。"))
        return redirect("dashboard:dashboard-child", slug=child.slug)
