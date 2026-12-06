from __future__ import annotations

import secrets
from datetime import datetime, timedelta, timezone
from typing import Literal

ProviderErrorCode = Literal[
    "timeout",
    "rate_limited",
    "invalid_output",
    "auth",
    "budget",
    "unavailable",
]


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_now_iso() -> str:
    return utc_now().isoformat()


def utc_plus_seconds_iso(seconds: float) -> str:
    return (utc_now() + timedelta(seconds=seconds)).isoformat()


def new_id(prefix: str) -> str:
    """Generates an opaque sortable-ish prefixed identifier."""
    ts_hex = f"{int(utc_now().timestamp() * 1000):011x}"
    rand_hex = secrets.token_hex(5)
    return f"{prefix}_{ts_hex}{rand_hex}"


class DomainError(Exception):
    """Base typed business error mapped cleanly at API and worker boundaries."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        http_status: int = 400,
        retryable: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.http_status = http_status
        self.retryable = retryable


class NotFoundError(DomainError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(code, message, http_status=404, retryable=False)


class ValidationDomainError(DomainError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(code, message, http_status=422, retryable=False)


class ConflictDomainError(DomainError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(code, message, http_status=409, retryable=False)


class BudgetExceededError(DomainError):
    def __init__(self, message: str) -> None:
        super().__init__("budget", message, http_status=429, retryable=False)


class ProviderCallError(DomainError):
    def __init__(
        self,
        error_code: ProviderErrorCode,
        message: str,
        *,
        retry_after_seconds: float | None = None,
    ) -> None:
        status_map: dict[ProviderErrorCode, int] = {
            "auth": 401,
            "rate_limited": 429,
            "budget": 429,
            "invalid_output": 422,
            "timeout": 504,
            "unavailable": 503,
        }
        retryable = error_code in ("timeout", "rate_limited", "unavailable")
        super().__init__(
            error_code,
            message,
            http_status=status_map[error_code],
            retryable=retryable,
        )
        self.error_code: ProviderErrorCode = error_code
        self.retry_after_seconds = retry_after_seconds
