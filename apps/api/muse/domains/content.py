from __future__ import annotations

import hashlib
import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from muse.domains.channels import ChannelSkillRulesV1
from muse.domains.common import ConflictDomainError, ValidationDomainError

ProjectStatus = Literal[
    "draft",
    "script_review",
    "production",
    "final_review",
    "approved",
    "publishing",
    "published",
    "publish_unknown",
    "failed",
    "cancelled",
]
AssetMode = Literal["generate_image", "manual_upload"]
ApprovalKind = Literal["script", "final"]
ApprovalStatus = Literal["approved", "rejected", "invalidated"]
ApprovalDecision = Literal["approve", "reject"]

_DANGEROUS_SCRIPT_TOKENS = ("ffmpeg ", "cmd.exe", "powershell ", "rm -rf", "/bin/sh", "subprocess.")
_DIGIT_RE = re.compile(r"\d")


class ScriptSceneItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence: int = Field(ge=1, le=50)
    section: str = Field(min_length=1, max_length=80)
    narration_text: str = Field(min_length=2, max_length=1000)
    on_screen_caption_hint: str = Field(default="", max_length=120)
    estimated_seconds: int = Field(default=4, ge=1, le=60)


class ScriptPayloadV1(BaseModel):
    """Structured Shorts script payload v1 (SPEC_02 §3)."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    hook_text: str = Field(min_length=3, max_length=400)
    estimated_total_duration_seconds: int = Field(ge=5, le=180)
    scenes: list[ScriptSceneItem] = Field(min_length=1, max_length=30)

    @model_validator(mode="after")
    def _validate_contiguous_sequences_and_safety(self) -> ScriptPayloadV1:
        expected = list(range(1, len(self.scenes) + 1))
        actual = [s.sequence for s in self.scenes]
        if actual != expected:
            raise ValueError(f"Scene sequences must be contiguous 1..{len(self.scenes)}; got {actual}.")
        dumped = self.model_dump_json().lower()
        for tok in _DANGEROUS_SCRIPT_TOKENS:
            if tok in dumped:
                raise ValueError(f"Forbidden executable command pattern '{tok}' in script.")
        return self


class StoryboardSceneItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sequence: int = Field(ge=1, le=50)
    visual_intent: str = Field(min_length=3, max_length=1000)
    asset_mode: AssetMode = "generate_image"


class ClaimItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(min_length=1, max_length=64)
    scene_sequence: int = Field(ge=1, le=50)
    statement: str = Field(min_length=3, max_length=800)
    requires_source: bool = False
    source_ref: str | None = Field(default=None, max_length=1000)
    operator_verified: bool = False
    verification_note: str = Field(default="", max_length=600)


class MetadataDraftPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=5000)
    tags: list[str] = Field(default_factory=list, max_length=15)

    def canonical_sha256(self) -> str:
        canonical = json.dumps(self.model_dump(), ensure_ascii=False, sort_keys=True)
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ScriptRubricScore(BaseModel):
    model_config = ConfigDict(extra="forbid")

    hook_retention: float = Field(ge=0.0, le=10.0)
    spoken_naturalness_vi: float = Field(ge=0.0, le=10.0)
    visual_voice_sync: float = Field(ge=0.0, le=10.0)
    claim_honesty: float = Field(ge=0.0, le=10.0)
    weighted_score: float = Field(ge=0.0, le=10.0)
    passed: bool
    feedback: str = Field(default="", max_length=1000)


class GeneratedScriptBundle(BaseModel):
    """Non-recursive full wf-03 output validated at adapter/domain boundaries."""

    model_config = ConfigDict(extra="forbid")

    script: ScriptPayloadV1
    storyboard: list[StoryboardSceneItem] = Field(min_length=1, max_length=30)
    claims: list[ClaimItem] = Field(default_factory=list, max_length=50)
    metadata_draft: MetadataDraftPayload
    rubric: ScriptRubricScore


def count_vietnamese_words(text: str) -> int:
    return len([w for w in text.strip().split() if w])


def estimate_spoken_seconds(script: ScriptPayloadV1, *, vi_speaking_rate_wpm: int = 135) -> int:
    total_words = sum(count_vietnamese_words(s.narration_text) for s in script.scenes)
    wpm = max(vi_speaking_rate_wpm, 60)
    return max(5, round(total_words / (wpm / 60.0)))


def validate_project_creation_inputs(
    *,
    topic: str,
    skill_status: str,
    skill_channel_id: str,
    target_channel_id: str,
    skill_rules: ChannelSkillRulesV1,
) -> str:
    """Enforces AC-S2-01 & wf-03 step 1: approved skill belonging to channel + topic boundaries."""
    if skill_channel_id != target_channel_id:
        raise ValidationDomainError("skill_channel_mismatch", "Selected ChannelSkill does not belong to the chosen channel.")
    if skill_status != "approved":
        raise ConflictDomainError(
            "skill_not_approved",
            f"Cannot create a VideoProject with ChannelSkill in status='{skill_status}'. Approve the skill first.",
        )
    cleaned_topic = topic.strip()
    if not cleaned_topic:
        raise ValidationDomainError("empty_topic", "Project topic must not be empty.")
    if len(cleaned_topic) > 500:
        raise ValidationDomainError("topic_too_long", "Project topic must not exceed 500 characters.")

    lower_topic = cleaned_topic.lower()
    for forbidden in skill_rules.topic_boundaries.forbidden_topics:
        ft = forbidden.strip().lower()
        if ft and ft in lower_topic:
            raise ValidationDomainError(
                "topic_forbidden_by_skill",
                f"Topic violates channel's forbidden_topics rule: '{forbidden}'.",
            )
    return cleaned_topic


def validate_script_bundle_against_skill(
    *,
    script: ScriptPayloadV1,
    storyboard: list[StoryboardSceneItem],
    claims: list[ClaimItem],
    skill_rules: ChannelSkillRulesV1,
) -> None:
    """Enforces AC-S2-02: scene alignment, forbidden phrases, and numeric claim declaration."""
    scene_count = len(script.scenes)
    expected_seqs = list(range(1, scene_count + 1))
    sb_seqs = [sb.sequence for sb in storyboard]
    if sb_seqs != expected_seqs:
        raise ValidationDomainError(
            "storyboard_sequence_mismatch",
            f"Storyboard sequences {sb_seqs} must match script scenes 1..{scene_count}.",
        )

    seen_claim_ids: set[str] = set()
    claimed_scenes: set[int] = set()
    for cl in claims:
        if cl.claim_id in seen_claim_ids:
            raise ValidationDomainError("duplicate_claim_id", f"Duplicate claim_id '{cl.claim_id}'.")
        seen_claim_ids.add(cl.claim_id)
        if cl.scene_sequence < 1 or cl.scene_sequence > scene_count:
            raise ValidationDomainError(
                "invalid_claim_scene",
                f"Claim '{cl.claim_id}' references scene {cl.scene_sequence}, outside 1..{scene_count}.",
            )
        claimed_scenes.add(cl.scene_sequence)

    # Check ChannelSkill forbidden_phrases across hook and all narration scenes
    forbidden_list = [p.strip().lower() for p in skill_rules.voice_and_tone.forbidden_phrases if p.strip()]
    texts_to_check = [("hook_text", script.hook_text)] + [
        (f"scene #{s.sequence}", s.narration_text) for s in script.scenes
    ]
    for loc, txt in texts_to_check:
        lowered = txt.lower()
        for phrase in forbidden_list:
            if phrase in lowered:
                raise ValidationDomainError(
                    "forbidden_phrase_violation",
                    f"Script {loc} contains ChannelSkill forbidden phrase: '{phrase}'.",
                )

    # Check numeric claims policy: any scene narration containing digits must have at least one ClaimItem
    if skill_rules.claim_and_qa_policy.require_source_for_numeric_claims:
        for scene in script.scenes:
            if _DIGIT_RE.search(scene.narration_text) and scene.sequence not in claimed_scenes:
                raise ValidationDomainError(
                    "undeclared_numeric_claim",
                    f"Scene #{scene.sequence} contains numeric figures but has no corresponding entry in 'claims'.",
                )


def find_unresolved_claims(claims: list[ClaimItem]) -> list[ClaimItem]:
    """Returns claims that require a source but lack both source_ref and operator_verified confirmation."""
    unresolved: list[ClaimItem] = []
    for cl in claims:
        has_ref = bool(cl.source_ref and cl.source_ref.strip())
        if cl.requires_source and not has_ref and not cl.operator_verified:
            unresolved.append(cl)
    return unresolved


def validate_script_approval_guard(
    *,
    requested_script_revision_id: str,
    current_script_revision_id: str | None,
    decision: ApprovalDecision,
    claims: list[ClaimItem],
) -> None:
    """Enforces AC-S2-03 & SPEC_02 §5: exact current revision check + resolved claims before approve."""
    if not current_script_revision_id:
        raise ConflictDomainError("no_script_revision", "Project does not have a script revision to approve yet.")
    if requested_script_revision_id != current_script_revision_id:
        raise ConflictDomainError(
            "stale_script_revision",
            f"Cannot decide on stale script revision '{requested_script_revision_id}'; current is '{current_script_revision_id}'.",
        )
    if decision == "approve":
        unresolved = find_unresolved_claims(claims)
        if unresolved:
            ids = ", ".join(c.claim_id for c in unresolved)
            raise ValidationDomainError(
                "unresolved_claims_source",
                f"Cannot approve script while required-source claims lack source_ref or operator confirmation: {ids}.",
            )
