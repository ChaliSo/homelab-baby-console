import json
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from django.conf import settings


class BridgeSettingsError(Exception):
    pass


def bridge_request(path, payload=None):
    if not settings.MESSAGE_BRIDGE_SETTINGS_URL or not settings.MESSAGE_BRIDGE_SETTINGS_TOKEN:
        raise BridgeSettingsError("消息桥设置接口尚未连接。")
    body = None if payload is None else json.dumps(payload).encode()
    request = Request(
        settings.MESSAGE_BRIDGE_SETTINGS_URL.rstrip("/") + path,
        data=body,
        headers={
            "Authorization": "Bearer " + settings.MESSAGE_BRIDGE_SETTINGS_TOKEN,
            "Content-Type": "application/json",
        },
        method="GET" if payload is None else "POST",
    )
    try:
        with urlopen(request, timeout=8) as response:
            return json.loads(response.read())
    except HTTPError as exc:
        try:
            detail = json.loads(exc.read()).get("message")
        except (ValueError, AttributeError):
            detail = None
        raise BridgeSettingsError(detail or "消息桥拒绝了这项设置。") from exc
    except (URLError, TimeoutError, ValueError) as exc:
        raise BridgeSettingsError("消息桥暂时无法连接，请稍后重试。") from exc


def bridge_status():
    try:
        return bridge_request("/api/settings/status")
    except BridgeSettingsError as exc:
        return {"available": False, "error": str(exc)}
