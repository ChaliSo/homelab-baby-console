from pathlib import Path

import httpx
import pytest
from cryptography.fernet import Fernet
from pydantic import SecretStr

from weixin_ha_bridge.config import Settings
from weixin_ha_bridge.main import create_app
from weixin_ha_bridge.runtime_config import load_runtime_config


@pytest.mark.anyio
async def test_runtime_settings_are_authenticated_and_encrypted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runtime_path = tmp_path / "runtime.enc"
    runtime_key = Fernet.generate_key().decode()
    app = create_app(
        Settings(
            database_url=f"sqlite:///{tmp_path}/bridge.db",
            settings_admin_token=SecretStr("admin-secret"),
            runtime_config_key=SecretStr(runtime_key),
            runtime_config_path=str(runtime_path),
        )
    )
    monkeypatch.setattr("weixin_ha_bridge.api.routes._restart_process", lambda: None)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        unauthorized = await client.get("/api/settings/status")
        applied = await client.post(
            "/api/settings/apply",
            headers={"Authorization": "Bearer admin-secret"},
            json={
                "message_channel": "telegram",
                "telegram_bot_token": "telegram-secret",
            },
        )
    assert unauthorized.status_code == 401
    assert applied.status_code == 200
    assert applied.json() == {"status": "restarting"}
    assert b"telegram-secret" not in runtime_path.read_bytes()
    assert load_runtime_config(str(runtime_path), runtime_key) == {
        "message_channel": "telegram",
        "telegram_bot_token": "telegram-secret",
    }
