from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from muse.api.app import create_app
from muse.config import AppConfig
from muse.container import AppContainer, build_container
from muse.infrastructure.media.ffmpeg_tools import FfprobeInspector, synthesize_fixture_wav_speech
from muse.infrastructure.providers.media_adapters import GoogleCloudTtsAdapter, OpenAiCompatibleTtsAdapter
from muse.infrastructure.providers.youtube_adapters import FakeYouTubePublishAdapter
from muse.infrastructure.secrets.secret_store import InMemorySecretBackend, SecretStoreService


def _setup_workspace(tmp_path: Path) -> tuple[AppContainer, TestClient, FakeYouTubePublishAdapter, str, str]:
    yt_fake = FakeYouTubePublishAdapter()
    cfg = AppConfig(
        MUSE_STORAGE_ROOT=tmp_path / "storage",
        MUSE_SQLITE_PATH=tmp_path / "storage" / "db" / "spec06_07.sqlite3",
        MUSE_SECRET_BACKEND="memory",
        MUSE_LLM_BACKEND="fake",
        MUSE_IMAGE_BACKEND="fake",
        MUSE_TTS_BACKEND="fake",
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
            "profile": {"niche": "tối ưu công việc", "language": "vi"},
        },
    ).json()
    ch_id = ch["id"]

    # Connect OAuth & sync owned videos via SPEC_07 endpoint!
    st = client.post(f"/api/v1/channels/{ch_id}/oauth/start").json()
    client.get(f"/api/v1/channels/{ch_id}/oauth/callback", params={"code": "ok_code", "state": st["state"]})

    sync_1 = client.post(f"/api/v1/channels/{ch_id}/sync-owned-videos").json()
    assert sync_1["imported_count"] == 2
    # Second sync deduplicates 100%! (AC-S7-03)
    sync_2 = client.post(f"/api/v1/channels/{ch_id}/sync-owned-videos").json()
    assert sync_2["imported_count"] == 0
    assert sync_2["skipped_duplicate_count"] == 2

    client.post(f"/api/v1/channels/{ch_id}/analysis-runs", headers={"Idempotency-Key": "dna-06"}, json={})
    container.worker.run_once()
    v1_id = client.get(f"/api/v1/channels/{ch_id}/skill-versions").json()["skill_versions"][0]["id"]
    client.post(f"/api/v1/skill-versions/{v1_id}/approve", json={"expected_version": 1})

    proj = client.post(
        "/api/v1/projects",
        json={"channel_id": ch_id, "skill_version_id": v1_id, "topic": "Cách sắp xếp ngày làm việc hiệu quả"},
    ).json()
    return container, client, yt_fake, ch_id, proj["id"]


def test_ac_s6_04_google_cloud_and_openai_tts_adapters_normalize_errors_and_return_valid_wav() -> None:
    """AC-S6-04: Mock HTTP verification of GoogleCloudTtsAdapter & OpenAiCompatibleTtsAdapter (zero live network)."""
    sec = SecretStoreService(InMemorySecretBackend(), env_override={})
    sec.set_secret("tts", "fake-tts-api-key-secret")
    sample_wav = synthesize_fixture_wav_speech("Xin chào các bạn đến với kênh")

    def _google_handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("X-Goog-Api-Key") != "fake-tts-api-key-secret":
            return httpx.Response(401, json={"error": "unauthenticated"})
        payload = json.loads(request.content.decode("utf-8"))
        if "TRIGGER_429" in payload["input"]["text"]:
            return httpx.Response(429, json={"error": "rate_limited"})
        return httpx.Response(200, json={"audioContent": base64.b64encode(sample_wav).decode("ascii")})

    g_tts = GoogleCloudTtsAdapter(sec, http_transport=httpx.MockTransport(_google_handler))
    wav_out, mime, metric = g_tts.synthesize(spoken_text="Xin chào các bạn đến với kênh", language="vi")
    assert mime == "audio/wav"
    assert wav_out.startswith(b"RIFF")
    assert metric.provider == "tts"
    assert metric.estimated_cost_minor >= 1

    try:
        g_tts.synthesize(spoken_text="TRIGGER_429", language="vi")
        raise AssertionError("Expected 429 ProviderCallError")
    except Exception as exc:
        assert getattr(exc, "error_code", None) == "rate_limited"

    def _openai_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=sample_wav, headers={"Content-Type": "audio/wav"})

    oai_tts = OpenAiCompatibleTtsAdapter(sec, http_transport=httpx.MockTransport(_openai_handler))
    wav_2, mime_2, metric_2 = oai_tts.synthesize(spoken_text="Thử nghiệm chuẩn OpenAI Speech")
    assert mime_2 == "audio/wav"
    assert wav_2.startswith(b"RIFF")
    assert metric_2.estimated_cost_minor >= 1


def test_spec06_07_bgm_ffmpeg_scheduled_publish_ops_backup_verify_retry_and_gc(tmp_path: Path) -> None:
    """Covers AC-S6-01..03 and AC-S7-01..03 end-to-end including real FFmpeg BGM mixing & backup corruption detection."""
    container, client, yt_fake, _, proj_id = _setup_workspace(tmp_path)

    # Extended /health includes disk_free_bytes & tts_backend
    health = client.get("/api/v1/health").json()
    assert health["disk_free_bytes"] > 0
    assert health["tts_backend"] == "fake"

    # Generate & approve script
    client.post(f"/api/v1/projects/{proj_id}/script-runs", headers={"Idempotency-Key": "sc-07"}, json={})
    container.worker.run_once()
    rev1_id = client.get(f"/api/v1/projects/{proj_id}").json()["current_script_revision_id"]
    client.post(f"/api/v1/projects/{proj_id}/script-approval", json={"script_revision_id": rev1_id, "decision": "approve"})

    # Upload licensed background music & bind to project (AC-S7-02)
    bgm_wav = synthesize_fixture_wav_speech("nhạc nền nhẹ nhàng du dương", sample_rate=24_000)
    bgm_ast = client.post(
        f"/api/v1/projects/{proj_id}/assets",
        files={"file": ("bgm_calm.wav", bgm_wav, "audio/wav")},
        data={"kind": "audio", "rights_basis": "youtube_audio_library"},
    ).json()
    put_bgm = client.put(f"/api/v1/projects/{proj_id}/bgm", json={"bgm_asset_id": bgm_ast["id"]})
    assert put_bgm.status_code == 200
    assert put_bgm.json()["bgm_asset_id"] == bgm_ast["id"]

    # Build manifest (includes bgm_cue!) & run REAL FFmpeg render with BGM mixing!
    client.post(f"/api/v1/projects/{proj_id}/manifests", headers={"Idempotency-Key": "mf-bgm"}, json={})
    container.worker.run_once()
    mf = client.get(f"/api/v1/projects/{proj_id}/manifests").json()["manifests"][0]
    assert mf["manifest"]["bgm_cue"]["audio_asset_id"] == bgm_ast["id"]

    client.post(f"/api/v1/projects/{proj_id}/renders", headers={"Idempotency-Key": "rd-bgm"}, json={"manifest_id": mf["id"]})
    rd_job = container.worker.run_once()
    assert rd_job is not None and rd_job["status"] == "succeeded"

    art = client.get(f"/api/v1/projects/{proj_id}/artifacts").json()["artifacts"][0]
    assert art["qa_status"] == "passed"
    ffprobe = FfprobeInspector()
    mp4_probe = ffprobe.inspect(container.file_store.resolve_safe_relative(art["relative_path"]))
    assert mp4_probe["width"] == 1080 and mp4_probe["height"] == 1920 and mp4_probe["audio_codec"] == "aac"

    # Approve Final Video, then verify changing BGM invalidates Final Approval! (AC-S7-02)
    meta_rev = client.get(f"/api/v1/projects/{proj_id}").json()["metadata_revision"]
    client.post(
        f"/api/v1/projects/{proj_id}/final-approval",
        json={
            "render_artifact_id": art["id"],
            "render_hash": art["render_hash"],
            "metadata_revision": meta_rev,
            "decision": "approve",
            "qa_confirmed": True,
        },
    )
    client.put(f"/api/v1/projects/{proj_id}/bgm", json={"bgm_asset_id": None})
    assert client.get(f"/api/v1/projects/{proj_id}").json()["final_approval"]["status"] == "invalidated"

    # Re-approve Final Video for Scheduled Publishing tests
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
    approval_id = f_ap["approval_id"]

    # AC-S7-01: Scheduled publish with privacy_status='public' or past timestamp MUST fail with 422!
    future_iso = (datetime.now(timezone.utc) + timedelta(days=2)).strftime("%Y-%m-%dT%H:%M:%SZ")
    past_iso = (datetime.now(timezone.utc) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ")

    bad_pub_privacy = client.post(
        f"/api/v1/projects/{proj_id}/publish",
        headers={"Idempotency-Key": "sched-bad-priv"},
        json={"approval_id": approval_id, "privacy_status": "public", "publish_at": future_iso},
    )
    assert bad_pub_privacy.status_code == 422
    assert bad_pub_privacy.json()["error"]["code"] == "invalid_schedule_privacy"

    bad_pub_past = client.post(
        f"/api/v1/projects/{proj_id}/publish",
        headers={"Idempotency-Key": "sched-bad-past"},
        json={"approval_id": approval_id, "privacy_status": "private", "publish_at": past_iso},
    )
    assert bad_pub_past.status_code == 422
    assert bad_pub_past.json()["error"]["code"] == "invalid_publish_at"

    # AC-S6-02: Trigger mid-upload timeout -> publish job ends failed ('publish_unknown'), and manual /jobs/{id}/retry MUST be blocked with 409!
    yt_fake.next_failure_mode = "timeout_during_transfer"
    sched_pub = client.post(
        f"/api/v1/projects/{proj_id}/publish",
        headers={"Idempotency-Key": "sched-ok-1"},
        json={"approval_id": approval_id, "privacy_status": "private", "publish_at": future_iso},
    ).json()
    assert sched_pub["publish_at"] == future_iso
    failed_pub_job = container.worker.run_once()
    assert failed_pub_job is not None and failed_pub_job["status"] == "failed"

    blocked_retry = client.post(f"/api/v1/jobs/{failed_pub_job['id']}/retry")
    assert blocked_retry.status_code == 409
    assert blocked_retry.json()["error"]["code"] == "publish_unknown_requires_reconcile"

    # Reconcile completes the scheduled upload cleanly & verifies publish_at was sent to YouTube session!
    client.post(f"/api/v1/publish-attempts/{sched_pub['attempt_id']}/reconcile", json={})
    container.worker.run_once()
    sess_values = list(yt_fake.sessions.values())[0]
    assert sess_values["publish_at"] == future_iso

    # AC-S7-03: Sync YouTube Data API metrics -> views/likes available, impressions_ctr missing (NULL!)
    metrics_sync = client.post(f"/api/v1/projects/{proj_id}/sync-youtube-analytics", json={"age_hours": 48})
    assert metrics_sync.status_code == 200
    cohort_48 = metrics_sync.json()["cohort_summary"]["window_24h_72h"]
    assert cohort_48["views"]["mean"] == 1850.0
    assert cohort_48["impressions_ctr"]["mean"] is None
    assert cohort_48["impressions_ctr"]["missing_count"] == 1

    # AC-S6-01 & AC-S6-03: Usage ledger, Audit events, Lease-Safe GC & Consistent Backup + Restore Verify
    usage = client.get("/api/v1/operations/usage").json()
    assert usage["total_estimated_minor"] > 0
    assert len(usage["by_provider"]) >= 1

    events = client.get("/api/v1/operations/audit-events").json()["events"]
    assert len(events) >= 5
    assert "ya29." not in json.dumps(events)

    # Create orphan temp file -> GC removes it cleanly
    orphan_tmp = container.file_store.tmp_dir / "stale_orphan.tmp"
    orphan_tmp.write_bytes(b"temp")
    gc_res = client.post("/api/v1/operations/gc").json()
    assert gc_res["removed_temp_items"] >= 1
    assert not orphan_tmp.exists()

    # Create Consistent Workspace Snapshot Backup & verify 100% SQLite + Media SHA-256 integrity
    bkp = client.post("/api/v1/operations/backups", json={"label": "Before weekend release"}).json()
    assert bkp["media_files_count"] >= 2

    ver_ok = client.post(f"/api/v1/operations/backups/{bkp['backup_id']}/verify").json()
    assert ver_ok["verified"] is True
    assert ver_ok["sqlite_integrity_ok"] is True
    assert ver_ok["mismatches"] == []

    # Corrupt 1 byte of a backed-up media file -> verify detects exact SHA-256 mismatch! (AC-S6-01)
    bkp_files_root = container.ops_uc.backups_dir / bkp["backup_id"] / "files"
    first_media = next(p for p in bkp_files_root.rglob("*") if p.is_file())
    first_media.write_bytes(b"CORRUPTED_BYTES")

    ver_bad = client.post(f"/api/v1/operations/backups/{bkp['backup_id']}/verify").json()
    assert ver_bad["verified"] is False
    assert len(ver_bad["mismatches"]) == 1
