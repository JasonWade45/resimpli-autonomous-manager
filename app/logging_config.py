"""Structured logging with secret redaction."""
from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path

from app.config import Settings

_SECRET_PATTERN = re.compile(
    r"(?i)\b(api[_-]?key|api[_-]?token|access[_-]?token|password|passwd|secret|authorization|cookie|session[_-]?id)\b\s*[:=]\s*[\"']?[^\s,;}]+"
)
_BEARER_PATTERN = re.compile(r"(?i)bearer\s+[\w\-._~+/]+=*")


def redact(text: str) -> str:
    text = _SECRET_PATTERN.sub(lambda m: f"{m.group(1)}=***REDACTED***", text)
    return _BEARER_PATTERN.sub("Bearer ***REDACTED***", text)


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            record.msg = redact(str(record.msg))
            if record.args:
                record.args = tuple(redact(str(a)) if isinstance(a, str) else a for a in record.args)
        except Exception:  # never break logging
            pass
        return True


_CONFIGURED = False


def setup_logging(settings: Settings) -> logging.Logger:
    global _CONFIGURED
    logger = logging.getLogger("resimpli_agent")
    if _CONFIGURED:
        return logger

    logger.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
    logger.propagate = False
    fmt = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%dT%H:%M:%S",
    )

    console = logging.StreamHandler()
    console.setFormatter(fmt)
    console.addFilter(RedactFilter())
    logger.addHandler(console)

    log_file: Path = settings.logs_dir / "agent.log"
    file_handler = RotatingFileHandler(log_file, maxBytes=5_000_000, backupCount=5, encoding="utf-8")
    file_handler.setFormatter(fmt)
    file_handler.addFilter(RedactFilter())
    logger.addHandler(file_handler)

    _CONFIGURED = True
    logger.info("Logging initialized at %s", log_file)
    return logger


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(f"resimpli_agent.{name}")
