from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Literal

from muse.domains.common import BudgetExceededError, ProviderErrorCode

WorkflowRunStatus = Literal["queued", "running", "succeeded", "failed", "cancelled"]
WorkflowStepStatus = Literal["pending", "running", "succeeded", "failed", "cancelled"]
JobStatus = Literal["queued", "leased", "retry_wait", "succeeded", "failed", "cancelled"]


@dataclass(frozen=True)
class BudgetPolicy:
    per_project_minor: int = 500  # e.g. $5.00 in USD cents default ceiling
    per_run_minor: int = 150      # e.g. $1.50 per single workflow run
    currency: str = "USD"


def check_budget_preflight(
    *,
    estimated_cost_minor: int,
    spent_in_run_minor: int,
    policy: BudgetPolicy,
    spent_in_project_minor: int = 0,
) -> None:
    """Blocks paid provider execution before network I/O if ceilings would be exceeded."""
    if policy.per_run_minor <= 0 or policy.per_project_minor <= 0:
        raise BudgetExceededError(
            f"Budget ceiling is set to 0 {policy.currency}; paid provider execution is blocked."
        )
    if spent_in_run_minor + estimated_cost_minor > policy.per_run_minor:
        raise BudgetExceededError(
            f"Estimated run cost ({spent_in_run_minor + estimated_cost_minor}) exceeds per_run_minor ({policy.per_run_minor} {policy.currency})."
        )
    if spent_in_project_minor + estimated_cost_minor > policy.per_project_minor:
        raise BudgetExceededError(
            f"Estimated project cost ({spent_in_project_minor + estimated_cost_minor}) exceeds per_project_minor ({policy.per_project_minor} {policy.currency})."
        )


def should_retry_provider_error(error_code: ProviderErrorCode | str, attempt: int, max_attempts: int) -> bool:
    if attempt >= max_attempts:
        return False
    return error_code in ("timeout", "rate_limited", "unavailable")


def compute_backoff_seconds(
    attempt: int,
    *,
    base_seconds: float = 1.0,
    max_seconds: float = 30.0,
    retry_after_seconds: float | None = None,
    deterministic_jitter: float | None = None,
) -> float:
    if retry_after_seconds is not None and retry_after_seconds > 0:
        return min(retry_after_seconds, max_seconds)
    exp = min(base_seconds * (2 ** max(attempt - 1, 0)), max_seconds)
    jitter = deterministic_jitter if deterministic_jitter is not None else random.uniform(0.0, 0.25 * exp)
    return min(exp + jitter, max_seconds)
