from typing import Protocol


class AgentBackend(Protocol):
    async def answer(self, question: str, context: str, *, request_id: str) -> str: ...
