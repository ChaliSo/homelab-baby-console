import json
import os
from pathlib import Path
from typing import Any

from cryptography.fernet import Fernet, InvalidToken

MANAGED_RUNTIME_FIELDS = {
    "message_channel",
    "weixin_base_url",
    "telegram_bot_token",
    "telegram_api_base_url",
    "feishu_base_url",
    "feishu_app_id",
    "feishu_app_secret",
    "feishu_verification_token",
    "agent_provider",
    "agent_runner_url",
    "agent_runner_token",
}


class RuntimeConfigError(Exception):
    pass


def load_runtime_config(path: str, key: str | None) -> dict[str, Any]:
    target = Path(path)
    if not target.exists():
        return {}
    if not key:
        raise RuntimeConfigError("runtime settings key is missing")
    try:
        payload = json.loads(Fernet(key.encode("ascii")).decrypt(target.read_bytes()))
    except (InvalidToken, OSError, ValueError, TypeError) as exc:
        raise RuntimeConfigError("encrypted runtime settings cannot be read") from exc
    if not isinstance(payload, dict) or set(payload) - MANAGED_RUNTIME_FIELDS:
        raise RuntimeConfigError("runtime settings contain unsupported fields")
    return payload


def save_runtime_config(path: str, key: str | None, updates: dict[str, Any]) -> None:
    if not key:
        raise RuntimeConfigError("runtime settings key is missing")
    if set(updates) - MANAGED_RUNTIME_FIELDS:
        raise RuntimeConfigError("runtime settings contain unsupported fields")
    payload = load_runtime_config(path, key)
    payload.update({name: value for name, value in updates.items() if value is not None})
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    encrypted = Fernet(key.encode("ascii")).encrypt(
        json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
    )
    temporary = target.with_suffix(target.suffix + ".tmp")
    temporary.write_bytes(encrypted)
    os.chmod(temporary, 0o600)
    temporary.replace(target)
    os.chmod(target, 0o600)
