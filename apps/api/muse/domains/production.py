from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from muse.domains.common import ConflictDomainError, ValidationDomainError
from muse.domains.content import ApprovalDecision

TemplateId = Literal["shorts_kenburns_clean_v1", "shorts_static_clean_v1"]
MotionPreset = Literal["slow_zoom_in", "slow_zoom_out", "static_center_crop"]

ALLOWED_TEMPLATES: set[str] = {"shorts_kenburns_clean_v1", "shorts_static_clean_v1"}
ALLOWED_MOTIONS: set[str] = {"slow_zoom_in", "slow_zoom_out", "static_center_crop"}


class ManifestOutputSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    container: Literal["mp4"] = "mp4"
    width: Literal[1080] = 1080
    height: Literal[1920] = 1920
    fps: Literal[30] = 30
    video_codec: Literal["libx264"] = "libx264"
    audio_codec: Literal["aac"] = "aac"
    max_duration_ms: int = Field(default=90_000, ge=5_000, le=180_000)


class ManifestSceneCue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence: int = Field(ge=1, le=50)
    start_ms: int = Field(ge=0)
    duration_ms: int = Field(ge=200, le=60_000)
    visual_asset_id: str = Field(min_length=1, max_length=80)
    visual_sha256: str = Field(min_length=64, max_length=64)
    motion_preset: MotionPreset = "slow_zoom_in"


class ManifestAudioCue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence: int = Field(ge=1, le=50)
    start_ms: int = Field(ge=0)
    duration_ms: int = Field(ge=200, le=60_000)
    audio_asset_id: str = Field(min_length=1, max_length=80)
    audio_sha256: str = Field(min_length=64, max_length=64)


class ManifestSubtitleCue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index: int = Field(ge=1)
    start_ms: int = Field(ge=0)
    end_ms: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=120)


class ManifestBgmCue(BaseModel):
    model_config = ConfigDict(extra="forbid")

    audio_asset_id: str = Field(min_length=1, max_length=80)
    audio_sha256: str = Field(min_length=64, max_length=64)
    volume_ratio: float = Field(default=0.14, ge=0.02, le=0.5)


class VideoManifestV1(BaseModel):
    """Immutable validated VideoManifest v1 (SPEC_03 §3 & SPEC_07 §1.2)."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    project_id: str
    skill_version_id: str
    script_revision_id: str
    template_id: TemplateId = "shorts_kenburns_clean_v1"
    output_spec: ManifestOutputSpec = Field(default_factory=ManifestOutputSpec)
    scenes: list[ManifestSceneCue] = Field(min_length=1, max_length=30)
    audio_cues: list[ManifestAudioCue] = Field(min_length=1, max_length=30)
    subtitle_cues: list[ManifestSubtitleCue] = Field(min_length=1, max_length=300)
    bgm_cue: ManifestBgmCue | None = None

    def total_duration_ms(self) -> int:
        return sum(s.duration_ms for s in self.scenes)

    def canonical_sha256(self) -> str:
        raw = json.dumps(self.model_dump(), ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def normalize_tts_vietnamese(narration_text: str) -> str:
    """Expands symbols like % for smoother Vietnamese TTS reading without altering meaning (wf-04)."""
    out = re.sub(r"(\d+)\s*%", r"\1 phần trăm", narration_text)
    out = out.replace("≠", " khác với ")
    return re.sub(r"\s+", " ", out).strip()


def build_VisualPrompt_9_16(style_prefix: str, visual_intent: str, negative_constraints: str) -> str:
    return (
        f"{style_prefix.strip()}. Scene subject: {visual_intent.strip()}. "
        f"Vertical 9:16 portrait framing, {negative_constraints.strip()}."
    )


def chunk_subtitles_for_scene(
    narration_text: str,
    *,
    scene_start_ms: int,
    scene_duration_ms: int,
    starting_index: int,
    max_words: int = 6,
    max_chars: int = 28,
) -> list[ManifestSubtitleCue]:
    """Deterministically chunks Vietnamese narration into readable safe-zone cues timed proportionally."""
    words = [w for w in narration_text.strip().split() if w]
    if not words:
        return [
            ManifestSubtitleCue(
                index=starting_index,
                start_ms=scene_start_ms,
                end_ms=scene_start_ms + max(scene_duration_ms, 200),
                text="...",
            )
        ]

    chunks: list[str] = []
    cur_words: list[str] = []
    for w in words:
        candidate = " ".join([*cur_words, w])
        if cur_words and (len(cur_words) >= max_words or len(candidate) > max_chars):
            chunks.append(" ".join(cur_words))
            cur_words = [w[:max_chars]]
        else:
            cur_words.append(w[:max_chars])
    if cur_words:
        chunks.append(" ".join(cur_words))

    total_chars = max(sum(len(c) for c in chunks), 1)
    cues: list[ManifestSubtitleCue] = []
    cursor = scene_start_ms
    end_boundary = scene_start_ms + scene_duration_ms

    for idx, chunk_text in enumerate(chunks):
        if idx == len(chunks) - 1:
            cue_end = max(cursor + 100, end_boundary)
        else:
            share = round(scene_duration_ms * (len(chunk_text) / total_chars))
            cue_end = min(end_boundary - (len(chunks) - idx - 1) * 80, max(cursor + 120, cursor + share))
        cues.append(
            ManifestSubtitleCue(
                index=starting_index + idx,
                start_ms=cursor,
                end_ms=cue_end,
                text=chunk_text,
            )
        )
        cursor = cue_end
    return cues


def validate_script_approved_before_production(
    *,
    current_script_revision_id: str | None,
    script_approval: dict[str, Any] | None,
) -> None:
    """Enforces AC-S3-01: Blocks costly asset synthesis, manifest creation, or rendering without valid Script Approval."""
    if not current_script_revision_id:
        raise ConflictDomainError("script_not_approved", "Project has no script revision.")
    if (
        not script_approval
        or script_approval.get("status") != "approved"
        or script_approval.get("script_revision_id") != current_script_revision_id
    ):
        raise ConflictDomainError(
            "script_not_approved",
            "Current script revision must have an active 'approved' Script Approval before production or rendering.",
        )


def validate_manifest_integrity(
    manifest: VideoManifestV1,
    *,
    assets_by_id: dict[str, dict[str, Any]],
    max_video_duration_ms: int = 90_000,
) -> None:
    """Enforces wf-05 & SPEC_03 §4.1: contiguous cues, asset existence, SHA-256 match, safe relative paths, rights_basis."""
    if manifest.template_id not in ALLOWED_TEMPLATES:
        raise ValidationDomainError("disallowed_template", f"Template '{manifest.template_id}' is not in allowlist.")

    if len(manifest.scenes) != len(manifest.audio_cues):
        raise ValidationDomainError("manifest_cue_mismatch", "scenes count must equal audio_cues count.")

    cursor_ms = 0
    for idx, (sc, ac) in enumerate(zip(manifest.scenes, manifest.audio_cues), start=1):
        if sc.sequence != idx or ac.sequence != idx:
            raise ValidationDomainError("manifest_sequence_gap", f"Non-contiguous cue sequence at {idx}.")
        if sc.start_ms != cursor_ms or ac.start_ms != cursor_ms:
            raise ValidationDomainError("manifest_timing_gap", f"Cue #{idx} start_ms must equal {cursor_ms}.")
        if sc.duration_ms != ac.duration_ms:
            raise ValidationDomainError("manifest_duration_mismatch", f"Scene/audio duration mismatch at #{idx}.")
        if sc.motion_preset not in ALLOWED_MOTIONS:
            raise ValidationDomainError("disallowed_motion", f"Motion '{sc.motion_preset}' is not in allowlist.")

        for asset_id, expected_sha, expected_kinds in (
            (sc.visual_asset_id, sc.visual_sha256, {"image", "video"}),
            (ac.audio_asset_id, ac.audio_sha256, {"audio"}),
        ):
            asset = assets_by_id.get(asset_id)
            if not asset:
                raise ValidationDomainError("missing_manifest_asset", f"Referenced asset '{asset_id}' does not exist.")
            if asset["kind"] not in expected_kinds:
                raise ValidationDomainError("wrong_asset_kind", f"Asset '{asset_id}' has unexpected kind '{asset['kind']}'.")
            if asset["sha256"] != expected_sha:
                raise ValidationDomainError("asset_checksum_mismatch", f"Checksum mismatch for asset '{asset_id}'.")
            if not str(asset.get("rights_basis") or "").strip():
                raise ValidationDomainError("missing_asset_rights", f"Asset '{asset_id}' lacks rights_basis.")
            rel = str(asset.get("relative_path") or "")
            if ".." in rel or rel.startswith("/") or ":" in rel:
                raise ValidationDomainError("unsafe_asset_path", f"Asset '{asset_id}' has unsafe relative_path.")

        cursor_ms += sc.duration_ms

    if cursor_ms > min(max_video_duration_ms, manifest.output_spec.max_duration_ms):
        raise ValidationDomainError(
            "duration_exceeds_limit",
            f"Manifest total duration {cursor_ms}ms exceeds limit {max_video_duration_ms}ms.",
        )

    prev_end = 0
    for sub in manifest.subtitle_cues:
        if sub.start_ms < prev_end or sub.end_ms <= sub.start_ms:
            raise ValidationDomainError("invalid_subtitle_timing", f"Subtitle cue #{sub.index} has invalid interval.")
        prev_end = sub.end_ms

    if manifest.bgm_cue is not None:
        bgm_ast = assets_by_id.get(manifest.bgm_cue.audio_asset_id)
        if not bgm_ast:
            raise ValidationDomainError("missing_bgm_asset", f"BGM asset '{manifest.bgm_cue.audio_asset_id}' not found.")
        if bgm_ast["kind"] != "audio":
            raise ValidationDomainError("wrong_bgm_kind", "BGM asset must be of kind 'audio'.")
        if bgm_ast["sha256"] != manifest.bgm_cue.audio_sha256:
            raise ValidationDomainError("bgm_checksum_mismatch", "BGM asset SHA-256 mismatch.")
        if not str(bgm_ast.get("rights_basis") or "").strip():
            raise ValidationDomainError("missing_bgm_rights", "BGM asset lacks rights_basis.")
        rel_bgm = str(bgm_ast.get("relative_path") or "")
        if ".." in rel_bgm or rel_bgm.startswith("/") or ":" in rel_bgm:
            raise ValidationDomainError("unsafe_bgm_path", "BGM asset has unsafe relative_path.")


def evaluate_technical_qa(
    probe_result: dict[str, Any],
    *,
    expected_duration_ms: int,
    max_drift_ms: int = 600,
) -> tuple[bool, dict[str, Any]]:
    """Checks 1080x1920 h264 video stream, non-empty aac audio stream, and duration drift."""
    width = int(probe_result.get("width") or 0)
    height = int(probe_result.get("height") or 0)
    vcodec = str(probe_result.get("video_codec") or "")
    acodec = str(probe_result.get("audio_codec") or "")
    actual_ms = int(probe_result.get("duration_ms") or 0)
    has_audio = bool(probe_result.get("has_audio"))
    drift_ms = abs(actual_ms - expected_duration_ms)

    checks = {
        "dimensions_9_16_1080x1920": width == 1080 and height == 1920,
        "video_codec_h264": vcodec == "h264",
        "audio_stream_present_aac": has_audio and acodec == "aac",
        "duration_within_tolerance": actual_ms > 0 and drift_ms <= max_drift_ms,
    }
    passed = all(checks.values())
    return passed, {
        "passed": passed,
        "width": width,
        "height": height,
        "video_codec": vcodec,
        "audio_codec": acodec,
        "expected_duration_ms": expected_duration_ms,
        "actual_duration_ms": actual_ms,
        "drift_ms": drift_ms,
        "max_drift_ms": max_drift_ms,
        "checks": checks,
    }


def validate_final_approval_guard(
    *,
    requested_artifact_id: str,
    latest_artifact: dict[str, Any] | None,
    requested_render_hash: str,
    requested_metadata_revision: int,
    current_metadata_revision: int,
    decision: ApprovalDecision,
    qa_confirmed: bool,
    rights_passed: bool,
) -> None:
    if not latest_artifact:
        raise ConflictDomainError("no_render_artifact", "Project has no rendered MP4 artifact yet.")
    if latest_artifact["id"] != requested_artifact_id:
        raise ConflictDomainError("stale_render_artifact", "Requested render_artifact_id is no longer the latest render.")
    if latest_artifact["render_hash"] != requested_render_hash:
        raise ConflictDomainError("render_hash_mismatch", "Provided render_hash does not match the artifact's SHA-256.")
    if int(current_metadata_revision) != int(requested_metadata_revision):
        raise ConflictDomainError(
            "stale_metadata_revision",
            f"Metadata revision changed: expected {requested_metadata_revision}, current is {current_metadata_revision}.",
        )
    if decision == "approve":
        if latest_artifact["qa_status"] != "passed":
            raise ConflictDomainError("qa_not_passed", "Cannot approve final video when technical/rights QA did not pass.")
        if not rights_passed:
            raise ConflictDomainError("missing_media_rights", "All participating media assets must have valid rights_basis.")
        if not qa_confirmed:
            raise ValidationDomainError("qa_confirmation_required", "Operator must confirm human QA checklist (qa_confirmed=true).")
