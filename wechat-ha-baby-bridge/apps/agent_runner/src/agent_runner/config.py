from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "agent-runner"
    log_level: str = "INFO"
    request_timeout_seconds: float = 30.0
    bridge_internal_token: SecretStr | None = None
    antigravity_timeout_seconds: float = 45.0
    antigravity_workspace: str = "./agent-sandbox"
    agent_home: str = "./agent-home"
    antigravity_auth_env_names: frozenset[str] = frozenset()

    model_config = SettingsConfigDict(env_file=".env", env_prefix="AGENT_")
