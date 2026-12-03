import hashlib
import json
from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr, ValidationError

from weixin_ha_bridge.adapters.database import create_schema
from weixin_ha_bridge.adapters.router_config import (
    HttpRouterConfigClient,
    RouterConfigUnavailable,
)
from weixin_ha_bridge.config import Settings
from weixin_ha_bridge.domain.router_config import PublishedRouterConfig
from weixin_ha_bridge.main import create_app


def published_document(revision: int = 7) -> dict[str, object]:
    payload = {
        "schema_version": 1,
        "routes": [
            {
                "name": "today-feedings",
                "match_type": "exact",
                "pattern": "今天奶量",
                "target": "today_feedings",
                "priority": 100,
                "enabled": True,
            }
        ],
        "channels": [{"name": "primary", "kind": "fake", "enabled": True}],
        "agents": [{"name": "default", "provider": "disabled", "enabled": False}],
    }
    canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {
        "revision": revision,
        "checksum": hashlib.sha256(canonical.encode()).hexdigest(),
        "schema_version": 1,
        "payload": payload,
        "published_at": "2026-07-29T08:00:00Z",
    }


@pytest.mark.anyio
async def test_http_client_accepts_only_valid_published_schema() -> None:
    document = published_document()

    async def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"] == "Token secret"
        return httpx.Response(200, json=document)

    client = HttpRouterConfigClient(
        "http://baby.test",
        "secret",
        "/api/router-config/published/",
        1,
        transport=httpx.MockTransport(handler),
    )
    loaded = await client.fetch_published()
    await client.aclose()
    assert loaded.revision == 7


def test_schema_rejects_arbitrary_execution_targets() -> None:
    document = published_document()
    document["payload"]["routes"][0]["target"] = "shell"  # type: ignore[index]
    with pytest.raises(ValidationError):
        PublishedRouterConfig.model_validate(document)


@pytest.mark.anyio
async def test_bridge_restart_uses_same_last_known_good(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    document = PublishedRouterConfig.model_validate(published_document())

    class FakeRouterClient:
        unavailable = False

        def __init__(self, *args: object, **kwargs: object) -> None:
            del args, kwargs

        async def fetch_published(self) -> PublishedRouterConfig:
            if self.unavailable:
                raise RouterConfigUnavailable("offline")
            return document

        async def aclose(self) -> None:
            return None

    monkeypatch.setattr("weixin_ha_bridge.main.HttpRouterConfigClient", FakeRouterClient)
    database_url = f"sqlite:///{tmp_path}/bridge.db"
    settings = Settings(
        database_url=database_url,
        baby_buddy_token=SecretStr("secret"),
        router_config_enabled=True,
    )

    first = create_app(settings)
    create_schema(first.state.sessions)
    async with first.router.lifespan_context(first):
        assert first.state.router_config.revision == 7
        assert first.state.router_config_source == "published"

    FakeRouterClient.unavailable = True
    restarted = create_app(settings)
    create_schema(restarted.state.sessions)
    async with restarted.router.lifespan_context(restarted):
        assert restarted.state.ready
        assert restarted.state.router_config.revision == 7
        assert restarted.state.router_config_source == "last-known-good"


@pytest.mark.anyio
async def test_bridge_not_ready_without_published_or_lkg(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class OfflineRouterClient:
        def __init__(self, *args: object, **kwargs: object) -> None:
            del args, kwargs

        async def fetch_published(self) -> PublishedRouterConfig:
            raise RouterConfigUnavailable("offline")

        async def aclose(self) -> None:
            return None

    monkeypatch.setattr("weixin_ha_bridge.main.HttpRouterConfigClient", OfflineRouterClient)
    app = create_app(
        Settings(
            database_url=f"sqlite:///{tmp_path}/bridge.db",
            baby_buddy_token=SecretStr("secret"),
            router_config_enabled=True,
        )
    )
    create_schema(app.state.sessions)
    async with app.router.lifespan_context(app):
        assert not app.state.ready
        assert app.state.router_config is None
