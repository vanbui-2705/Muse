from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from muse.api.app import create_app
from muse.config import AppConfig
from muse.container import AppContainer, build_container
from muse.infrastructure.providers.youtube_adapters import FakeYouTubePublishAdapter
from muse.infrastructure.secrets.secret_store import InMemorySecretBackend


def _setup_final_approved_project(
    tmp_path: Path,
) -> tuple[AppContainer, TestClient, FakeYouTubePublishAdapter, str, str, str]:
    yt_fake = FakeYouTubePublishAdapter()
    cfg = AppConfig(
        MUSE_STORAGE_ROOT=tmp_path / "storage",
        MUSE_SQLITE_PATH=tmp_path / "storage" / "db" / "spec04_test.sqlite3",
        MUSE_SECRET_BACKEND="memory",
        MUSE_LLM_BACKEND="fake",
        MUSE_IMAGE_BACKEND="fake",
        MUSE_YOUTUBE_BACKEND="fake",
    )
    container = build_container(
        cfg,
        secret_backend_override=InMemorySecretBackend(),
        env_override={},
        youtube_adapter_override=yt_fake,
    )
    client = TestClient(create_app(container, start_embedded_worker=False))

    ch = client.post(
        "/api/v1/channels",
        json={
            "name": "Owned Channel A",
            "platform": "youtube",
            "external_channel_id": "UC_OWNED_CHANNEL_A",
            "profile": {"niche": "năng suất làm việc", "language": "vi"},
        },
    ).json()
    ch_id = ch["id"]

    client.post(
        f"/api/v1/channels/{ch_id}/examples",
        json={
            "source_type": "manual_url",
            "source_ref": "https://youtube.com/shorts/prod_01",
            "observed_at": "2026-12-05T10:00:00Z",
            "rights_basis": "owned_channel_manual",
            "metadata": {
                "title": "Cách tập trung sâu khi làm việc?",
                "transcript_or_script": "Tắt thông báo điện thoại giúp bạn giữ mạch suy nghĩ.",
                "duration_seconds": 30,
            },
        },
    )
    client.post(f"/api/v1/channels/{ch_id}/analysis-runs", headers={"Idempotency-Key": "dna-04"}, json={})
    container.worker.run_once()
    v1_id = client.get(f"/api/v1/channels/{ch_id}/skill-versions").json()["skill_versions"][0]["id"]
    client.post(f"/api/v1/skill-versions/{v1_id}/approve", json={"expected_version": 1})

    proj = client.post(
        "/api/v1/projects",
        json={"channel_id": ch_id, "skill_version_id": v1_id, "topic": "Mẹo ghi chú nhanh buổi họp"},
    ).json()
    proj_id = proj["id"]

    client.post(f"/api/v1/projects/{proj_id}/script-runs", headers={"Idempotency-Key": "sc-04"}, json={})
    container.worker.run_once()
    rev1_id = client.get(f"/api/v1/projects/{proj_id}").json()["current_script_revision_id"]
    client.post(f"/api/v1/projects/{proj_id}/script-approval", json={"script_revision_id": rev1_id, "decision": "approve"})

    client.post(f"/api/v1/projects/{proj_id}/manifests", headers={"Idempotency-Key": "mf-04"}, json={})
    container.worker.run_once()
    mf_id = client.get(f"/api/v1/projects/{proj_id}/manifests").json()["manifests"][0]["id"]

    client.post(f"/api/v1/projects/{proj_id}/renders", headers={"Idempotency-Key": "rd-04"}, json={"manifest_id": mf_id})
    container.worker.run_once()
    art = client.get(f"/api/v1/projects/{proj_id}/artifacts").json()["artifacts"][0]
    meta_rev = client.get(f"/api/v1/projects/{proj_id}").json()["metadata_revision"]

    f_ap = client.post(
        f"/api/v1/projects/{proj_id}/final-approval",
        json={
            "render_artifact_id": art["id"],
            "render_hash": art["render_hash"],
            "metadata_revision": meta_rev,
            "decision": "approve",
            "qa_confirmed": True,
        },
    ).json()

    return container, client, yt_fake, ch_id, proj_id, f_ap["approval_id"]


def test_ac_s4_01_02_03_oauth_preflight_unknown_reconcile_and_secret_safety(tmp_path: Path) -> None:
    """Covers AC-S4-01 (preflight & channel lock), AC-S4-02 (401/403/timeout->unknown->reconcile without duplicate insert), AC-S4-03 (zero token leak)."""
    container, client, yt_fake, ch_id, proj_id, approval_id = _setup_final_approved_project(tmp_path)

    # 1. Publishing BEFORE YouTube OAuth connection -> 409 channel_not_connected
    unconn = client.post(
        f"/api/v1/projects/{proj_id}/publish",
        headers={"Idempotency-Key": "pub-before-oauth"},
        json={"approval_id": approval_id, "privacy_status": "private"},
    )
    assert unconn.status_code == 409
    assert unconn.json()["error"]["code"] == "channel_not_connected"

    # 2. Wrong YouTube account channel during OAuth callback -> 409 channel_mismatch (AC-S4-01)
    yt_fake.mock_oauth_channel_id = "UC_SOME_OTHER_CHANNEL"
    oauth_start_1 = client.post(f"/api/v1/channels/{ch_id}/oauth/start").json()
    wrong_cb = client.get(
        f"/api/v1/channels/{ch_id}/oauth/callback",
        params={"code": "valid_code", "state": oauth_start_1["state"]},
    )
    assert wrong_cb.status_code == 409
    assert wrong_cb.json()["error"]["code"] == "channel_mismatch"

    # 3. Correct owned YouTube account -> connects channel cleanly & stores token server-side
    yt_fake.mock_oauth_channel_id = "UC_OWNED_CHANNEL_A"
    oauth_start_2 = client.post(f"/api/v1/channels/{ch_id}/oauth/start").json()
    ok_cb = client.get(
        f"/api/v1/channels/{ch_id}/oauth/callback",
        params={"code": "valid_code", "state": oauth_start_2["state"]},
    )
    assert ok_cb.status_code == 200
    assert ok_cb.json()["status"] == "connected"
    assert "ya29." not in ok_cb.text
    assert "fake_refresh" not in ok_cb.text

    # 4. Simulate 401 auth failure BEFORE resumable session -> attempt marked 'failed', safe to retry!
    yt_fake.next_failure_mode = "auth_401"
    pub_401 = client.post(
        f"/api/v1/projects/{proj_id}/publish",
        headers={"Idempotency-Key": "pub-401"},
        json={"approval_id": approval_id, "privacy_status": "private"},
    )
    assert pub_401.status_code == 202
    container.worker.run_once()
    att_401 = client.get(f"/api/v1/projects/{proj_id}/publish-attempts").json()["attempts"][0]
    assert att_401["status"] == "failed"
    assert att_401["error_code"] == "auth"

    # 5. Simulate 403 quota failure BEFORE resumable session -> attempt marked 'failed'
    yt_fake.next_failure_mode = "quota_403"
    pub_403 = client.post(
        f"/api/v1/projects/{proj_id}/publish",
        headers={"Idempotency-Key": "pub-403"},
        json={"approval_id": approval_id, "privacy_status": "private"},
    )
    assert pub_403.status_code == 202
    container.worker.run_once()
    att_403 = client.get(f"/api/v1/projects/{proj_id}/publish-attempts").json()["attempts"][0]
    assert att_403["status"] == "failed"
    assert att_403["error_code"] == "budget"

    # 6. Simulate mid-upload network timeout AFTER resumable session starts -> moves to 'unknown' / 'publish_unknown'!
    inserts_before_timeout = yt_fake.insert_session_calls
    yt_fake.next_failure_mode = "timeout_during_transfer"
    pub_timeout = client.post(
        f"/api/v1/projects/{proj_id}/publish",
        headers={"Idempotency-Key": "pub-timeout-1"},
        json={"approval_id": approval_id, "privacy_status": "private"},
    )
    assert pub_timeout.status_code == 202
    attempt_id = pub_timeout.json()["attempt_id"]
    container.worker.run_once()

    assert yt_fake.insert_session_calls == inserts_before_timeout + 1
    proj_unknown = client.get(f"/api/v1/projects/{proj_id}").json()
    assert proj_unknown["status"] == "publish_unknown"

    attempts_resp = client.get(f"/api/v1/projects/{proj_id}/publish-attempts")
    att_unknown = attempts_resp.json()["attempts"][0]
    assert att_unknown["status"] == "unknown"
    assert att_unknown["reconciliation_required"] is True
    # AC-S4-03: Resumable upload session URI MUST NOT leak in API responses!
    assert "upload_id=" not in attempts_resp.text
    assert "session_ref" not in att_unknown

    # Trying to start a NEW publish while in 'unknown' MUST be blocked with 409 publish_unknown_requires_reconcile!
    dup_blocked = client.post(
        f"/api/v1/projects/{proj_id}/publish",
        headers={"Idempotency-Key": "pub-blind-retry"},
        json={"approval_id": approval_id, "privacy_status": "private"},
    )
    assert dup_blocked.status_code == 409
    assert dup_blocked.json()["error"]["code"] == "publish_unknown_requires_reconcile"

    # 7. Reconcile the 'unknown' attempt -> probes HTTP 308 session, resumes remaining bytes on SAME session_uri,
    #    confirms 'published', and NEVER calls start_resumable_upload a second time! (AC-S4-02)
    rec_resp = client.post(f"/api/v1/publish-attempts/{attempt_id}/reconcile", json={})
    assert rec_resp.status_code == 202
    rec_job = container.worker.run_once()
    assert rec_job is not None and rec_job["status"] == "succeeded"
    assert yt_fake.insert_session_calls == inserts_before_timeout + 1  # ZERO duplicate videos.insert!

    final_proj = client.get(f"/api/v1/projects/{proj_id}").json()
    assert final_proj["status"] == "published"
    att_pub = client.get(f"/api/v1/projects/{proj_id}/publish-attempts").json()["attempts"][0]
    assert att_pub["status"] == "published"
    assert att_pub["external_id"].startswith("yt_")
    assert att_pub["remote_url"].startswith("https://www.youtube.com/shorts/yt_")
