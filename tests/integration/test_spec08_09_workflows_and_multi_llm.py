from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from muse.api.app import create_app
from muse.config import AppConfig
from muse.container import build_container
from muse.domains.channels import (
    AudiencePersonaSpec,
    ChannelSkillRulesV1,
    ClaimAndQaPolicySpec,
    HookRulesSpec,
    TargetFormatSpec,
    TopicBoundariesSpec,
    VisualRulesSpec,
    VoiceAndToneSpec,
)
from muse.domains.common import ProviderCallError
from muse.infrastructure.providers.llm_adapters import OpenAiCompatibleLlmAdapter
from muse.infrastructure.secrets.secret_store import InMemorySecretBackend, SecretStoreService


def _build_test_client(tmp_path: Path) -> tuple[TestClient, object]:
    cfg = AppConfig(
        MUSE_STORAGE_ROOT=tmp_path / "storage",
        MUSE_SQLITE_PATH=tmp_path / "storage" / "db" / "spec08_09.sqlite3",
        MUSE_SECRET_BACKEND="memory",
        MUSE_LLM_BACKEND="fake",
        MUSE_IMAGE_BACKEND="fake",
    )
    container = build_container(cfg, secret_backend_override=InMemorySecretBackend(), env_override={})
    client = TestClient(create_app(container, start_embedded_worker=False))
    return client, container


def test_ac_s8_01_02_workflow_pack_listing_prompt_redaction_and_tunables_guard(tmp_path: Path) -> None:
    """Covers AC-S8-01 & AC-S8-02: wf-01..08 listing without raw prompt exposure, safe tunable validation, and rollback."""
    client, _ = _build_test_client(tmp_path)

    resp = client.get("/api/v1/workflows")
    assert resp.status_code == 200
    workflows = resp.json()["workflows"]
    assert len(workflows) == 11
    wf_ids = [w["workflow_id"] for w in workflows]
    assert wf_ids[0].startswith("wf-01-")
    assert wf_ids[-1].startswith("wf-11-")

    # AC-S8-02: Zero raw prompt Markdown leaked in API payload
    serialized_payload = json.dumps(workflows, ensure_ascii=False)
    assert "system_prompt" not in serialized_payload
    assert "raw_markdown" not in serialized_payload
    assert "<untrusted_" not in serialized_payload

    wf03_id = "wf-03-shorts-script-and-storyboard"

    # Reject unknown tunable key
    bad_key = client.put(
        f"/api/v1/workflows/{wf03_id}/tunables",
        json={"tunables": {"raw_system_prompt": "hack"}, "note": "attempt injection"},
    )
    assert bad_key.status_code == 422
    assert bad_key.json()["error"]["code"] == "disallowed_tunable_key"

    # Reject out-of-range numeric tunable
    bad_range = client.put(
        f"/api/v1/workflows/{wf03_id}/tunables",
        json={"tunables": {"vi_speaking_rate_wpm": 999}, "note": "too fast"},
    )
    assert bad_range.status_code == 422
    assert bad_range.json()["error"]["code"] == "tunable_out_of_range"

    # Reject shell / metacharacter string injection on string tunable (wf-04 default_visual_style_prefix)
    bad_chars = client.put(
        "/api/v1/workflows/wf-04-visual-and-voice-pack/tunables",
        json={"tunables": {"default_visual_style_prefix": "editorial; rm -rf /"}, "note": "bad shell"},
    )
    assert bad_chars.status_code == 422
    assert bad_chars.json()["error"]["code"] == "unsafe_tunable_characters"

    # Valid override creates override_version == 1
    ok_ov = client.put(
        f"/api/v1/workflows/{wf03_id}/tunables",
        json={
            "tunables": {"vi_speaking_rate_wpm": 150, "min_rubric_pass_score": 8.2},
            "note": "Tăng tốc độ đọc tiếng Việt cho kênh tin nhanh",
        },
    )
    assert ok_ov.status_code == 200
    ov_data = ok_ov.json()
    assert ov_data["override_version"] == 1
    assert ov_data["active_tunables"]["vi_speaking_rate_wpm"] == 150
    assert ov_data["active_tunables"]["min_rubric_pass_score"] == 8.2

    # Second update increments to override_version == 2
    ok_ov2 = client.put(
        f"/api/v1/workflows/{wf03_id}/tunables",
        json={"tunables": {"vi_speaking_rate_wpm": 145}, "note": "Điều chỉnh nhẹ 145 wpm"},
    )
    assert ok_ov2.status_code == 200
    assert ok_ov2.json()["override_version"] == 2
    assert ok_ov2.json()["active_tunables"]["vi_speaking_rate_wpm"] == 145

    # Reset back to default retires active override
    reset_resp = client.delete(f"/api/v1/workflows/{wf03_id}/tunables")
    assert reset_resp.status_code == 200
    assert reset_resp.json()["override_version"] is None
    assert reset_resp.json()["active_tunables"]["vi_speaking_rate_wpm"] == 135


def test_ac_s8_03_offline_ab_eval_runner_and_history(tmp_path: Path) -> None:
    """Covers AC-S8-03: Side-by-side Offline A/B Eval comparing Baseline vs Candidate tunables."""
    client, container = _build_test_client(tmp_path)

    ch = client.post(
        "/api/v1/channels",
        json={"name": "Kênh Đánh Giá Workflow", "platform": "youtube", "profile": {"niche": "khoa học", "language": "vi"}},
    ).json()
    ch_id = ch["id"]

    # Without an approved skill, A/B eval returns 409 no_approved_skill
    blocked = client.post(
        "/api/v1/workflows/eval-runs",
        json={
            "channel_id": ch_id,
            "workflow_id": "wf-03-shorts-script-and-storyboard",
            "candidate_tunables": {"vi_speaking_rate_wpm": 145},
            "topics": ["Cách rèn thói quen đọc sách"],
        },
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "no_approved_skill"

    # Add example, extract DNA, approve Skill v1
    client.post(
        f"/api/v1/channels/{ch_id}/examples",
        json={
            "source_type": "manual_url",
            "source_ref": "https://youtube.com/shorts/ev_01",
            "observed_at": "2026-12-06T08:00:00Z",
            "rights_basis": "owned_channel_manual",
            "metadata": {
                "title": "Thói quen ghi chép 5 phút",
                "transcript_or_script": "Ghi chép ngắn mỗi sáng giúp đầu óc nhẹ nhàng hơn.",
                "duration_seconds": 35,
            },
        },
    )
    client.post(f"/api/v1/channels/{ch_id}/analysis-runs", headers={"Idempotency-Key": "dna-s8"}, json={})
    container.worker.run_once()
    v1_id = client.get(f"/api/v1/channels/{ch_id}/skill-versions").json()["skill_versions"][0]["id"]
    client.post(f"/api/v1/skill-versions/{v1_id}/approve", json={"expected_version": 1})

    # Set strict baseline override (min_rubric_pass_score=9.5 -> deterministic 8.6 fails baseline!)
    client.put(
        "/api/v1/workflows/wf-03-shorts-script-and-storyboard/tunables",
        json={"tunables": {"min_rubric_pass_score": 9.5}, "note": "Baseline quá khắt khe"},
    )

    # Run A/B eval with realistic candidate min_rubric_pass_score=8.2 across 2 topics
    ev = client.post(
        "/api/v1/workflows/eval-runs",
        json={
            "channel_id": ch_id,
            "workflow_id": "wf-03-shorts-script-and-storyboard",
            "candidate_tunables": {"vi_speaking_rate_wpm": 145, "min_rubric_pass_score": 8.2},
            "topics": [
                "Mẹo tập trung sâu khi làm việc tại nhà",
                "Cách giảm mỏi mắt khi nhìn màn hình máy tính",
            ],
        },
    )
    assert ev.status_code == 201
    ev_data = ev.json()
    assert ev_data["recommendation"] == "adopt_candidate"
    assert ev_data["summary"]["baseline_pass_rate"] == "0/2"
    assert ev_data["summary"]["candidate_pass_rate"] == "2/2"
    assert len(ev_data["summary"]["topics"]) == 2

    hist = client.get(f"/api/v1/channels/{ch_id}/workflow-evals")
    assert hist.status_code == 200
    assert len(hist.json()["eval_runs"]) == 1
    assert hist.json()["eval_runs"][0]["eval_id"] == ev_data["eval_id"]


def test_ac_s9_02_openai_and_gemini_compatible_structured_llm_adapter() -> None:
    """Covers AC-S9-02: Official OpenAI & Google Gemini structured JSON-schema adapter + HTTP error mapping."""
    secret_store = SecretStoreService(InMemorySecretBackend(), env_override={})
    secret_store.set_secret("meta", "sk-test-official-llm-key-999")

    captured_requests: list[httpx.Request] = []

    valid_bundle_payload = {
        "script": {
            "schema_version": 1,
            "hook_text": "Bạn có biết vì sao cà phê sáng đôi khi gây mệt mỏi?",
            "estimated_total_duration_seconds": 30,
            "scenes": [
                {
                    "sequence": 1,
                    "section": "hook",
                    "narration_text": "Bạn có biết vì sao cà phê sáng đôi khi gây mệt mỏi?",
                    "on_screen_caption_hint": "Cà phê sáng",
                    "estimated_seconds": 6,
                },
                {
                    "sequence": 2,
                    "section": "core_points",
                    "narration_text": "Uống ngay khi vừa thức dậy lúc cortisol đang cao làm hiệu quả tỉnh táo giảm đi.",
                    "on_screen_caption_hint": "Đợi 60 phút",
                    "estimated_seconds": 12,
                },
                {
                    "sequence": 3,
                    "section": "soft_cta",
                    "narration_text": "Bạn thường uống cà phê lúc mấy giờ? Chia sẻ ở phần bình luận nhé.",
                    "on_screen_caption_hint": "Chia sẻ thói quen",
                    "estimated_seconds": 12,
                },
            ],
        },
        "storyboard": [
            {"sequence": 1, "visual_intent": "Tách cà phê nóng ánh nắng sớm 9:16", "asset_mode": "generate_image"},
            {"sequence": 2, "visual_intent": "Đồng hồ buổi sáng minh họa 9:16", "asset_mode": "generate_image"},
            {"sequence": 3, "visual_intent": "Góc bàn làm việc gọn gàng 9:16", "asset_mode": "generate_image"},
        ],
        "claims": [
            {
                "claim_id": "cl_1",
                "scene_sequence": 2,
                "statement": "Cortisol tự nhiên thường đạt đỉnh vào buổi sáng sau khi thức dậy",
                "requires_source": False,
                "source_ref": None,
                "operator_verified": True,
                "verification_note": "Kiến thức sinh lý nhịp sinh học phổ thông",
            }
        ],
        "metadata_draft": {
            "title": "Thời điểm uống cà phê sáng tỉnh táo hơn",
            "description": "Mẹo nhỏ buổi sáng.\n#Shorts",
            "tags": ["Shorts", "suckhoe"],
        },
        "rubric": {
            "hook_retention": 8.8,
            "spoken_naturalness_vi": 8.7,
            "visual_voice_sync": 8.6,
            "claim_honesty": 9.2,
            "weighted_score": 8.8,
            "passed": True,
            "feedback": "Đạt chuẩn kênh tiếng Việt.",
        },
    }

    def mock_handler(request: httpx.Request) -> httpx.Response:
        captured_requests.append(request)
        if "rate-limit-test" in str(request.url):
            return httpx.Response(429, headers={"Retry-After": "4"}, json={"error": "rate_limited"})
        return httpx.Response(
            200,
            json={
                "id": "chatcmpl_gemini_01",
                "model": "gemini-2.5-flash",
                "choices": [{"message": {"content": json.dumps(valid_bundle_payload, ensure_ascii=False)}}],
                "usage": {"prompt_tokens": 500, "completion_tokens": 600},
            },
        )

    transport = httpx.MockTransport(mock_handler)
    gemini_adapter = OpenAiCompatibleLlmAdapter(
        secret_store,
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        provider_label="gemini",
        http_transport=transport,
    )

    skill_rules = ChannelSkillRulesV1(
        schema_version=1,
        language="vi",
        target_format=TargetFormatSpec(),
        audience_persona=AudiencePersonaSpec(summary="Người đi làm Việt Nam quan tâm sức khỏe"),
        topic_boundaries=TopicBoundariesSpec(allowed_pillars=["Sức khỏe", "Nhịp sinh học"]),
        hook_rules=HookRulesSpec(max_opening_seconds=3, preferred_patterns=["Câu hỏi trực diện"]),
        script_structure=["hook", "core_points", "soft_cta"],
        voice_and_tone=VoiceAndToneSpec(style="Gần gũi", forbidden_phrases=["cam kết 100%"]),
        visual_rules=VisualRulesSpec(style_prompt_prefix="editorial 9:16"),
        claim_and_qa_policy=ClaimAndQaPolicySpec(),
    )

    bundle, usage = gemini_adapter.generate_script_bundle(
        topic="Uống cà phê sáng đúng cách",
        reference_notes="",
        guidance_note="",
        skill_rules=skill_rules,
        model_id="gemini-2.5-flash",
        tunables={"vi_speaking_rate_wpm": 135, "min_rubric_pass_score": 8.0},
    )

    assert len(captured_requests) == 1
    req = captured_requests[0]
    # Verify X-Meta-Data-Mode is NOT sent to Gemini/OpenAI endpoints
    assert "x-meta-data-mode" not in {k.lower() for k in req.headers.keys()}
    assert req.headers["authorization"] == "Bearer sk-test-official-llm-key-999"
    req_json = json.loads(req.content.decode("utf-8"))
    assert req_json["response_format"]["type"] == "json_schema"
    assert req_json["response_format"]["json_schema"]["strict"] is True

    assert bundle.rubric.passed is True
    assert usage.provider == "gemini"
    assert usage.input_tokens == 500
    assert usage.output_tokens == 600

    # Verify HTTP 429 normalization with Retry-After
    rl_adapter = OpenAiCompatibleLlmAdapter(
        secret_store,
        base_url="https://api.openai.com/v1/rate-limit-test",
        provider_label="openai",
        http_transport=transport,
    )
    with pytest.raises(ProviderCallError) as exc_info:
        rl_adapter.verify_minimal(model_id="gpt-4o-mini")
    assert exc_info.value.code == "rate_limited"
    assert exc_info.value.retry_after_seconds == 4.0
