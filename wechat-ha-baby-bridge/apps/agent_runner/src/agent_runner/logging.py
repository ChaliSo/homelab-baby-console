import json
import logging
import re
import sys

REDACTED_FIELDS = frozenset(
    {
        "authorization",
        "access_token",
        "context_token",
        "cookie",
        "baby_buddy_token",
        "ha_token",
        "antigravity_credentials",
        "question",
        "context",
        "content",
        "text",
    }
)


class JsonRedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        for field in REDACTED_FIELDS:
            message = re.sub(
                rf"(?i)([\"']?{re.escape(field)}[\"']?\s*[:=]\s*)"
                r"(?:\"[^\"]*\"|'[^']*'|[^\s,;}]+)",
                r"\1[REDACTED]",
                message,
            )
        message = re.sub(r"(?i)(Bearer\s+)[^\s,;]+", r"\1[REDACTED]", message)
        return json.dumps(
            {
                "time": self.formatTime(record),
                "level": record.levelname,
                "logger": record.name,
                "message": message,
            },
            ensure_ascii=False,
        )


def configure_logging(level: str) -> None:
    """Configure JSON logs and redact credentials or family conversation fields."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonRedactingFormatter())
    logging.basicConfig(level=level, handlers=[handler], force=True)
