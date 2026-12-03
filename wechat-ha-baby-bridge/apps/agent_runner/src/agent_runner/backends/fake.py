"""Test-only Agent backend; production wires AntigravityCliBackend directly."""

from agent_runner.domain.ports import AgentBackend


class FakeAntigravityBackend(AgentBackend):
    def __init__(self, response: str = "受限测试回复。") -> None:
        self.response = response
        self.requests: list[tuple[str, str, str]] = []

    async def answer(self, question: str, context: str, *, request_id: str) -> str:
        self.requests.append((question, context, request_id))
        return self.response
