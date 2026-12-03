import httpx
from pydantic import ValidationError

from weixin_ha_bridge.domain.router_config import PublishedRouterConfig


class RouterConfigUnavailable(Exception):
    pass


class HttpRouterConfigClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        path: str,
        timeout_seconds: float,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._path = path.lstrip("/")
        self._client = httpx.AsyncClient(
            base_url=base_url.rstrip("/") + "/",
            headers={"Authorization": f"Token {token}"},
            timeout=timeout_seconds,
            transport=transport,
        )

    async def fetch_published(self) -> PublishedRouterConfig:
        try:
            response = await self._client.get(self._path)
            response.raise_for_status()
            return PublishedRouterConfig.model_validate(response.json())
        except (httpx.HTTPError, ValueError, ValidationError) as exc:
            raise RouterConfigUnavailable(
                "published router config is unavailable or invalid"
            ) from exc

    async def aclose(self) -> None:
        await self._client.aclose()
