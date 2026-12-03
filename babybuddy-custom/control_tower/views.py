import json
import mimetypes

from django.contrib.auth.decorators import login_required, permission_required
from django.core.exceptions import ValidationError
from django.contrib import messages
from django.http import FileResponse, Http404, HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods, require_POST

from core.models import Child, DiaperChange, Feeding, Medication, Note, Sleep
from control_tower.services.sleep_service import start_sleep, stop_sleep, update_sleep_start
from control_tower.forms import MemoryPhotoForm
from control_tower.models import MemoryPhoto


def _request_data(request):
    try:
        return json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return None


@login_required
@permission_required("core.add_feeding", raise_exception=True)
@require_POST
def night_feeding(request, slug):
    payload = _request_data(request)
    if payload is None:
        return HttpResponseBadRequest("Invalid JSON.")
    try:
        amount = float(payload.get("amount"))
    except (TypeError, ValueError):
        return HttpResponseBadRequest("A milk amount is required.")
    if not 0 < amount <= 1000:
        return HttpResponseBadRequest("Milk amount is out of range.")
    child = get_object_or_404(Child, slug=slug)
    now = timezone.localtime()
    feeding = Feeding.objects.create(child=child, start=now, end=now, type="formula", method="bottle", amount=amount)
    return JsonResponse({"ok": True, "record_id": feeding.pk})


@login_required
@permission_required("core.add_diaperchange", raise_exception=True)
@require_POST
def night_diaper(request, slug):
    payload = _request_data(request)
    if payload is None:
        return HttpResponseBadRequest("Invalid JSON.")
    kind = payload.get("kind")
    choices = {"wet": (True, False), "solid": (False, True), "mixed": (True, True)}
    if kind not in choices:
        return HttpResponseBadRequest("A diaper type is required.")
    child = get_object_or_404(Child, slug=slug)
    wet, solid = choices[kind]
    diaper = DiaperChange.objects.create(child=child, time=timezone.localtime(), wet=wet, solid=solid)
    return JsonResponse({"ok": True, "record_id": diaper.pk})


@login_required
@permission_required("core.add_timer", raise_exception=True)
@require_POST
def dashboard_sleep_start(request, slug):
    child = get_object_or_404(Child, slug=slug)
    timer, created = start_sleep(child, request.user, source="dashboard")
    return JsonResponse({"active": True, "created": created, "started_at": timer.start.isoformat()})


@login_required
@permission_required(("core.add_sleep", "core.delete_timer"), raise_exception=True)
@require_POST
def dashboard_sleep_stop(request, slug):
    child = get_object_or_404(Child, slug=slug)
    record, stopped = stop_sleep(child, source="dashboard")
    return JsonResponse({"active": False, "stopped": stopped, "record_id": record.pk if record else None})


@login_required
@permission_required("core.change_timer", raise_exception=True)
@require_POST
def dashboard_sleep_update_start(request, slug):
    payload = _request_data(request)
    if payload is None:
        return JsonResponse({"detail": "Invalid JSON."}, status=400)
    try:
        started_at = _local_datetime(payload["started_at"])
        child = get_object_or_404(Child, slug=slug)
        timer, updated = update_sleep_start(child, started_at)
    except (KeyError, TypeError, ValueError, ValidationError) as exc:
        return JsonResponse({"detail": str(exc)}, status=400)
    if not updated:
        return JsonResponse({"detail": "没有进行中的睡眠记录。"}, status=409)
    return JsonResponse({
        "active": True,
        "started_at": timer.start.isoformat(),
        "started_label": timezone.localtime(timer.start).strftime("%H:%M"),
        "started_input": timezone.localtime(timer.start).strftime("%Y-%m-%dT%H:%M"),
    })


@login_required
def family_media(request, path):
    """Serve family photos through Django so NAS media stays authenticated.

    The production reverse proxy owns ``/media/`` and may point it at a
    different filesystem. This route deliberately lives outside that prefix
    and only opens files that are referenced by an approved family model.
    """
    fields = (
        Child.objects.filter(picture=path).values_list("picture", flat=True).first(),
        Note.objects.filter(image=path).values_list("image", flat=True).first(),
        MemoryPhoto.objects.filter(image=path).values_list("image", flat=True).first(),
    )
    stored_name = next((name for name in fields if name), None)
    if not stored_name:
        raise Http404
    field = (
        Child.objects.filter(picture=stored_name).first().picture
        if fields[0]
        else Note.objects.filter(image=stored_name).first().image
        if fields[1]
        else MemoryPhoto.objects.filter(image=stored_name).first().image
    )
    content_type = mimetypes.guess_type(field.name)[0] or "application/octet-stream"
    try:
        return FileResponse(field.open("rb"), content_type=content_type)
    except (FileNotFoundError, OSError):
        raise Http404 from None


@login_required
def memory_photos(request):
    """Let family users add the photos used by the dashboard memory screen."""
    if not request.user.has_perm("core.view_child"):
        return JsonResponse({"detail": "Permission denied."}, status=403)
    children = Child.objects.all().order_by("last_name", "first_name", "id")
    form = MemoryPhotoForm(
        request.POST or None,
        request.FILES or None,
        children=children,
    )
    if request.method == "POST" and form.is_valid():
        photo = form.save()
        messages.success(request, f"已加入照片：{photo.baby}。")
        return redirect("control_tower:memory-photos")
    photos = (
        MemoryPhoto.objects.filter(baby__in=children)
        .select_related("baby")
        .order_by("baby", "sort_order", "-captured_at", "-created_at")
    )
    return render(
        request,
        "control_tower/memory_photos.html",
        {"form": form, "photos": photos, "children": children},
    )


def _local_datetime(value):
    from datetime import datetime
    parsed = datetime.fromisoformat(value)
    if timezone.is_naive(parsed):
        return timezone.make_aware(parsed, timezone.get_current_timezone())
    return parsed


def _record_for(kind, record_id, child):
    models = {"feeding": Feeding, "sleep": Sleep, "diaper": DiaperChange, "medication": Medication}
    model = models.get(kind)
    if not model:
        raise Http404
    return get_object_or_404(model, pk=record_id, child=child)


def _record_payload(kind, record):
    if kind == "feeding":
        return {"title": "喂养记录", "fields": {"time": timezone.localtime(record.start).strftime("%Y-%m-%dT%H:%M"), "amount": record.amount or "", "type": record.type}}
    if kind == "sleep":
        return {"title": "睡眠记录", "fields": {"start": timezone.localtime(record.start).strftime("%Y-%m-%dT%H:%M"), "end": timezone.localtime(record.end).strftime("%Y-%m-%dT%H:%M"), "nap": record.nap}}
    if kind == "diaper":
        return {"title": "尿片记录", "fields": {"time": timezone.localtime(record.time).strftime("%Y-%m-%dT%H:%M"), "type": "mixed" if record.wet and record.solid else "wet" if record.wet else "solid" if record.solid else ""}}
    return {"title": "用药记录", "fields": {"time": timezone.localtime(record.time).strftime("%Y-%m-%dT%H:%M"), "name": record.name, "dosage": record.dosage or "", "dosage_unit": record.dosage_unit}}


@login_required
@require_http_methods(["GET", "POST", "DELETE"])
def timeline_record(request, slug, kind, record_id):
    child = get_object_or_404(Child, slug=slug)
    record = _record_for(kind, record_id, child)
    permission = f"core.{'view' if request.method == 'GET' else 'delete' if request.method == 'DELETE' else 'change'}_{record._meta.model_name}"
    if not request.user.has_perm(permission):
        return JsonResponse({"detail": "Permission denied."}, status=403)
    if request.method == "GET":
        return JsonResponse(_record_payload(kind, record))
    if request.method == "DELETE":
        record.delete()
        return JsonResponse({"ok": True})
    data = _request_data(request)
    if data is None:
        return JsonResponse({"detail": "Invalid JSON."}, status=400)
    try:
        if kind == "feeding":
            start = _local_datetime(data["time"]); record.end += start - record.start; record.start = start; record.amount = float(data["amount"]) if data.get("amount") not in (None, "") else None; record.type = data.get("type", record.type)
        elif kind == "sleep":
            record.start = _local_datetime(data["start"]); record.end = _local_datetime(data["end"]); record.nap = bool(data.get("nap"))
        elif kind == "diaper":
            record.time = _local_datetime(data["time"]); choice = data.get("type"); record.wet, record.solid = choice in ("wet", "mixed"), choice in ("solid", "mixed")
        else:
            record.time = _local_datetime(data["time"]); record.name = str(data.get("name", "")).strip(); record.dosage = float(data["dosage"]) if data.get("dosage") not in (None, "") else None; record.dosage_unit = data.get("dosage_unit", record.dosage_unit)
        record.full_clean(); record.save()
    except (KeyError, TypeError, ValueError, ValidationError) as exc:
        return JsonResponse({"detail": str(exc)}, status=400)
    return JsonResponse({"ok": True, "record": _record_payload(kind, record)})
