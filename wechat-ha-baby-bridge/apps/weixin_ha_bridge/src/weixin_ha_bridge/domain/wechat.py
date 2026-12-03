from dataclasses import dataclass
from typing import Literal

MessageChannel = Literal["fake", "ilink", "telegram", "feishu"]


@dataclass(frozen=True, slots=True)
class InboundTextMessage:
    message_id: str
    sender_id: str
    text: str
    context_token: str = ""
    channel: MessageChannel = "ilink"


@dataclass(frozen=True, slots=True)
class BindingResult:
    accepted: bool
    reason: str
