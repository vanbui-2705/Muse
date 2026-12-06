from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from muse.api.app import create_app
from muse.config import AppConfig
from muse.container import AppContainer, build_container
from muse.infrastructure.secrets.secret_store import InMemorySecretBackend


def _setup_container_and_approved_channel(tmp_path: Path) -> tuple[AppContainer, TestClient, str, str, str]:
    """Creates Channel A + 1 example + runs analysis -> returns (container, client, channel_id, draft_skill_id, approved_v1_id)."""
    cfg = AppConfig(
        MUSE_STORAGE_ROOT=tmp_path / "storage",
        MUSE_SQLITE_PATH=tmp_path / "storage" / "db" / "spec02_test.sqlite3",
        MUSE_SECRET_BACKEND="memory",
        MUSE_LLM_BACKEND="fake",
    )
    container = build_container(cfg, secret_backend_override=InMemorySecretBackend(), env_override={})
    client = TestClient(create_app(container, start_embedded_worker=False))

    ch = client.post(
        "/api/v1/channels",
        json={
            "name": "Kênh Tài Chính Shorts A",
            "platform": "youtube",
            "profile": {"niche": "quản lý tài chính cá nhân", "language": "vi"},
        },
    ).json()
    ch_id = ch["id"]

    client.post(
        f"/api/v1/channels/{ch_id}/examples",
        json={
            "source_type": "manual_url",
            "source_ref": "https://youtube.com/shorts/ex_01",
            "observed_at": "2026-12-05T10:00:00Z",
            "rights_basis": "owned_channel_manual",
            "metadata": {
                "title": "Mẹo chia tiền lương hàng tháng?",
                "transcript_or_script": "Mình chia lương ngay ngày nhận để bạn không bị tiêu lố.",
                "duration_seconds": 40,
            },
        },
    )
    client.post(
        f"/api/v1/channels/{ch_id}/analysis-runs",
        headers={"Idempotency-Key": "init-dna"},
        json={},
    )
    container.worker.run_once()
    skills = client.get(f"/api/v1/channels/{ch_id}/skill-versions").json()["skill_versions"]
    v1_id = skills[0]["id"]

    # Create a separate unapproved v2 draft first? No: test draft before approving v1!
    return container, client, ch_id, v1_id, v1_id


def test_ac_s2_01_immutable_skill_version_binding(tmp_path: Path) -> None:
    """AC-S2-01: Draft skill rejected with 409; approved v1 stays bound to project even after v2 is approved."""
    _, client, ch_id, v1_id, _ = _setup_container_and_approved_channel(tmp_path)

    # 1. Creating project with draft v1 must fail with 409 skill_not_approved
    draft_proj = client.post(
        "/api/v1/projects",
        json={
            "channel_id": ch_id,
            "skill_version_id": v1_id,
            "topic": "Cách lập quỹ dự phòng cá nhân",
        },
    )
    assert draft_proj.status_code == 409
    assert draft_proj.json()["error"]["code"] == "skill_not_approved"

    # 2. Approve v1, then create project -> succeeds and binds v1_id
    assert client.post(f"/api/v1/skill-versions/{v1_id}/approve", json={"expected_version": 1}).status_code == 200

    proj_resp = client.post(
        "/api/v1/projects",
        json={
            "channel_id": ch_id,
            "skill_version_id": v1_id,
            "topic": "Cách lập quỹ dự phòng cá nhân",
        },
    )
    assert proj_resp.status_code == 201
    proj_id = proj_resp.json()["id"]
    assert proj_resp.json()["skill_version_id"] == v1_id
    assert proj_resp.json()["metadata_revision"] == 1

    # 3. Clone and approve ChannelSkill v2 on the same channel
    v2 = client.post(f"/api/v1/channels/{ch_id}/skill-versions", json={"base_version_id": v1_id}).json()
    assert v2["version"] == 2
    assert client.post(f"/api/v1/skill-versions/{v2['id']}/approve", json={"expected_version": 2}).status_code == 200

    # Existing project MUST remain bound to v1_id!
    reloaded = client.get(f"/api/v1/projects/{proj_id}").json()
    assert reloaded["skill_version_id"] == v1_id
    assert reloaded["skill_version"] == 1


def test_ac_s2_02_03_04_revisions_claims_concurrency_and_approval_invalidation(tmp_path: Path) -> None:
    """Covers AC-S2-02 (claims source gate), AC-S2-03 (exact revision approval + invalidation), AC-S2-04 (409 conflict)."""
    container, client, ch_id, v1_id, _ = _setup_container_and_approved_channel(tmp_path)
    client.post(f"/api/v1/skill-versions/{v1_id}/approve", json={"expected_version": 1})

    # Topic contains digits WITHOUT source URL in reference_notes -> wf-03 creates requires_source=True, source_ref=None
    proj = client.post(
        "/api/v1/projects",
        json={
            "channel_id": ch_id,
            "skill_version_id": v1_id,
            "topic": "Quy tắc 50 30 20 khi quản lý lương tháng",
            "reference_notes": "",
        },
    ).json()
    proj_id = proj["id"]

    # Generate revision 1 via worker
    run_resp = client.post(
        f"/api/v1/projects/{proj_id}/script-runs",
        headers={"Idempotency-Key": "script-gen-1"},
        json={},
    )
    assert run_resp.status_code == 202
    job = container.worker.run_once()
    assert job is not None and job["status"] == "succeeded"

    proj_state = client.get(f"/api/v1/projects/{proj_id}").json()
    assert proj_state["status"] == "script_review"
    rev1 = proj_state["current_script_revision"]
    assert rev1["revision"] == 1

    # Attempt to approve rev1 while required numeric claim lacks source_ref -> 422 unresolved_claims_source!
    blocked_ap = client.post(
        f"/api/v1/projects/{proj_id}/script-approval",
        json={"script_revision_id": rev1["id"], "decision": "approve"},
    )
    assert blocked_ap.status_code == 422
    assert blocked_ap.json()["error"]["code"] == "unresolved_claims_source"

    # Operator resolves claims by attaching source_ref and saving revision 2 (expected_revision=1)
    resolved_claims = [
        {**cl, "source_ref": "https://consumerfinance.gov/budgeting-rule"} for cl in rev1["claims"]
    ]
    rev2_resp = client.post(
        f"/api/v1/projects/{proj_id}/script-revisions",
        json={
            "script": rev1["script"],
            "storyboard": rev1["storyboard"],
            "claims": resolved_claims,
            "expected_revision": 1,
        },
    )
    assert rev2_resp.status_code == 201
    rev2 = rev2_resp.json()
    assert rev2["revision"] == 2

    # AC-S2-04: Concurrent request still sending expected_revision=1 MUST fail with 409 revision_conflict
    stale_edit = client.post(
        f"/api/v1/projects/{proj_id}/script-revisions",
        json={
            "script": rev1["script"],
            "storyboard": rev1["storyboard"],
            "claims": resolved_claims,
            "expected_revision": 1,
        },
    )
    assert stale_edit.status_code == 409
    assert stale_edit.json()["error"]["code"] == "revision_conflict"

    # AC-S2-03: Trying to approve stale rev1 now that rev2 is current MUST fail with 409 stale_script_revision
    stale_ap = client.post(
        f"/api/v1/projects/{proj_id}/script-approval",
        json={"script_revision_id": rev1["id"], "decision": "approve"},
    )
    assert stale_ap.status_code == 409
    assert stale_ap.json()["error"]["code"] == "stale_script_revision"

    # Approving current rev2 succeeds!
    ok_ap = client.post(
        f"/api/v1/projects/{proj_id}/script-approval",
        json={"script_revision_id": rev2["id"], "decision": "approve", "note": "Đã đối chiếu nguồn"},
    )
    assert ok_ap.status_code == 200
    assert ok_ap.json()["status"] == "approved"

    # Editing script again (creating rev3) MUST automatically invalidate rev2's approval!
    edited_script = dict(rev2["script"])
    edited_script["scenes"] = [
        {**s, "narration_text": s["narration_text"] + " Hãy thử ngay tuần này."}
        if s["sequence"] == 4
        else s
        for s in edited_script["scenes"]
    ]
    rev3_resp = client.post(
        f"/api/v1/projects/{proj_id}/script-revisions",
        headers={"If-Match": '"srev-2"'},
        json={
            "script": edited_script,
            "storyboard": rev2["storyboard"],
            "claims": resolved_claims,
        },
    )
    assert rev3_resp.status_code == 201
    assert rev3_resp.json()["revision"] == 3

    after_edit = client.get(f"/api/v1/projects/{proj_id}").json()
    assert after_edit["script_approval"]["status"] == "invalidated"

    # Metadata revision update with If-Match also works and detects conflicts
    cur_meta_rev = after_edit["metadata_revision"]
    meta_ok = client.post(
        f"/api/v1/projects/{proj_id}/metadata-revisions",
        headers={"If-Match": f'"mrev-{cur_meta_rev}"'},
        json={
            "title": "Quy tắc phân bổ lương thực tế #Shorts",
            "description": "Chi tiết cách áp dụng hàng tháng.",
            "tags": ["Shorts", "TaiChinh"],
        },
    )
    assert meta_ok.status_code == 201
    assert meta_ok.json()["revision"] == cur_meta_rev + 1


def test_ac_s2_05_budget_gate_blocks_script_run_before_llm_call(tmp_path: Path) -> None:
    """AC-S2-05: Setting project/run budget ceiling to 0 immediately rejects POST /script-runs with 429 budget."""
    container, client, ch_id, v1_id, _ = _setup_container_and_approved_channel(tmp_path)
    client.post(f"/api/v1/skill-versions/{v1_id}/approve", json={"expected_version": 1})

    proj = client.post(
        "/api/v1/projects",
        json={
            "channel_id": ch_id,
            "skill_version_id": v1_id,
            "topic": "Thói quen tiết kiệm buổi sáng",
        },
    ).json()

    # Set budget ceiling to 0
    put_b = client.put(
        "/api/v1/settings/budgets",
        json={"per_project_minor": 0, "per_run_minor": 0, "currency": "USD"},
    )
    assert put_b.status_code == 200

    blocked_run = client.post(
        f"/api/v1/projects/{proj['id']}/script-runs",
        headers={"Idempotency-Key": "budget-zero-test"},
        json={},
    )
    assert blocked_run.status_code == 429
    assert blocked_run.json()["error"]["code"] == "budget"

    # Confirm zero script_generation jobs were queued
    assert client.get(f"/api/v1/projects/{proj['id']}/jobs").json()["jobs"] == []
    assert container.worker.run_once() is None
