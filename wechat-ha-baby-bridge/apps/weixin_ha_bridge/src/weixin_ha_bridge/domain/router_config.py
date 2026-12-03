import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class StrictRouterModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class RouteRule(StrictRouterModel):
    name: str = Field(min_length=1, max_length=64)
    match_type: Literal["exact", "prefix", "contains"]
    pattern: str = Field(min_length=1, max_length=128)
    target: Literal[
        "today_feedings",
        "latest_feeding",
        "latest_sleep",
        "next_feeding",
        "current_sleep",
        "today_sleep",
        "today_diapers",
        "today_status",
        "help",
        "record_feeding",
        "record_diaper",
        "start_sleep",
        "end_sleep",
        "record_temperature",
        "agent_question",
    ]
    priority: int = Field(ge=0, le=1000)
    enabled: bool


class ChannelRule(StrictRouterModel):
    name: str = Field(min_length=1, max_length=64)
    kind: Literal["fake", "ilink", "telegram", "feishu"]
    enabled: bool


class AgentRule(StrictRouterModel):
    name: str = Field(min_length=1, max_length=64)
    provider: Literal["disabled", "fake", "antigravity", "openclaw", "hermes"]
    enabled: bool


class RouterPayload(StrictRouterModel):
    schema_version: Literal[1]
    routes: list[RouteRule]
    channels: list[ChannelRule]
    agents: list[AgentRule]

    @model_validator(mode="after")
    def no_conflicts(self) -> "RouterPayload":
        names: set[str] = set()
        conflicts: set[tuple[str, str, int]] = set()
        for route in self.routes:
            if route.name in names:
                raise ValueError(f"duplicate route name: {route.name}")
            names.add(route.name)
            if route.enabled:
                key = (route.match_type, route.pattern.strip().casefold(), route.priority)
                if key in conflicts:
                    raise ValueError("conflicting enabled routes")
                conflicts.add(key)
        for collection in (self.channels, self.agents):
            item_names = [item.name for item in collection]
            if len(item_names) != len(set(item_names)):
                raise ValueError("duplicate router config item name")
        return self


class PublishedRouterConfig(StrictRouterModel):
    revision: int = Field(ge=1)
    checksum: str = Field(pattern=r"^[0-9a-f]{64}$")
    schema_version: Literal[1]
    payload: RouterPayload
    published_at: str

    @model_validator(mode="after")
    def checksum_matches(self) -> "PublishedRouterConfig":
        canonical = json.dumps(
            self.payload.model_dump(),
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        actual = hashlib.sha256(canonical.encode()).hexdigest()
        if actual != self.checksum:
            raise ValueError("router config checksum does not match payload")
        if self.schema_version != self.payload.schema_version:
            raise ValueError("router config schema versions do not match")
        return self
