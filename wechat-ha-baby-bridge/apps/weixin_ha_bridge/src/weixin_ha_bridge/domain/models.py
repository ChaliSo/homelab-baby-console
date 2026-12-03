from dataclasses import dataclass
from enum import StrEnum


class UserRole(StrEnum):
    ADMIN = "admin"
    CAREGIVER = "caregiver"
    VIEWER = "viewer"


@dataclass(frozen=True, slots=True)
class AuthenticatedUser:
    wechat_id: str
    role: UserRole
