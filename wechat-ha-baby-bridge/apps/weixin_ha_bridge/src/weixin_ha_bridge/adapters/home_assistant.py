from typing import Any

import httpx

from homelab_common.errors import ApplicationError
from weixin_ha_bridge.domain.ports import HomeAssistantReadClient


class HomeAssistantReadError(ApplicationError):
    pass


class HttpHomeAssistantReadClient(HomeAssistantReadClient):
    """Read-only HA state adapter; no service-call method exists by design."""

    def __init__(
        self, base_url: str, token: str, allowed_entity_ids: frozenset[str], timeout_seconds: float
    ) -> None:
        self.allowed_entity_ids = allowed_entity_ids
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/") + "/",
            headers={"Authorization": f"Bearer {token}"},
            timeout=timeout_seconds,
        )

    async def aclose(self) -> None:
        await self._client.aclose()

    async def state_of(self, entity_id: str, *, request_id: str) -> str:
        if entity_id not in self.allowed_entity_ids:
            raise ApplicationError("ha_entity_forbidden", "entity is not allowlisted", 403)
        try:
            response = await self._client.get(
                f"api/states/{entity_id}", headers={"X-Request-ID": request_id}
            )
        except httpx.TimeoutException as exc:
            raise HomeAssistantReadError(
                "ha_timeout", "Home Assistant request timed out", 504
            ) from exc
        except httpx.RequestError as exc:
            raise HomeAssistantReadError(
                "ha_unavailable", "Home Assistant network error", 503
            ) from exc
        if response.status_code in {401, 403}:
            raise HomeAssistantReadError(
                "ha_unauthorized", "Home Assistant authorization failed", 502
            )
        if response.status_code == 404:
            raise HomeAssistantReadError("ha_not_found", "Home Assistant entity was not found", 404)
        if response.status_code >= 500:
            raise HomeAssistantReadError("ha_unavailable", "Home Assistant server error", 503)
        if response.status_code >= 400:
            raise HomeAssistantReadError("ha_error", "Home Assistant rejected the read", 502)
        try:
            data: Any = response.json()
        except ValueError as exc:
            raise HomeAssistantReadError(
                "ha_schema_error", "Home Assistant returned invalid JSON", 502
            ) from exc
        state = data.get("state") if isinstance(data, dict) else None
        if not isinstance(state, str):
            raise HomeAssistantReadError(
                "ha_schema_error", "Home Assistant state schema changed", 502
            )
        return state


class FakeHomeAssistantReadClient(HomeAssistantReadClient):
    def __init__(self, states: dict[str, str]) -> None:
        self.states = states

    async def state_of(self, entity_id: str, *, request_id: str) -> str:
        try:
            return self.states[entity_id]
        except KeyError as exc:
            raise ApplicationError(
                "ha_not_found", "Home Assistant entity was not found", 404
            ) from exc
