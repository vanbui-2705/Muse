from __future__ import annotations

import json
import logging
import re
import threading
from contextvars import ContextVar
from datetime import datetime, timezone
from typing import Any

correlation_id_ctx: ContextVar[str] = ContextVar("correlation_id", default="system")

_BEARER_RE = re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-|]+")
_META_KEY_RE = re.compile(r"LLM\|\d+\|[A-Za-z0-9_\-]+")


class SecretRedactor:
    """Thread-safe registry ensuring sensitive secret strings never leak to logs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._secrets: set[str] = set()

    def register(self, secret: str | None) -> None:
        if not secret or len(secret) < 4:
            return
        with self._lock:
            self._secrets.add(secret)

    def scrub_text(self, text: str) -> str:
        if not text:
            return text
        out = _BEARER_RE.sub(r"\1[REDACTED]", text)
        out = _META_KEY_RE.sub("[REDACTED_META_KEY]", out)
        with self._lock:
            secrets_snapshot = sorted(self._secrets, key=len, reverse=True)
        for s in secrets_snapshot:
            if s in out:
                out = out.replace(s, "[REDACTED]")
        return out

    def scrub_obj(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.scrub_text(value)
        if isinstance(value, dict):
            result: dict[str, Any] = {}
            for k, v in value.items():
                if any(tok in str(k).lower() for tok in ("secret", "token", "password", "api_key", "authorization")):
                    result[k] = "[REDACTED]"
                else:
                    result[k] = self.scrub_obj(v)
            return result
        if isinstance(value, (list, tuple)):
            return [self.scrub_obj(x) for x in value]
        return value


GLOBAL_REDACTOR = SecretRedactor()


class StructuredJsonFormatter(logging.Formatter):
    """Formats logs as single-line UTC JSON with correlation_id and automatic redaction."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "correlation_id": getattr(record, "correlation_id", None) or correlation_id_ctx.get(),
            "message": GLOBAL_REDACTOR.scrub_text(record.getMessage()),
        }
        for extra_key in ("job_id", "run_id", "channel_id", "step", "status", "error_code", "duration_ms"):
            val = getattr(record, extra_key, None)
            if val is not None:
                payload[extra_key] = GLOBAL_REDACTOR.scrub_obj(val)
        if record.exc_info:
            payload["exc"] = GLOBAL_REDACTOR.scrub_text(self.formatException(record.exc_info))
        return json.dumps(payload, ensure_ascii=False)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger("muse")
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    if not root.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(StructuredJsonFormatter())
        root.addHandler(handler)
    root.propagate = False
