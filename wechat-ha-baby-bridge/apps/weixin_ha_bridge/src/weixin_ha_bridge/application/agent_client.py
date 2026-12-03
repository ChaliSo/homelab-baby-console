"""Narrow Bridge-to-Agent HTTP boundary.

Only this adapter knows the agent-runner URL and its internal bearer token.  The
agent process receives a pre-built, minimized context and never Baby Buddy or HA
credentials.
"""

import httpx

from weixin_ha_bridge.application.circuit_breaker import CircuitBreaker, CircuitOpenError
from weixin_ha_bridge.domain.extensions import AgentProvider


class AgentUnavailable(Exception):
    pass


type AgentGateway = AgentProvider


class HttpAgentGateway:
    def __init__(
        self,
        url: str,
        token: str,
        timeout_seconds: float,
        breaker: CircuitBreaker,
        provider_name: str = "antigravity",
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._client = httpx.AsyncClient(
            base_url=url.rstrip("/") + "/",
            timeout=timeout_seconds,
            transport=transport,
        )
        self._token = token
        self._breaker = breaker
        self.provider_name = provider_name

    async def aclose(self) -> None:
        await self._client.aclose()

    async def ask(self, question: str, context: str, *, request_id: str) -> str:
        async def operation() -> str:
            try:
                response = await self._client.post(
                    "ask",
                    headers={"Authorization": f"Bearer {self._token}"},
                    json={
                        "question": question,
                        "context": context,
                        "allow_web_search": False,
                        "request_id": request_id,
                    },
                )
            except httpx.RequestError as exc:
                raise AgentUnavailable("agent runner is unavailable") from exc
            if response.status_code >= 400:
                raise AgentUnavailable("agent runner rejected the request")
            data = response.json()
            answer = data.get("answer") if isinstance(data, dict) else None
            if not isinstance(answer, str):
                raise AgentUnavailable("agent runner response schema changed")
            return answer

        try:
            return await self._breaker.call(operation)
        except CircuitOpenError as exc:
            raise AgentUnavailable("agent circuit is open") from exc


class DisabledAgentGateway:
    async def ask(self, question: str, context: str, *, request_id: str) -> str:
        raise AgentUnavailable("agent runner is not configured")
