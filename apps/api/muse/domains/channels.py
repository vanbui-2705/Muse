from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from muse.domains.common import ConflictDomainError, ValidationDomainError

RightsBasis = Literal["owned_channel_manual", "owned_channel_api", "user_created"]
ExampleSourceType = Literal["manual_url", "manual_text", "owned_api_video", "uploaded_file"]
ObservationKind = Literal["observed", "inferred"]
ConfidenceLevel = Literal["high", "medium", "low", "unknown"]
SkillStatus = Literal["draft", "approved", "retired"]

_DANGEROUS_RULE_TOKENS = ("ffmpeg ", "cmd.exe", "powershell ", "rm -rf", "/bin/sh", "subprocess.")
_DEMOGRAPHIC_FIELDS = {"audience_persona", "audience_demographics", "viewer_psychology", "pain_points"}


class ChannelProfile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    niche: str = Field(default="", max_length=200)
    language: str = Field(default="vi", min_length=2, max_length=16)
    goals: str = Field(default="", max_length=1000)
    target_audience_hint: str = Field(default="", max_length=500)


class ChannelExampleMetadata(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=300)
    description: str | None = Field(default=None, max_length=5000)
    transcript_or_script: str | None = Field(default=None, max_length=20000)
    duration_seconds: int | None = Field(default=None, ge=1, le=3600)


class TargetFormatSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    aspect_ratio: Literal["9:16"] = "9:16"
    duration_seconds_min: int = Field(default=30, ge=5, le=180)
    duration_seconds_max: int = Field(default=60, ge=10, le=180)

    @model_validator(mode="after")
    def _check_bounds(self) -> TargetFormatSpec:
        if self.duration_seconds_min > self.duration_seconds_max:
            raise ValueError("duration_seconds_min must be <= duration_seconds_max")
        return self


class AudiencePersonaSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: str = Field(min_length=5, max_length=600)
    basis: ObservationKind = "inferred"


class TopicBoundariesSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allowed_pillars: list[str] = Field(min_length=1, max_length=12)
    forbidden_topics: list[str] = Field(default_factory=list, max_length=20)


class HookRulesSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_opening_seconds: int = Field(default=3, ge=1, le=10)
    preferred_patterns: list[str] = Field(min_length=1, max_length=10)


class VoiceAndToneSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    style: str = Field(min_length=3, max_length=400)
    forbidden_phrases: list[str] = Field(default_factory=list, max_length=30)


class VisualRulesSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    style_prompt_prefix: str = Field(min_length=5, max_length=600)
    subtitle_placement: Literal["safe_center_lower_third", "center_middle"] = "safe_center_lower_third"


class ClaimAndQaPolicySpec(BaseModel):
    model_config = ConfigDict(extra="forbid")

    require_source_for_numeric_claims: bool = True
    require_human_fact_check: bool = True


class ChannelSkillRulesV1(BaseModel):
    """Declarative, non-recursive ChannelSkill rules schema v1 (SPEC_01 §3.2)."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal[1] = 1
    language: str = Field(default="vi", min_length=2, max_length=16)
    target_format: TargetFormatSpec = Field(default_factory=TargetFormatSpec)
    audience_persona: AudiencePersonaSpec
    topic_boundaries: TopicBoundariesSpec
    hook_rules: HookRulesSpec
    script_structure: list[str] = Field(min_length=2, max_length=12)
    voice_and_tone: VoiceAndToneSpec
    visual_rules: VisualRulesSpec
    claim_and_qa_policy: ClaimAndQaPolicySpec = Field(default_factory=ClaimAndQaPolicySpec)

    @model_validator(mode="after")
    def _reject_executable_strings(self) -> ChannelSkillRulesV1:
        serialized = self.model_dump_json().lower()
        for tok in _DANGEROUS_RULE_TOKENS:
            if tok in serialized:
                raise ValueError(f"ChannelSkill must remain declarative; forbidden token '{tok}' detected.")
        return self


class ChannelSkillEvidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observation_ids: list[str] = Field(default_factory=list)
    example_ids: list[str] = Field(default_factory=list)
    operator_authored: bool = False
    notes: str = Field(default="", max_length=1000)


class ObservedPatternItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str = Field(min_length=2, max_length=80)
    summary: str = Field(min_length=3, max_length=800)
    supporting_example_ids: list[str] = Field(min_length=1)


class InferredHypothesisItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str = Field(min_length=2, max_length=80)
    summary: str = Field(min_length=3, max_length=800)
    confidence: ConfidenceLevel
    uncertainty_note: str = Field(default="", max_length=600)
    supporting_example_ids: list[str] = Field(min_length=1)


class ChannelDnaResult(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observed_patterns: list[ObservedPatternItem]
    inferred_hypotheses: list[InferredHypothesisItem]

    @field_validator("observed_patterns")
    @classmethod
    def _ensure_non_empty_observed(cls, v: list[ObservedPatternItem]) -> list[ObservedPatternItem]:
        if not v:
            raise ValueError("At least one observed pattern is required.")
        return v


def validate_iso_timestamp(value: str, field_name: str = "observed_at") -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValidationDomainError("invalid_timestamp", f"'{field_name}' must not be empty.")
    try:
        datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValidationDomainError("invalid_timestamp", f"'{field_name}' must be valid ISO-8601.") from exc
    return cleaned


def enforce_dna_observation_rules(
    dna: ChannelDnaResult,
    *,
    valid_example_ids: set[str],
    min_examples_for_high_confidence: int = 5,
    has_verified_demographics: bool = False,
) -> ChannelDnaResult:
    """Enforces wf-01 hard guards: valid provenance IDs, observed!=inferred separation, and confidence caps."""
    example_count = len(valid_example_ids)
    cleaned_observed: list[ObservedPatternItem] = []
    extra_inferred: list[InferredHypothesisItem] = []

    for obs in dna.observed_patterns:
        unknown_ids = [eid for eid in obs.supporting_example_ids if eid not in valid_example_ids]
        if unknown_ids:
            raise ValidationDomainError(
                "invalid_observation_provenance",
                f"Observation references unknown example IDs: {unknown_ids}",
            )
        if obs.field in _DEMOGRAPHIC_FIELDS and not has_verified_demographics:
            extra_inferred.append(
                InferredHypothesisItem(
                    field=obs.field,
                    summary=obs.summary,
                    confidence="low" if example_count < 2 else "medium",
                    uncertainty_note="Reclassified from observed to inferred: demographic telemetry absent in input examples.",
                    supporting_example_ids=obs.supporting_example_ids,
                )
            )
        else:
            cleaned_observed.append(obs)

    cleaned_inferred: list[InferredHypothesisItem] = []
    for hyp in [*dna.inferred_hypotheses, *extra_inferred]:
        unknown_ids = [eid for eid in hyp.supporting_example_ids if eid not in valid_example_ids]
        if unknown_ids:
            raise ValidationDomainError(
                "invalid_observation_provenance",
                f"Inferred hypothesis references unknown example IDs: {unknown_ids}",
            )
        conf = hyp.confidence
        note = hyp.uncertainty_note
        if example_count < min_examples_for_high_confidence and conf == "high":
            conf = "low" if example_count <= 1 else "medium"
            if not note:
                note = (
                    f"Capped confidence because channel has {example_count} example(s) "
                    f"(< {min_examples_for_high_confidence})."
                )
        elif example_count <= 1 and conf == "medium":
            conf = "low"
        cleaned_inferred.append(
            InferredHypothesisItem(
                field=hyp.field,
                summary=hyp.summary,
                confidence=conf,
                uncertainty_note=note,
                supporting_example_ids=hyp.supporting_example_ids,
            )
        )

    if not cleaned_observed:
        raise ValidationDomainError(
            "missing_observed_patterns",
            "Channel DNA extraction produced zero factual observed patterns.",
        )

    return ChannelDnaResult(observed_patterns=cleaned_observed, inferred_hypotheses=cleaned_inferred)


def ensure_skill_mutable(status: str) -> None:
    if status != "draft":
        raise ConflictDomainError(
            "immutable_skill_version",
            f"ChannelSkill version with status='{status}' is immutable. Create a new draft version instead.",
        )


def validate_skill_ready_for_approval(rules: ChannelSkillRulesV1, evidence: ChannelSkillEvidence) -> None:
    if not evidence.observation_ids and not evidence.example_ids and not evidence.operator_authored:
        raise ValidationDomainError(
            "missing_skill_evidence",
            "Approving a ChannelSkill requires linked observation_ids/example_ids or operator_authored=true.",
        )
