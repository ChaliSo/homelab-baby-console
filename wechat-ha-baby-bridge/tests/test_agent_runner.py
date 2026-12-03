from pathlib import Path

import httpx
import pytest
from pydantic import SecretStr

from agent_runner.backends.antigravity import AgentBackendError, AntigravityCliBackend
from agent_runner.backends.fake import FakeAntigravityBackend
from agent_runner.config import Settings
from agent_runner.main import create_app


@pytest.mark.anyio
async def test_ask_requires_internal_token_and_returns_plain_text(tmp_path: Path) -> None:
    fake = FakeAntigravityBackend("根据家庭记录：今天已喂奶。\n一般参考：请继续观察。")
    app = create_app(
        Settings(
            bridge_internal_token=SecretStr("bridge-secret"), antigravity_workspace=str(tmp_path)
        ),
        fake,
    )
    payload = {"question": "宝宝好吗？", "context": "今天已喂奶。", "request_id": "a1"}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        assert (await client.post("/ask", json=payload)).status_code == 401
        response = await client.post(
            "/ask", json=payload, headers={"Authorization": "Bearer bridge-secret"}
        )
        assert response.json() == {
            "request_id": "a1",
            "answer": "根据家庭记录：今天已喂奶。\n一般参考：请继续观察。",
        }
        assert (
            await client.post(
                "/ask",
                json={**payload, "allow_web_search": True},
                headers={"Authorization": "Bearer bridge-secret"},
            )
        ).json()["error"] == "web_search_unsupported"


@pytest.mark.anyio
async def test_real_backend_reports_missing_cli_without_invoking_anything(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("agent_runner.backends.antigravity.shutil.which", lambda _: None)
    backend = AntigravityCliBackend(tmp_path, frozenset(), 45)
    with pytest.raises(AgentBackendError, match="not installed"):
        await backend.answer("q", "c", request_id="r")


@pytest.mark.anyio
async def test_real_backend_passes_prompt_as_print_value(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    captured: tuple[object, ...] = ()

    class Process:
        returncode = 0

        async def communicate(self) -> tuple[bytes, bytes]:
            return b"plain answer", b""

    async def create_process(*args: object, **kwargs: object) -> Process:
        nonlocal captured
        captured = args
        return Process()

    monkeypatch.setattr("agent_runner.backends.antigravity.shutil.which", lambda _: "agy")
    monkeypatch.setattr(
        "agent_runner.backends.antigravity.asyncio.create_subprocess_exec", create_process
    )
    backend = AntigravityCliBackend(tmp_path, frozenset(), 45)

    assert await backend.answer("question", "context", request_id="r") == "plain answer"
    assert captured[:5] == ("agy", "--sandbox", "--print-timeout", "45s", "--print")
    assert isinstance(captured[5], str)
    assert captured[5].endswith(
        "User question:\nquestion\n\nResponse policy and minimized context:\ncontext"
    )
