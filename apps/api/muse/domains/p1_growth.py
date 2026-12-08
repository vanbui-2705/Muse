from __future__ import annotations

import re
from typing import Any, Literal
from urllib.parse import urlparse

from pydantic import BaseModel, ConfigDict, Field, field_validator

from muse.domains.common import ValidationDomainError

MetricName = Literal[
    "views",
    "likes",
    "comments",
    "average_view_duration_sec",
    "average_view_percentage",
    "impressions_ctr",
]
SnapshotAvailability = Literal["available", "missing", "error"]
SnapshotSource = Literal["youtube_data_api", "youtube_analytics_api", "manual_import"]
ConfidenceLevel = Literal["low", "medium", "high"]
RecommendationDecision = Literal["accept_as_draft", "reject"]

ALLOWED_RESEARCH_RIGHTS_BASES = {
    "official_youtube_public_api",
    "operator_curated_dataset",
    "owned_channel_export",
}

DEFAULT_OPPORTUNITY_WEIGHTS_V1: dict[str, float] = {
    "audience_fit": 0.35,
    "recent_momentum": 0.25,
    "competition_gap": 0.20,
    "production_feasibility": 0.20,
}


class StrategyRulesV1(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content_pillars: list[str] = Field(..., min_length=1, max_length=10)
    target_cadence_per_week: int = Field(default=3, ge=1, le=21)
    pillar_mix_pct: dict[str, int] = Field(default_factory=dict)
    kpi_targets: list[str] = Field(default_factory=list, max_length=10)
    notes: str = Field(default="", max_length=600)

    @field_validator("content_pillars")
    @classmethod
    def _clean_pillars(cls, val: list[str]) -> list[str]:
        cleaned = [x.strip() for x in val if x.strip()]
        if not cleaned:
            raise ValueError("At least one non-empty content_pillar is required.")
        return cleaned


def normalize_research_dedup_key(*, platform: str, source_ref: str, external_item_id: str | None = None) -> str:
    plat = platform.strip().lower() or "youtube"
    if external_item_id and external_item_id.strip():
        return f"{plat}:{external_item_id.strip().lower()}"

    raw = source_ref.strip()
    if not raw:
        raise ValidationDomainError("missing_source_ref", "Research finding requires a non-empty source_ref.")

    parsed = urlparse(raw)
    if parsed.scheme in ("http", "https"):
        path_clean = re.sub(r"/+$", "", parsed.path.lower())
        query_part = f"?{parsed.query}" if parsed.query else ""
        return f"{plat}:{parsed.netloc.lower()}{path_clean}{query_part}"
    slug = re.sub(r"\s+", "_", raw.lower())
    return f"{plat}:{slug}"


def validate_research_finding_provenance(*, source_ref: str, rights_basis: str, observed_at: str) -> None:
    if not source_ref.strip():
        raise ValidationDomainError("missing_source_ref", "source_ref is required for research findings.")
    if rights_basis.strip() not in ALLOWED_RESEARCH_RIGHTS_BASES:
        raise ValidationDomainError(
            "invalid_research_rights_basis",
            f"rights_basis '{rights_basis}' is not permitted. Allowed: {sorted(ALLOWED_RESEARCH_RIGHTS_BASES)}.",
        )
    if not observed_at.strip():
        raise ValidationDomainError("missing_observed_at", "observed_at timestamp is required for research findings.")


def compute_opportunity_score(
    *,
    components: dict[str, float | None],
    weights_version: str = "1.0.0",
    weights: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Computes explainable Opportunity Score without hidden imputation for missing metrics (RE-02 / AC-S5-02)."""
    active_weights = weights or DEFAULT_OPPORTUNITY_WEIGHTS_V1
    breakdown: dict[str, dict[str, Any]] = {}
    present_weight_sum = 0.0
    weighted_points = 0.0
    missing_keys: list[str] = []

    for key, weight in active_weights.items():
        raw_val = components.get(key)
        if raw_val is None:
            missing_keys.append(key)
            breakdown[key] = {
                "status": "missing",
                "raw_score": None,
                "weight": weight,
                "weighted_contribution": None,
            }
        else:
            val = float(raw_val)
            if val < 0.0 or val > 100.0:
                raise ValidationDomainError(
                    "invalid_component_score",
                    f"Component '{key}' must be in [0, 100] or null; got {val}.",
                )
            present_weight_sum += weight
            contrib = val * weight
            weighted_points += contrib
            breakdown[key] = {
                "status": "available",
                "raw_score": round(val, 2),
                "weight": weight,
                "weighted_contribution": round(contrib, 2),
            }

    if present_weight_sum <= 0.0:
        raise ValidationDomainError(
            "all_components_missing",
            "At least one scoring component must be available to compute an Opportunity Score.",
        )

    normalized_total = round(weighted_points / present_weight_sum, 2)
    missing_count = len(missing_keys)
    if missing_count == 0:
        confidence: ConfidenceLevel = "high"
        explanation = "Đủ 4/4 thành phần dữ liệu chuẩn hóa."
    elif missing_count == 1:
        confidence = "medium"
        explanation = (
            f"Thiếu thành phần ({', '.join(missing_keys)}): giữ nguyên trạng thái missing, "
            "tính trên trọng số hiện có và hạ confidence xuống medium."
        )
    else:
        confidence = "low"
        explanation = (
            f"Thiếu {missing_count} thành phần ({', '.join(missing_keys)}): "
            "hạ confidence xuống low; chỉ dùng làm tín hiệu tham khảo."
        )

    return {
        "weights_version": weights_version,
        "total_score": normalized_total,
        "confidence": confidence,
        "missing_components": missing_keys,
        "available_weight_ratio": round(present_weight_sum, 2),
        "explanation": explanation,
        "breakdown": breakdown,
    }


def cohort_bucket_for_age_hours(age_hours: int) -> str:
    """Separates post maturity windows so fresh uploads are never pooled blindly with mature posts (LE-01)."""
    if age_hours < 24:
        return "under_24h_immature"
    if age_hours <= 72:
        return "window_24h_72h"
    return "window_7d_plus"


def aggregate_analytics_by_cohort(snapshots: list[dict[str, Any]]) -> dict[str, Any]:
    """Aggregates snapshots per (cohort_bucket, metric_name) while strictly enforcing missing != 0 (AN-01)."""
    buckets: dict[str, dict[str, dict[str, Any]]] = {}

    for snap in snapshots:
        bucket = cohort_bucket_for_age_hours(int(snap["age_hours"]))
        metric = str(snap["metric_name"])
        availability = str(snap["availability"])
        raw_val = snap.get("value")

        metric_acc = buckets.setdefault(bucket, {}).setdefault(
            metric,
            {
                "available_values": [],
                "missing_count": 0,
                "error_count": 0,
                "unit": snap.get("unit", ""),
            },
        )
        if availability == "available" and raw_val is not None:
            metric_acc["available_values"].append(float(raw_val))
        elif availability == "missing":
            metric_acc["missing_count"] += 1
        else:
            metric_acc["error_count"] += 1

    summary: dict[str, dict[str, Any]] = {}
    for bucket, metrics_map in buckets.items():
        summary[bucket] = {}
        for metric, acc in metrics_map.items():
            vals: list[float] = acc["available_values"]
            n = len(vals)
            mean_val = round(sum(vals) / n, 3) if n > 0 else None
            summary[bucket][metric] = {
                "sample_size_n": n,
                "mean": mean_val,
                "missing_count": acc["missing_count"],
                "error_count": acc["error_count"],
                "unit": acc["unit"],
            }
    return summary


def synthesize_cohort_recommendations(
    *,
    cohort_summary: dict[str, dict[str, Any]],
    current_skill_rules: dict[str, Any],
    min_samples_for_medium_confidence: int = 5,
) -> list[dict[str, Any]]:
    """Builds conservative hypothesis-framed learning recommendations from mature cohorts only (wf-08 / LE-01)."""
    recommendations: list[dict[str, Any]] = []
    excluded_immature = cohort_summary.get("under_24h_immature", {})
    immature_views_n = excluded_immature.get("views", {}).get("sample_size_n", 0)

    # Prefer window_24h_72h or window_7d_plus; never base recommendations on under_24h_immature!
    chosen_bucket = "window_24h_72h" if "window_24h_72h" in cohort_summary else (
        "window_7d_plus" if "window_7d_plus" in cohort_summary else None
    )

    if chosen_bucket is None:
        return []

    metrics = cohort_summary[chosen_bucket]
    avp = metrics.get("average_view_percentage")
    views = metrics.get("views")
    sample_n = max(
        int((avp or {}).get("sample_size_n", 0)),
        int((views or {}).get("sample_size_n", 0)),
    )
    if sample_n == 0:
        return []

    confidence: ConfidenceLevel = "medium" if sample_n >= min_samples_for_medium_confidence else "low"
    hook_rules = dict(current_skill_rules.get("hook_rules", {}))
    current_max_hook = int(hook_rules.get("max_opening_seconds", 3))
    proposed_hook_sec = (
        max(1, current_max_hook - 1)
        if (avp and avp["mean"] is not None and avp["mean"] < 70.0)
        else current_max_hook
    )

    proposed_rules = dict(current_skill_rules)
    patterns = list(hook_rules.get("preferred_patterns") or ["Câu hỏi trực diện"])
    new_pattern = f"Thử nghiệm {chosen_bucket}: chốt câu mở đầu trong {proposed_hook_sec}s"
    if new_pattern not in patterns and len(patterns) < 5:
        patterns.append(new_pattern)
    hook_rules["max_opening_seconds"] = proposed_hook_sec
    hook_rules["preferred_patterns"] = patterns
    proposed_rules["hook_rules"] = hook_rules

    recommendations.append(
        {
            "confidence": confidence,
            "evidence": {
                "cohort_window": chosen_bucket,
                "sample_size_n": sample_n,
                "excluded_immature_posts_under_24h": immature_views_n,
                "metrics_snapshot": metrics,
                "framing": (
                    "Giả thuyết thử nghiệm tiếp theo (next experiment hypothesis) — mẫu nhỏ, không kết luận nhân quả."
                    if confidence == "low"
                    else "Đề xuất dựa trên nhóm bài đăng cùng cửa sổ tuổi mẫu."
                ),
            },
            "proposed_change": {
                "target": "channel_skill_draft",
                "summary": f"Thử nghiệm tinh chỉnh hook ({proposed_hook_sec}s) dựa trên cohort {chosen_bucket} (n={sample_n}).",
                "proposed_skill_rules": proposed_rules,
            },
        }
    )
    return recommendations
