import hmac
import logging
from typing import Annotated

from fastapi import APIRouter, Header, Request
from pydantic import BaseModel, ConfigDict, Field

from agent_runner.application.context_builder import RED_FLAGS, ContextBuilder, SafeContext
from agent_runner.backends.antigravity import AgentBackendError
from homelab_common.models import HealthResponse

router = APIRouter()
logger = logging.getLogger(__name__)


class AskRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question: str = Field(min_length=1, max_length=4000)
    context: str = Field(min_length=1, max_length=12_000)
    allow_web_search: bool = False
    request_id: str = Field(min_length=1, max_length=128)


class AskResponse(BaseModel):
    request_id: str
    answer: str


def _internal_auth(request: Request, authorization: Annotated[str | None, Header()] = None) -> None:
    expected = request.app.state.bridge_internal_token
    received = authorization.removeprefix("Bearer ") if authorization else ""
    if expected is None or not hmac.compare_digest(received, expected):
        from homelab_common.errors import ApplicationError

        raise ApplicationError("unauthorized", "internal authentication failed", 401)


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return HealthResponse(service="agent-runner")


@router.post("/ask", response_model=AskResponse)
async def ask(
    payload: AskRequest,
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
) -> AskResponse:
    _internal_auth(request, authorization)
    if payload.allow_web_search:
        from homelab_common.errors import ApplicationError

        raise ApplicationError(
            "web_search_unsupported", "official CLI web-search switch is not confirmed", 422
        )
    # Bridge provides the minimum relevant aggregate.  Re-wrap it in the fixed
    # system constraints here so an internal caller cannot bypass the Agent policy.
    safe_context = SafeContext(
        text=ContextBuilder._redact(payload.context),
        web_query=None,
        medical_urgent=any(flag in payload.question for flag in RED_FLAGS),
    )
    prompt = ContextBuilder.prompt(payload.question, safe_context)
    try:
        answer = await request.app.state.agent_backend.answer(
            payload.question, prompt, request_id=payload.request_id
        )
    except AgentBackendError as exc:
        from homelab_common.errors import ApplicationError

        raise ApplicationError(exc.code, exc.message, 503) from exc
    has_family_context = safe_context.text != "没有与问题相关的家庭记录。"
    checked = ContextBuilder.validate_output(answer, has_family_context=has_family_context)
    if checked is None:
        # Fixed downgrade: never return unsafe/raw model output to Bridge.
        logger.warning("agent output rejected", extra={"output_length": len(answer)})
        checked = "根据家庭记录：暂未生成可安全引用的结论。\n一般参考：请稍后重试或咨询专业人士。"
    return AskResponse(request_id=payload.request_id, answer=checked)
