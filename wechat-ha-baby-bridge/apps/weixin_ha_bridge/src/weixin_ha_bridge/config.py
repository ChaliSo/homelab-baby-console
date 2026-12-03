from typing import Literal

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    app_name: str = "weixin-ha-bridge"
    log_level: str = "INFO"
    request_timeout_seconds: float = 10.0
    allowed_message_user_ids: frozenset[str] = frozenset()
    allowed_message_user_roles: dict[str, Literal["admin", "caregiver", "viewer"]] = {}
    admin_message_user_id: str | None = None
    # Legacy names remain readable so existing iLink deployments do not break.
    allowed_wechat_user_ids: frozenset[str] = frozenset()
    allowed_wechat_user_roles: dict[str, Literal["admin", "caregiver", "viewer"]] = {}
    database_url: str = "sqlite:///./bridge.db"
    api_rate_limit_per_minute: int = 60
    baby_buddy_base_url: str = "http://babybuddy.invalid"
    baby_buddy_token: SecretStr | None = None
    baby_buddy_child_id: int = 1
    baby_buddy_timeout_seconds: float = 10.0
    baby_buddy_notifications_enabled: bool = False
    baby_buddy_notification_poll_seconds: float = 30.0
    baby_buddy_notification_state_path: str = "./data/baby-buddy-notification-state.json"
    message_writes_enabled: bool = True
    timezone: str = "Asia/Shanghai"
    baby_buddy_feeding_ml_min: float = 10.0
    baby_buddy_feeding_ml_max: float = 500.0
    baby_buddy_temperature_c_min: float = 35.0
    baby_buddy_temperature_c_max: float = 41.0
    feeding_interval_minutes: int = 180
    router_config_enabled: bool = False
    router_config_path: str = "/api/router-config/published/"
    router_config_poll_seconds: float = 30.0
    ha_base_url: str = "http://homeassistant.invalid:8123"
    ha_token: SecretStr | None = None
    ha_webhook_token: SecretStr | None = None
    ha_allowed_entity_ids: frozenset[str] = frozenset()
    message_channel: Literal["fake", "ilink", "telegram", "feishu"] = "fake"
    fake_channel_ingress_token: SecretStr | None = None
    weixin_base_url: str = "https://ilinkai.weixin.qq.com"
    weixin_account_id: str | None = None
    weixin_token: SecretStr | None = None
    weixin_state_key: SecretStr | None = None
    weixin_state_path: str = "./data/weixin-state.enc"
    telegram_bot_token: SecretStr | None = None
    telegram_api_base_url: str = "https://api.telegram.org"
    telegram_state_path: str = "./data/telegram-state.json"
    telegram_poll_timeout_seconds: float = 35.0
    feishu_base_url: str = "https://open.feishu.cn"
    feishu_app_id: str | None = None
    feishu_app_secret: SecretStr | None = None
    feishu_verification_token: SecretStr | None = None
    log_path: str | None = None
    runtime_mode: Literal["development", "production"] = "development"
    agent_provider: Literal["disabled", "antigravity", "openclaw", "hermes"] = "disabled"
    agent_runner_url: str | None = None
    agent_runner_token: SecretStr | None = None
    agent_runner_timeout_seconds: float = 60.0
    settings_admin_token: SecretStr | None = None
    runtime_config_key: SecretStr | None = None
    runtime_config_path: str = "/var/lib/weixin-ha-bridge/runtime-settings.enc"
    admin_wechat_user_id: str | None = None

    model_config = SettingsConfigDict(env_file=".env", env_prefix="BRIDGE_")

    @property
    def effective_allowed_user_ids(self) -> frozenset[str]:
        return self.allowed_message_user_ids or self.allowed_wechat_user_ids

    @property
    def effective_allowed_user_roles(
        self,
    ) -> dict[str, Literal["admin", "caregiver", "viewer"]]:
        return self.allowed_message_user_roles or self.allowed_wechat_user_roles

    @property
    def effective_admin_user_id(self) -> str | None:
        return self.admin_message_user_id or self.admin_wechat_user_id
