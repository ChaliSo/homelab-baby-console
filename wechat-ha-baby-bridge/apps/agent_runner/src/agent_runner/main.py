import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from agent_runner.api.routes import router
from agent_runner.backends.antigravity import AntigravityCliBackend
from agent_runner.config import Settings
from agent_runner.logging import configure_logging
from homelab_common.errors import ApplicationError
from homelab_common.models import ErrorResponse
from homelab_common.request_id import RequestIdMiddleware, request_id_from


async def application_error_handler(request: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, ApplicationError)
    logging.getLogger(__name__).warning(
        "application_error request_id=%s code=%s", request_id_from(request), exc.code
    )
    return JSONResponse(
        status_code=exc.status_code,
        content=ErrorResponse(
            error=exc.code, message=exc.message, request_id=request_id_from(request)
        ).model_dump(),
    )


def create_app(settings: Settings | None = None, backend: object | None = None) -> FastAPI:
    resolved = settings or Settings()
    configure_logging(resolved.log_level)
    application = FastAPI(title=resolved.app_name)
    application.state.bridge_internal_token = (
        resolved.bridge_internal_token.get_secret_value()
        if resolved.bridge_internal_token
        else None
    )
    application.state.agent_backend = backend or AntigravityCliBackend(
        workspace=Path(resolved.antigravity_workspace),
        auth_env_names=resolved.antigravity_auth_env_names,
        timeout_seconds=resolved.antigravity_timeout_seconds,
        home=Path(resolved.agent_home),
    )
    application.add_middleware(RequestIdMiddleware)
    application.add_exception_handler(ApplicationError, application_error_handler)
    application.include_router(router)
    return application


app = create_app()
