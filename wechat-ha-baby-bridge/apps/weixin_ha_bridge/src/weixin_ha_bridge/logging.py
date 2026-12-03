import json
import logging
import re
import sys
from logging.handlers import TimedRotatingFileHandler

REDACTED_FIELDS = frozenset(
    {
        "authorization",
        "access_token",
        "context_token",
        "cookie",
        "baby_buddy_token",
        "ha_token",
        "antigravity_credentials",
        "telegram_bot_token",
        "bot_token",
        "app_secret",
        "verification_token",
        "tenant_access_token",
        "question",
        "context",
        "content",
        "text",
    }
)


class JsonRedactingFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        message = record.getMessage()
        # Support JSON and Python-dict key/value rendering without mutating the
        # original LogRecord for any other handlers.
        for field in REDACTED_FIELDS:
            message = re.sub(
                rf"(?i)([\"']?{re.escape(field)}[\"']?\s*[:=]\s*)"
                r"(?:\"[^\"]*\"|'[^']*'|[^\s,;}]+)",
                r"\1[REDACTED]",
                message,
            )
        message = re.sub(r"(?i)(Bearer\s+)[^\s,;]+", r"\1[REDACTED]", message)
        message = re.sub(r"(?i)(api\.telegram\.org/bot)[^/\s]+", r"\1[REDACTED]", message)
        return json.dumps(
            {
                "time": self.formatTime(record),
                "level": record.levelname,
                "logger": record.name,
                "message": message,
            },
            ensure_ascii=False,
        )


def configure_logging(level: str, log_path: str | None = None) -> None:
    """JSON logs rotate daily; file logging is opt-in and keeps 14 days."""
    formatter = JsonRedactingFormatter()
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stdout)]
    if log_path:
        handlers.append(
            TimedRotatingFileHandler(log_path, when="midnight", backupCount=14, encoding="utf-8")
        )
    for handler in handlers:
        handler.setFormatter(formatter)
    logging.basicConfig(level=level, handlers=handlers, force=True)
    # httpx emits complete request URLs at INFO. Telegram embeds credentials in
    # the URL path, so suppress transport access logs in addition to redacting.
    logging.getLogger("httpx").setLevel(logging.WARNING)
