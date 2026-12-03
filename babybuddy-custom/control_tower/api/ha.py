import json
import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from core.models import Child
from control_tower.services.sleep_service import start_sleep, stop_sleep


def _payload(request):
    try:
        return json.loads(request.body or "{}")
    except json.JSONDecodeError:
        return {}


def _is_authorized(request):
    if request.method == "GET" and request.user.is_authenticated:
        return True, "dashboard"
    token = settings.CONTROL_TOWER_API_TOKEN
    header = request.headers.get("Authorization", "")
    if token and header.startswith("Bearer ") and secrets.compare_digest(header[7:], token):
        return True, "home_assistant"
    return False, None


def _child_from_request(request, payload):
    child_id = payload.get("baby_id") or payload.get("child_id")
    if child_id:
        return Child.objects.filter(pk=child_id).first()
    slug = payload.get("child_slug")
    return Child.objects.filter(slug=slug).first() if slug else None


def _actor(request):
    return get_user_model().objects.filter(is_active=True, is_superuser=True).order_by("id").first() or get_user_model().objects.filter(is_active=True).order_by("id").first()


def _state(child, source, timer=None, record=None):
    return {
        "active": bool(timer),
        "record_id": record.pk if record else (timer.pk if timer else None),
        "started_at": timer.start.isoformat() if timer else None,
        "ended_at": record.end.isoformat() if record else None,
        "source": source,
        "child_id": child.pk,
    }


@csrf_exempt
@require_http_methods(["GET"])
def status(request):
    authorized, source = _is_authorized(request)
    if not authorized:
        return JsonResponse({"detail": "Unauthorized."}, status=401)
    child = _child_from_request(request, request.GET)
    if not child:
        return JsonResponse({"detail": "Baby not found."}, status=404)
    from control_tower.services.sleep_service import get_active_sleep

    return JsonResponse(_state(child, source, timer=get_active_sleep(child)))


@csrf_exempt
@require_http_methods(["POST"])
def sleep_start(request):
    authorized, source = _is_authorized(request)
    if not authorized:
        return JsonResponse({"detail": "Unauthorized."}, status=401)
    payload = _payload(request)
    child = _child_from_request(request, payload)
    actor = _actor(request)
    if not child or not actor:
        return JsonResponse({"detail": "Baby or actor not found."}, status=404)
    timer, created = start_sleep(child, actor, source=source)
    response = _state(child, source, timer=timer)
    response["created"] = created
    return JsonResponse(response, status=201 if created else 200)


@csrf_exempt
@require_http_methods(["POST"])
def sleep_stop(request):
    authorized, source = _is_authorized(request)
    if not authorized:
        return JsonResponse({"detail": "Unauthorized."}, status=401)
    payload = _payload(request)
    child = _child_from_request(request, payload)
    if not child:
        return JsonResponse({"detail": "Baby not found."}, status=404)
    record, stopped = stop_sleep(child, source=source)
    response = _state(child, source, record=record)
    response["stopped"] = stopped
    return JsonResponse(response)
