from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any, Literal

from muse.domains.common import ConflictDomainError, ValidationDomainError

PrivacyStatus = Literal["private", "unlisted", "public"]
PublishAttemptStatus = Literal["pending", "uploading", "unknown", "published", "failed", "cancelled"]
OperatorResolution = Literal["confirmed_absent", "confirmed_present"]

BLOCKING_PUBLISH_STATUSES: set[str] = {"pending", "uploading", "unknown", "published"}


def validate_scheduled_publish_at(
    *,
    publish_at: str | None,
    privacy_status: PrivacyStatus,
    now_utc: datetime | None = None,
) -> str | None:
    """Validates YouTube Data API v3 status.publishAt rules (SPEC_07 §1.1)."""
    if publish_at is None or not publish_at.strip():
        return None

    if privacy_status != "private":
        raise ValidationDomainError(
            "invalid_schedule_privacy",
            "Scheduled YouTube publishing (publish_at) requires privacy_status='private' per YouTube Data API v3.",
        )

    raw = publish_at.strip()
    iso_candidate = raw[:-1] + "+00:00" if raw.endswith("Z") else raw
    try:
        parsed = datetime.fromisoformat(iso_candidate)
    except ValueError as exc:
        raise ValidationDomainError("invalid_publish_at", f"publish_at '{raw}' is not valid ISO-8601.") from exc

    if parsed.tzinfo is None:
        raise ValidationDomainError("invalid_publish_at", "publish_at must include explicit UTC timezone offset.")

    parsed_utc = parsed.astimezone(timezone.utc)
    ref_now = now_utc or datetime.now(timezone.utc)
    if parsed_utc < ref_now + timedelta(minutes=5):
        raise ValidationDomainError(
            "invalid_publish_at",
            "publish_at must be at least 5 minutes in the future.",
        )

    return parsed_utc.strftime("%Y-%m-%dT%H:%M:%SZ")


def validate_publish_preflight(
    *,
    requested_approval_id: str,
    final_approval: dict[str, Any] | None,
    artifact: dict[str, Any] | None,
    disk_mp4_sha256: str,
    current_metadata_revision: int,
    metadata: dict[str, Any],
    channel_status: str,
    channel_external_id: str | None,
    token_external_channel_id: str | None,
    existing_attempts: list[dict[str, Any]],
    exclude_attempt_id: str | None = None,
    max_hashtags: int = 5,
) -> None:
    """Enforces wf-06 Double Preflight Gate (SPEC_04 §4): exact final approval, exact hash/revision, owned channel match, zero duplicate attempts."""
    for att in existing_attempts:
        if exclude_attempt_id and att.get("id") == exclude_attempt_id:
            continue
        if att["status"] == "published":
            raise ConflictDomainError("already_published", "Project already has a confirmed published attempt.")
        if att["status"] == "unknown":
            raise ConflictDomainError(
                "publish_unknown_requires_reconcile",
                "An earlier upload attempt ended in 'unknown' state. Reconcile it before starting a new upload.",
            )
        if att["status"] in ("pending", "uploading"):
            raise ConflictDomainError(
                "publish_in_progress",
                "Another upload attempt is currently pending or uploading for this project.",
            )

    if not final_approval or final_approval["status"] != "approved" or final_approval["approval_id"] != requested_approval_id:
        raise ConflictDomainError(
            "final_approval_invalid",
            "Publishing requires an active 'approved' Final Approval matching approval_id.",
        )

    if not artifact or artifact["id"] != final_approval["render_artifact_id"]:
        raise ConflictDomainError("stale_render_artifact", "Final approval does not match the render artifact.")

    expected_hash = str(final_approval["render_hash"])
    if artifact["render_hash"] != expected_hash or disk_mp4_sha256 != expected_hash:
        raise ConflictDomainError("render_hash_mismatch", "MP4 file hash does not match the approved render_hash.")

    if int(current_metadata_revision) != int(final_approval["metadata_revision"]):
        raise ConflictDomainError(
            "metadata_changed_after_approval",
            f"Metadata revision ({current_metadata_revision}) changed after Final Approval ({final_approval['metadata_revision']}).",
        )

    if channel_status != "connected" or not token_external_channel_id:
        raise ConflictDomainError(
            "channel_not_connected",
            "Owned YouTube channel must complete OAuth connection before publishing.",
        )

    if channel_external_id and channel_external_id != token_external_channel_id:
        raise ConflictDomainError(
            "channel_mismatch",
            f"Connected OAuth account channel '{token_external_channel_id}' does not match project channel '{channel_external_id}'.",
        )

    title = str(metadata.get("title") or "").strip()
    if not title or len(title) > 100:
        raise ValidationDomainError("invalid_youtube_title", "YouTube title must be 1..100 characters.")

    tags = metadata.get("tags") or []
    if len(tags) > max_hashtags:
        raise ValidationDomainError(
            "too_many_hashtags",
            f"Metadata has {len(tags)} tags, exceeding wf-06 limit of {max_hashtags}.",
        )
