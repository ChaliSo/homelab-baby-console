# -*- coding: utf-8 -*-
import json
from copy import deepcopy

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth import update_session_auth_hash
from django.contrib.auth.forms import PasswordChangeForm
from django.contrib.auth.views import LogoutView as LogoutViewBase
from django.contrib.messages.views import SuccessMessageMixin
from django.core.exceptions import BadRequest, ValidationError
from django.forms import Form
from django.http import HttpResponseForbidden
from django.middleware.csrf import REASON_BAD_ORIGIN
from django.shortcuts import redirect, render
from django.template import loader
from django.urls import reverse, reverse_lazy
from django.utils import translation
from django.utils.decorators import method_decorator
from django.utils.text import format_lazy
from django.utils.translation import gettext as _, gettext_lazy
from django.views import csrf
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST
from django.views.generic import View
from django.views.generic.base import TemplateView, RedirectView
from django.views.generic.detail import BaseDetailView
from django.views.generic.edit import (
    CreateView,
    DeleteView,
    FormMixin,
    SingleObjectTemplateResponseMixin,
    UpdateView,
)
from django.views.i18n import set_language

from axes.utils import reset
from django_filters.views import FilterView

from babybuddy import forms
from babybuddy.bridge_settings import (
    BridgeSettingsError,
    bridge_request,
    bridge_status,
)
from babybuddy.mixins import LoginRequiredMixin, PermissionRequiredMixin, StaffOnlyMixin
from babybuddy.models import RouterAuditEvent, RouterConfig, RouterRevision
from babybuddy.router_config import payload_diff, simulate_router, validate_router_payload


def csrf_failure(request, reason=""):
    """
    Overrides the 403 CSRF failure template for bad origins in order to provide more
    userful information about how to resolve the issue.
    """

    if (
        "HTTP_ORIGIN" in request.META
        and reason == REASON_BAD_ORIGIN % request.META["HTTP_ORIGIN"]
    ):
        context = {
            "title": _("Forbidden"),
            "main": _("CSRF verification failed. Request aborted."),
            "reason": reason,
            "origin": request.META["HTTP_ORIGIN"],
        }
        template = loader.get_template("error/403_csrf_bad_origin.html")
        return HttpResponseForbidden(template.render(context), content_type="text/html")

    return csrf.csrf_failure(request, reason, "403_csrf.html")


class RootRouter(LoginRequiredMixin, RedirectView):
    """
    Redirects to the site dashboard.
    """

    def get_redirect_url(self, *args, **kwargs):
        self.url = reverse("dashboard:dashboard")
        return super(RootRouter, self).get_redirect_url(self, *args, **kwargs)


class BabyBuddyFilterView(FilterView):
    """
    Disables "strictness" for django-filter. It is unclear from the
    documentation exactly what this does...
    """

    # TODO Figure out the correct way to use this.
    strict = False

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        children = {o.child for o in context["object_list"] if hasattr(o, "child")}
        if len(children) == 1:
            context["unique_child"] = True
        return context


class BabyBuddyPaginatedView(View):
    def get_paginate_by(self, queryset):
        return self.request.user.settings.pagination_count


@method_decorator(csrf_protect, name="dispatch")
@method_decorator(never_cache, name="dispatch")
@method_decorator(require_POST, name="dispatch")
class LogoutView(LogoutViewBase):
    pass


class UserList(StaffOnlyMixin, BabyBuddyFilterView):
    model = get_user_model()
    template_name = "babybuddy/user_list.html"
    ordering = "username"
    paginate_by = 10
    filterset_fields = ("username", "first_name", "last_name", "email")


class UserAdd(StaffOnlyMixin, PermissionRequiredMixin, SuccessMessageMixin, CreateView):
    model = get_user_model()
    template_name = "babybuddy/user_form.html"
    permission_required = ("admin.add_user",)
    form_class = forms.UserAddForm
    success_url = reverse_lazy("babybuddy:user-list")
    success_message = gettext_lazy("User %(username)s added!")


class UserUpdate(
    StaffOnlyMixin, PermissionRequiredMixin, SuccessMessageMixin, UpdateView
):
    model = get_user_model()
    template_name = "babybuddy/user_form.html"
    permission_required = ("admin.change_user",)
    form_class = forms.UserUpdateForm
    success_url = reverse_lazy("babybuddy:user-list")
    success_message = gettext_lazy("User %(username)s updated.")


class UserUnlock(
    StaffOnlyMixin,
    PermissionRequiredMixin,
    SuccessMessageMixin,
    FormMixin,
    SingleObjectTemplateResponseMixin,
    BaseDetailView,
):
    model = get_user_model()
    template_name = "babybuddy/user_confirm_unlock.html"
    permission_required = ("admin.change_user",)
    form_class = Form
    success_message = gettext_lazy("User unlocked.")

    def post(self, request, *args, **kwargs):
        user = self.get_object()
        form = self.get_form()
        if form.is_valid():
            reset(username=user.username)
            return self.form_valid(form)
        else:
            return self.form_invalid(form)

    def get_success_url(self):
        return reverse("babybuddy:user-update", kwargs={"pk": self.kwargs["pk"]})


class UserDelete(
    StaffOnlyMixin, PermissionRequiredMixin, DeleteView, SuccessMessageMixin
):
    model = get_user_model()
    template_name = "babybuddy/user_confirm_delete.html"
    permission_required = ("admin.delete_user",)
    success_url = reverse_lazy("babybuddy:user-list")

    def get_success_message(self, cleaned_data):
        return format_lazy(gettext_lazy("User {user} deleted."), user=self.get_object())


class UserPassword(LoginRequiredMixin, View):
    """
    Handles user password changes.
    """

    form_class = forms.UserPasswordForm
    template_name = "babybuddy/user_password_form.html"

    def get(self, request):
        return render(
            request, self.template_name, {"form": self.form_class(request.user)}
        )

    def post(self, request):
        form = PasswordChangeForm(request.user, request.POST)
        if form.is_valid():
            user = form.save()
            update_session_auth_hash(request, user)
            messages.success(request, _("Password updated."))
        return render(request, self.template_name, {"form": form})


def handle_api_regenerate_request(request) -> bool:
    """
    Checks if the current request contains a request to update the API key
    and if it does, updeates the API key.

    Returns True, if the API-key regenerate request was detected and handled.
    """

    if request.POST.get("api_key_regenerate"):
        request.user.settings.api_key(reset=True)
        messages.success(request, _("User API key regenerated."))
        return True
    return False


class UserSettings(LoginRequiredMixin, View):
    """
    Handles both the User and Settings models.
    Based on this SO answer: https://stackoverflow.com/a/45056835.
    """

    form_user_class = forms.UserForm
    form_settings_class = forms.UserSettingsForm
    template_name = "babybuddy/user_settings_form.html"

    def get(self, request):
        settings = request.user.settings

        return render(
            request,
            self.template_name,
            {
                "form_user": self.form_user_class(instance=request.user),
                "form_settings": self.form_settings_class(instance=settings),
            },
        )

    def post(self, request):
        if handle_api_regenerate_request(request):
            return redirect("babybuddy:user-settings")

        form_user = self.form_user_class(instance=request.user, data=request.POST)
        form_settings = self.form_settings_class(
            instance=request.user.settings, data=request.POST
        )
        if form_user.is_valid() and form_settings.is_valid():
            user = form_user.save(commit=False)
            user_settings = form_settings.save(commit=False)
            user.settings = user_settings
            user.save()
            translation.activate(user.settings.language)
            messages.success(request, _("设置已保存。"))
            translation.deactivate()
            return set_language(request)
        return render(
            request,
            self.template_name,
            {"form_user": form_user, "form_settings": form_settings},
        )


class RouterSettings(StaffOnlyMixin, View):
    template_name = "babybuddy/router_settings.html"
    channel_choices = (
        ("ilink", "微信（iLink）"),
        ("telegram", "Telegram"),
        ("feishu", "飞书"),
        ("fake", "测试通道"),
    )
    agent_choices = (
        ("openclaw", "OpenClaw"),
        ("hermes", "Hermes"),
        ("antigravity", "Antigravity"),
        ("fake", "测试助手"),
        ("disabled", "不连接助手"),
    )
    match_choices = (
        ("exact", "完全一致"),
        ("prefix", "以这句话开头"),
        ("contains", "包含这句话"),
    )
    target_choices = (
        ("today_feedings", "查询今天奶量"),
        ("latest_feeding", "查询最近一次喂奶"),
        ("latest_sleep", "查询上一次睡觉"),
        ("next_feeding", "估算下一次吃奶"),
        ("current_sleep", "查询当前睡眠"),
        ("today_sleep", "查询今天睡眠"),
        ("today_diapers", "查询今天尿片"),
        ("today_status", "查询今天概览"),
        ("help", "显示使用帮助"),
        ("record_feeding", "记录喂奶"),
        ("record_diaper", "记录尿片"),
        ("start_sleep", "开始睡眠"),
        ("end_sleep", "结束睡眠"),
        ("record_temperature", "记录体温"),
        ("agent_question", "交给家庭助手回答"),
    )

    def _context(self, config, **extra):
        published = config.published_revision
        live_bridge = bridge_status()
        live_bridge["available"] = live_bridge.get("available", True)
        extensions = {
            item.get("name"): item
            for item in live_bridge.get("extensions", [])
            if isinstance(item, dict)
        }
        channel = live_bridge.get("channel", {})
        agent = live_bridge.get("agent", {})
        live_bridge["channel_extension"] = extensions.get(
            "channel:" + str(channel.get("kind")), {}
        )
        live_bridge["agent_extension"] = extensions.get(
            "agent:" + str(agent.get("provider")), {}
        )
        context = {
            "router_config": config,
            "draft_json": json.dumps(
                config.draft_payload, ensure_ascii=False, sort_keys=True, indent=2
            ),
            "published_revision": published,
            "revisions": config.revisions.select_related("created_by")[:20],
            "audit_events": RouterAuditEvent.objects.select_related(
                "actor", "revision"
            )[:50],
            "diff": payload_diff(published.payload if published else {}, config.draft_payload),
            "channel_choices": self.channel_choices,
            "agent_choices": self.agent_choices,
            "match_choices": self.match_choices,
            "target_choices": self.target_choices,
            "router_is_live": bool(published),
            "live_bridge": live_bridge,
            "ilink_qr": extra.pop("ilink_qr", None),
        }
        context.update(extra)
        return context

    @staticmethod
    def _named_item(payload, section, name):
        return next(
            (item for item in payload[section] if item["name"] == name),
            None,
        )

    @staticmethod
    def _require_name(request, field, label):
        name = request.POST.get(field, "").strip()
        if not name:
            raise ValidationError(_("%(label)s不能为空。") % {"label": label})
        return name[:64]

    def _apply_simple_action(self, request, config, action):
        payload = deepcopy(config.draft_payload)

        if action == "channel_add":
            name = self._require_name(request, "name", _("来源名称"))
            if self._named_item(payload, "channels", name):
                raise ValidationError(_("已经有同名的消息来源。"))
            payload["channels"].append(
                {
                    "name": name,
                    "kind": request.POST.get("kind", ""),
                    "enabled": request.POST.get("enabled") == "on",
                }
            )
            success = _("消息来源已添加并应用。")
        elif action == "channel_update":
            item = self._named_item(
                payload,
                "channels",
                self._require_name(request, "item_name", _("来源名称")),
            )
            if item is None:
                raise ValidationError(_("找不到这个消息来源。"))
            item["kind"] = request.POST.get("kind", "")
            item["enabled"] = request.POST.get("enabled") == "on"
            success = _("消息来源设置已应用。")
        elif action == "channel_remove":
            name = self._require_name(request, "item_name", _("来源名称"))
            payload["channels"] = [
                item for item in payload["channels"] if item["name"] != name
            ]
            success = _("消息来源已移除。")
        elif action == "agent_add":
            name = self._require_name(request, "name", _("助手名称"))
            if self._named_item(payload, "agents", name):
                raise ValidationError(_("已经有同名的家庭助手。"))
            payload["agents"].append(
                {
                    "name": name,
                    "provider": request.POST.get("provider", ""),
                    "enabled": request.POST.get("enabled") == "on",
                }
            )
            success = _("家庭助手已添加并应用。")
        elif action == "agent_update":
            item = self._named_item(
                payload,
                "agents",
                self._require_name(request, "item_name", _("助手名称")),
            )
            if item is None:
                raise ValidationError(_("找不到这个家庭助手。"))
            item["provider"] = request.POST.get("provider", "")
            item["enabled"] = request.POST.get("enabled") == "on"
            success = _("家庭助手授权已应用。")
        elif action == "agent_remove":
            name = self._require_name(request, "item_name", _("助手名称"))
            payload["agents"] = [
                item for item in payload["agents"] if item["name"] != name
            ]
            success = _("家庭助手已移除。")
        elif action == "route_add":
            pattern = self._require_name(request, "pattern", _("识别文字"))
            used_names = {item["name"] for item in payload["routes"]}
            sequence = len(used_names) + 1
            name = f"rule-{sequence}"
            while name in used_names:
                sequence += 1
                name = f"rule-{sequence}"
            payload["routes"].append(
                {
                    "name": name,
                    "match_type": request.POST.get("match_type", "contains"),
                    "pattern": pattern,
                    "target": request.POST.get("target", ""),
                    "priority": 50,
                    "enabled": request.POST.get("enabled") == "on",
                }
            )
            success = _("自动处理规则已添加并应用。")
        elif action == "route_update":
            item = self._named_item(
                payload,
                "routes",
                self._require_name(request, "item_name", _("规则名称")),
            )
            if item is None:
                raise ValidationError(_("找不到这条自动处理规则。"))
            item["pattern"] = self._require_name(
                request, "pattern", _("识别文字")
            )
            item["match_type"] = request.POST.get("match_type", "")
            item["target"] = request.POST.get("target", "")
            item["enabled"] = request.POST.get("enabled") == "on"
            success = _("自动处理规则已应用。")
        elif action == "route_remove":
            name = self._require_name(request, "item_name", _("规则名称"))
            payload["routes"] = [
                item for item in payload["routes"] if item["name"] != name
            ]
            success = _("自动处理规则已移除。")
        else:
            return None

        config.save_draft(payload, request.user)
        config.publish(request.user)
        messages.success(request, success)
        return redirect("babybuddy:router-settings")

    def get(self, request):
        return render(request, self.template_name, self._context(RouterConfig.load()))

    def post(self, request):
        config = RouterConfig.load()
        action = request.POST.get("action")
        try:
            if action == "bridge_channel_apply":
                kind = request.POST.get("runtime_channel", "")
                payload = {"message_channel": kind}
                if kind == "telegram":
                    payload.update(
                        {
                            "telegram_bot_token": request.POST.get("telegram_bot_token")
                            or None,
                            "telegram_api_base_url": request.POST.get(
                                "telegram_api_base_url"
                            )
                            or "https://api.telegram.org",
                        }
                    )
                elif kind == "feishu":
                    payload.update(
                        {
                            "feishu_app_id": request.POST.get("feishu_app_id") or None,
                            "feishu_app_secret": request.POST.get("feishu_app_secret")
                            or None,
                            "feishu_verification_token": request.POST.get(
                                "feishu_verification_token"
                            )
                            or None,
                            "feishu_base_url": request.POST.get("feishu_base_url")
                            or "https://open.feishu.cn",
                        }
                    )
                bridge_request("/api/settings/apply", payload)
                messages.success(request, _("消息来源已保存，消息桥正在重启并应用。"))
                return redirect("babybuddy:router-settings")

            if action == "bridge_agent_apply":
                bridge_request(
                    "/api/settings/apply",
                    {
                        "agent_provider": request.POST.get("runtime_agent", ""),
                        "agent_runner_url": request.POST.get("agent_runner_url") or None,
                        "agent_runner_token": request.POST.get("agent_runner_token") or None,
                    },
                )
                messages.success(request, _("家庭助手连接已保存，消息桥正在重启并应用。"))
                return redirect("babybuddy:router-settings")

            if action == "bridge_ilink_qr_start":
                result = bridge_request("/api/settings/ilink/qr/start", {})
                request.session["ilink_qr_session_id"] = result["session_id"]
                return render(
                    request,
                    self.template_name,
                    self._context(
                        config,
                        ilink_qr={"url": result["qrcode_url"], "status": "等待扫码"},
                    ),
                )

            if action == "bridge_ilink_qr_status":
                session_id = request.session.get("ilink_qr_session_id")
                if not session_id:
                    raise BridgeSettingsError("二维码会话已过期，请重新生成。")
                result = bridge_request(
                    "/api/settings/ilink/qr/status", {"session_id": session_id}
                )
                if result["status"] == "confirmed":
                    request.session.pop("ilink_qr_session_id", None)
                    messages.success(request, _("微信扫码已确认，消息桥正在切换并重启。"))
                    return redirect("babybuddy:router-settings")
                return render(
                    request,
                    self.template_name,
                    self._context(
                        config,
                        ilink_qr={
                            "url": request.POST.get("qrcode_url", ""),
                            "status": result["status"],
                        },
                    ),
                )

            simple_result = self._apply_simple_action(
                request, config, action
            )
            if simple_result is not None:
                return simple_result

            if action == "rollback":
                revision = RouterRevision.objects.get(
                    config=config, pk=int(request.POST.get("revision_id", "0"))
                )
                config.rollback(revision, request.user)
                messages.success(request, _("路由版本已回滚。"))
                return redirect("babybuddy:router-settings")

            if action == "simulate_simple":
                result = simulate_router(
                    config.draft_payload,
                    request.POST.get("simulation_text", ""),
                )
                return render(
                    request,
                    self.template_name,
                    self._context(
                        config,
                        simulation_text=request.POST.get(
                            "simulation_text", ""
                        ),
                        simulation_result=result,
                    ),
                )

            payload = json.loads(request.POST.get("draft_payload", ""))
            validate_router_payload(payload)
            if action == "simulate":
                result = simulate_router(payload, request.POST.get("simulation_text", ""))
                return render(
                    request,
                    self.template_name,
                    self._context(
                        config,
                        draft_json=json.dumps(
                            payload, ensure_ascii=False, sort_keys=True, indent=2
                        ),
                        simulation_text=request.POST.get("simulation_text", ""),
                        simulation_result=result,
                    ),
                )
            config.save_draft(payload, request.user)
            if action == "publish":
                revision = config.publish(request.user)
                messages.success(
                    request, _("路由版本 %(number)s 已发布。") % {"number": revision.number}
                )
            elif action == "save":
                messages.success(request, _("路由草稿已保存。"))
            else:
                raise ValidationError("unsupported router settings action")
            return redirect("babybuddy:router-settings")
        except (
            BridgeSettingsError,
            json.JSONDecodeError,
            TypeError,
            ValueError,
            ValidationError,
            RouterRevision.DoesNotExist,
        ) as exc:
            message = "; ".join(exc.messages) if isinstance(exc, ValidationError) else str(exc)
            return render(
                request,
                self.template_name,
                self._context(
                    config,
                    draft_json=request.POST.get("draft_payload", ""),
                    simulation_text=request.POST.get("simulation_text", ""),
                    router_error=message,
                ),
                status=400,
            )


class UserAddDevice(LoginRequiredMixin, View):
    form_user_class = forms.UserForm
    template_name = "babybuddy/user_add_device.html"
    qr_code_template = "babybuddy/login_qr_code.txt"

    def get(self, request):
        # Assemble qr_code json-data. For Home Assistant ingress support, we
        # also need to extract the ingress_session token to allow an external
        # app to authenticate with home assistant so it can reach baby buddy
        session_cookies = {}
        if request.is_homeassistant_ingress_request:
            session_cookies["ingress_session"] = request.COOKIES.get("ingress_session")

        qr_code_response = render(
            request,
            self.qr_code_template,
            {"session_cookies": json.dumps(session_cookies)},
        )
        qr_code_data = qr_code_response.content.decode().strip()

        # Now that the qr_code json-data is assembled, we can pass the json
        # structure as data to the user_add_device - template where it will
        # be converted into a qr-code.
        return render(
            request,
            self.template_name,
            {
                "form_user": self.form_user_class(instance=request.user),
                "qr_code_data": qr_code_data,
            },
        )

    def post(self, request):
        if handle_api_regenerate_request(request):
            return redirect("babybuddy:user-add-device")
        else:
            raise BadRequest()


class Welcome(LoginRequiredMixin, TemplateView):
    """
    Basic introduction to Baby Buddy (meant to be shown when no data is in the
    database).
    """

    template_name = "babybuddy/welcome.html"
