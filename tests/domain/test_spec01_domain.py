from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import ValidationError

from muse.domains.channels import (
    AudiencePersonaSpec,
    ChannelDnaResult,
    ChannelSkillEvidence,
    ChannelSkillRulesV1,
    HookRulesSpec,
    InferredHypothesisItem,
    ObservedPatternItem,
    TopicBoundariesSpec,
    VisualRulesSpec,
    VoiceAndToneSpec,
    enforce_dna_observation_rules,
    ensure_skill_mutable,
    validate_skill_ready_for_approval,
)
from muse.domains.common import BudgetExceededError, ConflictDomainError, ValidationDomainError
from muse.domains.workflow import BudgetPolicy, check_budget_preflight, should_retry_provider_error
from muse.infrastructure.storage.managed_fs import ManagedFileStore


def _sample_rules_dict() -> dict:
    return {
        "schema_version": 1,
        "language": "vi",
        "target_format": {"aspect_ratio": "9:16", "duration_seconds_min": 30, "duration_seconds_max": 60},
        "audience_persona": {"summary": "Người đi làm trẻ quan tâm quản lý tài chính cá nhân", "basis": "inferred"},
        "topic_boundaries": {
            "allowed_pillars": ["tiết kiệm", "quản lý chi tiêu"],
            "forbidden_topics": ["cam kết lợi nhuận"],
        },
        "hook_rules": {"max_opening_seconds": 3, "preferred_patterns": ["câu hỏi thực tế"]},
        "script_structure": ["hook", "core_points", "soft_cta"],
        "voice_and_tone": {"style": "mình - bạn, gãy gọn", "forbidden_phrases": ["chắc chắn 100%"]},
        "visual_rules": {
            "style_prompt_prefix": "clean flat editorial vertical 9:16",
            "subtitle_placement": "safe_center_lower_third",
        },
        "claim_and_qa_policy": {"require_source_for_numeric_claims": True, "require_human_fact_check": True},
    }


def test_skill_schema_rejects_shell_or_ffmpeg_commands() -> None:
    payload = _sample_rules_dict()
    payload["visual_rules"]["style_prompt_prefix"] = "ffmpeg -i input.mp4 -vf scale=1080:1920 out.mp4"
    with pytest.raises(ValidationError):
        ChannelSkillRulesV1.model_validate(payload)


def test_dna_rules_reclassify_demographics_and_cap_confidence_on_few_examples() -> None:
    # AC-S1-03: Demographic claims cannot stay 'observed' without telemetry, and <5 examples caps 'high' confidence.
    raw = ChannelDnaResult(
        observed_patterns=[
            ObservedPatternItem(
                field="title_length",
                summary="2 ví dụ có tiêu đề ngắn 42 ký tự",
                supporting_example_ids=["ex_1", "ex_2"],
            ),
            ObservedPatternItem(
                field="audience_persona",
                summary="Nam nữ 22-28 tuổi tại Hà Nội",
                supporting_example_ids=["ex_1"],
            ),
        ],
        inferred_hypotheses=[
            InferredHypothesisItem(
                field="tone_preference",
                summary="Thích lời khuyên thẳng thắn",
                confidence="high",
                supporting_example_ids=["ex_1", "ex_2"],
            )
        ],
    )

    cleaned = enforce_dna_observation_rules(
        raw,
        valid_example_ids={"ex_1", "ex_2"},
        min_examples_for_high_confidence=5,
        has_verified_demographics=False,
    )

    assert [o.field for o in cleaned.observed_patterns] == ["title_length"]
    inferred_fields = {h.field: h for h in cleaned.inferred_hypotheses}
    assert "audience_persona" in inferred_fields
    assert inferred_fields["audience_persona"].confidence == "medium"
    assert inferred_fields["tone_preference"].confidence == "medium"
    assert "Capped confidence" in inferred_fields["tone_preference"].uncertainty_note


def test_dna_rules_reject_unknown_example_provenance() -> None:
    raw = ChannelDnaResult(
        observed_patterns=[
            ObservedPatternItem(
                field="hook_pattern",
                summary="Câu hỏi mở đầu",
                supporting_example_ids=["ex_hallucinated"],
            )
        ],
        inferred_hypotheses=[],
    )
    with pytest.raises(ValidationDomainError) as exc_info:
        enforce_dna_observation_rules(raw, valid_example_ids={"ex_real"})
    assert exc_info.value.code == "invalid_observation_provenance"


def test_skill_immutability_and_approval_evidence_guard() -> None:
    with pytest.raises(ConflictDomainError) as exc_info:
        ensure_skill_mutable("approved")
    assert exc_info.value.code == "immutable_skill_version"

    rules = ChannelSkillRulesV1.model_validate(_sample_rules_dict())
    empty_ev = ChannelSkillEvidence()
    with pytest.raises(ValidationDomainError) as ev_exc:
        validate_skill_ready_for_approval(rules, empty_ev)
    assert ev_exc.value.code == "missing_skill_evidence"


def test_budget_preflight_and_retry_eligibility() -> None:
    zero_policy = BudgetPolicy(per_project_minor=0, per_run_minor=0, currency="USD")
    with pytest.raises(BudgetExceededError):
        check_budget_preflight(estimated_cost_minor=1, spent_in_run_minor=0, policy=zero_policy)

    strict_policy = BudgetPolicy(per_project_minor=50, per_run_minor=10, currency="USD")
    with pytest.raises(BudgetExceededError):
        check_budget_preflight(estimated_cost_minor=5, spent_in_run_minor=8, policy=strict_policy)

    assert should_retry_provider_error("rate_limited", attempt=1, max_attempts=3) is True
    assert should_retry_provider_error("unavailable", attempt=2, max_attempts=3) is True
    assert should_retry_provider_error("unavailable", attempt=3, max_attempts=3) is False
    assert should_retry_provider_error("auth", attempt=1, max_attempts=3) is False
    assert should_retry_provider_error("invalid_output", attempt=1, max_attempts=3) is False


def test_managed_file_store_blocks_traversal_and_executables(tmp_path: Path) -> None:
    store = ManagedFileStore(tmp_path / "storage", max_upload_bytes=1024)

    with pytest.raises(ValidationDomainError) as tr_exc:
        store.resolve_safe_relative("../../.env")
    assert tr_exc.value.code == "path_traversal"

    # Disguised Windows PE executable ('MZ' header) must be blocked
    with pytest.raises(ValidationDomainError) as pe_exc:
        store.store_bytes_atomically(
            kind="image",
            target_relative_path="assets/fake.png",
            data=b"MZ\x90\x00\x03\x00\x00\x00fake-exe",
            declared_mime="image/png",
        )
    assert pe_exc.value.code == "invalid_media_magic"

    # Valid PNG header stores atomically with SHA-256
    png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR-minimal-fixture"
    stored = store.store_bytes_atomically(
        kind="image",
        target_relative_path="assets/ch1/sample.png",
        data=png_bytes,
        declared_mime="image/png",
    )
    assert stored.relative_path == "assets/ch1/sample.png"
    assert stored.mime == "image/png"
    assert len(stored.sha256) == 64
