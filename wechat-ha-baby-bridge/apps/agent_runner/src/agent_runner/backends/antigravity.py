import asyncio
import os
import shutil
from pathlib import Path

from agent_runner.domain.ports import AgentBackend


class AgentBackendError(Exception):
    def __init__(self, code: str, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


SYSTEM_CONSTRAINTS = (
    "You are a careful, evidence-aware parenting information assistant for infant and "
    "toddler feeding, sleep, development, and everyday safety. You are not a doctor and "
    "must not diagnose or replace professional care.\n"
    "Use supplied family context only for personalization. If no relevant family record "
    "exists, still answer from general parenting knowledge, clearly state uncertainty, "
    "and never invent age, allergies, medical history, or records.\n"
    "Never access files, run tools, suggest shell commands, propose JSON plans, "
    "or claim that a record was written.\n"
    "Return concise plain text only and follow the exact Chinese section headings requested."
)


class AntigravityCliBackend(AgentBackend):
    """One fresh, constrained `agy --print --sandbox` process; never resumes sessions."""

    def __init__(
        self,
        workspace: Path,
        auth_env_names: frozenset[str],
        timeout_seconds: float = 45,
        home: Path | None = None,
    ) -> None:
        self.workspace = workspace.resolve()
        self.home = (home or workspace).resolve()
        self.auth_env_names = auth_env_names
        self.timeout_seconds = timeout_seconds

    def _environment(self) -> dict[str, str]:
        allowed = {"PATH", "LANG"} | self.auth_env_names
        environment = {name: value for name, value in os.environ.items() if name in allowed}
        environment["HOME"] = str(self.home)
        return environment

    @staticmethod
    def _plain_text(output: str) -> str:
        cleaned = output.strip()
        if not cleaned or cleaned.startswith(("{", "[")) or "tool_call" in cleaned.lower():
            raise AgentBackendError(
                "unsafe_output", "official CLI did not return acceptable plain text"
            )
        return cleaned

    async def answer(self, question: str, context: str, *, request_id: str) -> str:
        if shutil.which("agy") is None:
            raise AgentBackendError(
                "cli_unavailable", "official Antigravity CLI (agy) is not installed"
            )
        self.workspace.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.home.mkdir(mode=0o700, parents=True, exist_ok=True)
        command_prompt = (
            f"{SYSTEM_CONSTRAINTS}\n\nUser question:\n{question}\n\n"
            f"Response policy and minimized context:\n{context}"
        )
        try:
            process = await asyncio.create_subprocess_exec(
                "agy",
                "--sandbox",
                "--print-timeout",
                "45s",
                "--print",
                command_prompt,
                cwd=self.workspace,
                env=self._environment(),
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(
                process.communicate(), timeout=self.timeout_seconds
            )
        except TimeoutError as exc:
            process.kill()
            await process.wait()
            raise AgentBackendError("cli_timeout", "official CLI exceeded 45 second limit") from exc
        if len(stdout) > 65_536 or len(stderr) > 16_384:
            raise AgentBackendError("cli_output_limit", "official CLI output exceeded safety limit")
        if process.returncode != 0:
            detail = stderr.decode("utf-8", errors="replace").lower()
            code = (
                "cli_quota_exhausted"
                if "quota" in detail or "rate limit" in detail
                else "cli_failed"
            )
            raise AgentBackendError(code, "official CLI request failed")
        return self._plain_text(stdout.decode("utf-8", errors="replace"))
