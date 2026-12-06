from __future__ import annotations

import pytest
from pydantic import ValidationError

from muse.domains.channels import ChannelSkillRulesV1
from muse.domains.common import ConflictDomainError, ValidationDomainError
from muse.domains.content import (
    ClaimItem,
    ScriptPayloadV1,
    ScriptSceneItem,
    StoryboardSceneItem,
    validate_project_creation_inputs,
    validate_script_approval_guard,
    validate_script_bundle_against_skill,
)


def _skill_rules() -> ChannelSkillRulesV1:
    return ChannelSkillRulesV1.model_validate(
        {
            "schema_version": 1,
            "language": "vi",
            "target_format": {"aspect_ratio": "9:16", "duration_seconds_min": 30, "duration_seconds_max": 60},
            "audience_persona": {"summary": "Người đi làm trẻ quan tâm quản lý tài chính", "basis": "inferred"},
            "topic_boundaries": {
                "allowed_pillars": ["quản lý chi tiêu"],
                "forbidden_topics": ["đánh bạc", "cam kết lợi nhuận"],
            },
            "hook_rules": {"max_opening_seconds": 3, "preferred_patterns": ["câu hỏi trực diện"]},
            "script_structure": ["hook", "core_points", "soft_cta"],
            "voice_and_tone": {"style": "mình - bạn", "forbidden_phrases": ["làm giàu thần tốc", "chắc chắn 100%"]},
            "visual_rules": {
                "style_prompt_prefix": "clean editorial flat illustration, vertical 9:16",
                "subtitle_placement": "safe_center_lower_third",
            },
            "claim_and_qa_policy": {"require_source_for_numeric_claims": True, "require_human_fact_check": True},
        }
    )


def test_project_creation_rejects_draft_skill_and_forbidden_topic() -> None:
    rules = _skill_rules()
    with pytest.raises(ConflictDomainError) as draft_exc:
        validate_project_creation_inputs(
            topic="Mẹo ghi chép chi tiêu",
            skill_status="draft",
            skill_channel_id="ch_1",
            target_channel_id="ch_1",
            skill_rules=rules,
        )
    assert draft_exc.value.code == "skill_not_approved"

    with pytest.raises(ValidationDomainError) as fb_exc:
        validate_project_creation_inputs(
            topic="Bí quyết cam kết lợi nhuận cao mỗi tuần",
            skill_status="approved",
            skill_channel_id="ch_1",
            target_channel_id="ch_1",
            skill_rules=rules,
        )
    assert fb_exc.value.code == "topic_forbidden_by_skill"


def test_script_schema_rejects_duplicate_or_gap_sequences() -> None:
    # AC-S2-02: duplicate scene sequence rejected by schema
    with pytest.raises(ValidationError):
        ScriptPayloadV1(
            schema_version=1,
            hook_text="Câu mở đầu thử nghiệm",
            estimated_total_duration_seconds=20,
            scenes=[
                ScriptSceneItem(sequence=1, section="hook", narration_text="Cảnh một", estimated_seconds=4),
                ScriptSceneItem(sequence=1, section="core", narration_text="Cảnh trùng số", estimated_seconds=4),
            ],
        )


def test_script_guard_catches_forbidden_phrases_and_undeclared_numeric_claims() -> None:
    # AC-S2-02: forbidden phrase & undeclared numeric claim must be rejected
    rules = _skill_rules()
    script_with_forbidden = ScriptPayloadV1(
        schema_version=1,
        hook_text="Cách làm giàu thần tốc ngay tại nhà",
        estimated_total_duration_seconds=20,
        scenes=[
            ScriptSceneItem(sequence=1, section="hook", narration_text="Cách làm giàu thần tốc ngay tại nhà", estimated_seconds=4)
        ],
    )
    sb = [StoryboardSceneItem(sequence=1, visual_intent="Minh họa dọc 9:16")]
    with pytest.raises(ValidationDomainError) as fp_exc:
        validate_script_bundle_against_skill(
            script=script_with_forbidden,
            storyboard=sb,
            claims=[],
            skill_rules=rules,
        )
    assert fp_exc.value.code == "forbidden_phrase_violation"

    script_with_number = ScriptPayloadV1(
        schema_version=1,
        hook_text="Quy tắc phân bổ ngân sách hàng tháng",
        estimated_total_duration_seconds=20,
        scenes=[
            ScriptSceneItem(
                sequence=1,
                section="hook",
                narration_text="Hơn 75 phần trăm hay 75% người trẻ không ghi chép chi tiêu.",
                estimated_seconds=5,
            )
        ],
    )
    with pytest.raises(ValidationDomainError) as num_exc:
        validate_script_bundle_against_skill(
            script=script_with_number,
            storyboard=sb,
            claims=[],
            skill_rules=rules,
        )
    assert num_exc.value.code == "undeclared_numeric_claim"


def test_script_approval_blocks_stale_revision_and_unresolved_claims() -> None:
    # AC-S2-03 & unresolved claims gate
    with pytest.raises(ConflictDomainError) as stale_exc:
        validate_script_approval_guard(
            requested_script_revision_id="srev_1",
            current_script_revision_id="srev_2",
            decision="approve",
            claims=[],
        )
    assert stale_exc.value.code == "stale_script_revision"

    unresolved = [
        ClaimItem(
            claim_id="cl_1",
            scene_sequence=1,
            statement="75% người trẻ không ghi chép chi tiêu",
            requires_source=True,
            source_ref=None,
            operator_verified=False,
        )
    ]
    with pytest.raises(ValidationDomainError) as cl_exc:
        validate_script_approval_guard(
            requested_script_revision_id="srev_2",
            current_script_revision_id="srev_2",
            decision="approve",
            claims=unresolved,
        )
    assert cl_exc.value.code == "unresolved_claims_source"

    # Reject decision is permitted even when claims lack source
    validate_script_approval_guard(
        requested_script_revision_id="srev_2",
        current_script_revision_id="srev_2",
        decision="reject",
        claims=unresolved,
    )
