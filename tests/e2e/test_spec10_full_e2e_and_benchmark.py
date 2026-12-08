from __future__ import annotations

import io
import json
import platform
import sqlite3
import struct
import sys
import time
import zipfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from fastapi.testclient import TestClient

from muse.api.app import create_app
from muse.config import AppConfig
from muse.container import AppContainer, build_container
from muse.domains.common import ConflictDomainError
from muse.domains.production import ManifestSubtitleCue
from muse.infrastructure.media.ffmpeg_tools import (
    synthesize_fixture_png_1080x1920,
    synthesize_fixture_wav_speech,
    write_shorts_ass_subtitles,
)
from muse.infrastructure.secrets.secret_store import InMemorySecretBackend


def _setup_app(tmp_path: Path) -> tuple[AppContainer, TestClient]:
    cfg = AppConfig(
        MUSE_STORAGE_ROOT=tmp_path / "storage",
        MUSE_SQLITE_PATH=tmp_path / "storage" / "db" / "spec10_e2e.sqlite3",
        MUSE_SECRET_BACKEND="memory",
        MUSE_LLM_BACKEND="fake",
        MUSE_IMAGE_BACKEND="fake",
        MUSE_YOUTUBE_BACKEND="fake",
    )
    container = build_container(cfg, secret_backend_override=InMemorySecretBackend(), env_override={})
    container.secret_store.set_secret("youtube", "yt-client-secret-e2e-local")
    client = TestClient(create_app(container, start_embedded_worker=False))
    return container, client


def _bootstrap_channel_with_approved_skill(
    container: AppContainer,
    client: TestClient,
    name: str,
    idem_suffix: str,
) -> tuple[str, str]:
    ch = client.post(
        "/api/v1/channels",
        json={"name": name, "platform": "youtube", "profile": {"niche": "khoa học đời sống", "language": "vi"}},
    ).json()
    ch_id = ch["id"]
    client.post(
        f"/api/v1/channels/{ch_id}/examples",
        json={
            "source_type": "manual_url",
            "source_ref": f"https://youtube.com/shorts/{idem_suffix}",
            "observed_at": "2026-12-06T09:00:00Z",
            "rights_basis": "owned_channel_manual",
            "metadata": {
                "title": f"Mẫu chuẩn của {name}",
                "transcript_or_script": "Giải thích ngắn gọn trực diện giúp người xem áp dụng ngay.",
                "duration_seconds": 36,
            },
        },
    )
    client.post(f"/api/v1/channels/{ch_id}/analysis-runs", headers={"Idempotency-Key": f"dna-{idem_suffix}"}, json={})
    container.worker.run_once()
    v1_id = client.get(f"/api/v1/channels/{ch_id}/skill-versions").json()["skill_versions"][0]["id"]
    client.post(f"/api/v1/skill-versions/{v1_id}/approve", json={"expected_version": 1})
    return ch_id, v1_id


def test_ac_s10_01_02_global_asset_library_ref_safe_delete_and_multichannel_isolation(tmp_path: Path) -> None:
    """Covers AC-S10-01 & AC-S10-02: Global asset ref_count, 409 asset_in_use protection, and Channel A vs B isolation."""
    container, client = _setup_app(tmp_path)

    ch_a, skill_a = _bootstrap_channel_with_approved_skill(container, client, "Channel Alpha", "alpha")
    ch_b, skill_b = _bootstrap_channel_with_approved_skill(container, client, "Channel Beta", "beta")

    # Cross-channel skill binding MUST fail with 409 or 422
    cross_skill_proj = client.post(
        "/api/v1/projects",
        json={"channel_id": ch_b, "skill_version_id": skill_a, "topic": "Trộn nhầm kênh", "reference_notes": ""},
    )
    assert cross_skill_proj.status_code in (409, 422)

    proj_a = client.post(
        "/api/v1/projects",
        json={"channel_id": ch_a, "skill_version_id": skill_a, "topic": "Chủ đề kênh Alpha", "reference_notes": ""},
    ).json()
    proj_b = client.post(
        "/api/v1/projects",
        json={"channel_id": ch_b, "skill_version_id": skill_b, "topic": "Chủ đề kênh Beta", "reference_notes": ""},
    ).json()

    # Upload licensed BGM audio & unreferenced draft image to Channel A's project
    wav_bytes = synthesize_fixture_wav_speech("Nhạc nền bản quyền nhẹ nhàng")
    bgm_a = client.post(
        f"/api/v1/projects/{proj_a['id']}/assets",
        files={"file": ("bgm_alpha.wav", wav_bytes, "audio/wav")},
        data={"kind": "audio", "rights_basis": "royalty_free_licensed", "source_note": "Licensed track"},
    )
    assert bgm_a.status_code == 201
    bgm_a_id = bgm_a.json()["id"]

    png_bytes = synthesize_fixture_png_1080x1920(1)
    unused_img = client.post(
        f"/api/v1/projects/{proj_a['id']}/assets",
        files={"file": ("draft_unused.png", png_bytes, "image/png")},
        data={"kind": "image", "rights_basis": "operator_original", "source_note": "Unused scratch frame"},
    )
    assert unused_img.status_code == 201
    unused_img_id = unused_img.json()["id"]

    # Bind BGM to Channel A's project
    bind_ok = client.put(f"/api/v1/projects/{proj_a['id']}/bgm", json={"bgm_asset_id": bgm_a_id})
    assert bind_ok.status_code == 200

    # AC-S10-02: Channel B CANNOT bind Channel A's BGM asset (409 asset_channel_mismatch)
    cross_bgm = client.put(f"/api/v1/projects/{proj_b['id']}/bgm", json={"bgm_asset_id": bgm_a_id})
    assert cross_bgm.status_code == 409
    assert cross_bgm.json()["error"]["code"] == "asset_channel_mismatch"

    # Also verify scene binding cross-channel guard directly at repository boundary
    client.post(f"/api/v1/projects/{proj_b['id']}/script-runs", headers={"Idempotency-Key": "sc-beta"}, json={})
    container.worker.run_once()
    rev_b = client.get(f"/api/v1/projects/{proj_b['id']}").json()["current_script_revision_id"]
    try:
        container.production_repo.upsert_scene_binding(
            project_id=proj_b["id"],
            script_revision_id=rev_b,
            sequence=1,
            visual_asset_id=unused_img_id,
        )
        raise AssertionError("Expected ConflictDomainError asset_channel_mismatch")
    except ConflictDomainError as exc:
        assert exc.code == "asset_channel_mismatch"

    # AC-S10-01: Global /assets endpoint computes accurate ref_count and deletable flag
    assets_a = client.get(f"/api/v1/assets?channel_id={ch_a}").json()["assets"]
    by_id = {a["id"]: a for a in assets_a}
    assert by_id[bgm_a_id]["ref_count"] >= 1
    assert by_id[bgm_a_id]["deletable"] is False
    assert by_id[unused_img_id]["ref_count"] == 0
    assert by_id[unused_img_id]["deletable"] is True

    # Deleting referenced BGM MUST fail with 409 asset_in_use
    del_blocked = client.delete(f"/api/v1/assets/{bgm_a_id}")
    assert del_blocked.status_code == 409
    assert del_blocked.json()["error"]["code"] == "asset_in_use"

    # Deleting unreferenced image succeeds and unlinks underlying file
    unused_rel_path = by_id[unused_img_id]["relative_path"]
    abs_unused = container.file_store.resolve_safe_relative(unused_rel_path)
    assert abs_unused.exists()

    del_ok = client.delete(f"/api/v1/assets/{unused_img_id}")
    assert del_ok.status_code == 200
    assert del_ok.json()["deleted_asset_id"] == unused_img_id
    assert not abs_unused.exists()


def test_ac_s9_01_and_s10_03_full_14_step_e2e_ken_burns_karaoke_thumbnail_and_benchmark(tmp_path: Path) -> None:
    """Covers AC-S9-01 & AC-S10-03: Full 14-step local E2E journey + real FFmpeg host benchmark."""
    container, client = _setup_app(tmp_path)

    # 1. Create Channel -> OAuth PKCE -> Sync Owned Channel Videos (videos.list)
    ch = client.post(
        "/api/v1/channels",
        json={"name": "Muse Flagship Shorts VN", "platform": "youtube", "profile": {"niche": "năng suất", "language": "vi"}},
    ).json()
    ch_id = ch["id"]

    oauth_start = client.post(f"/api/v1/channels/{ch_id}/oauth/start").json()
    parsed_qs = parse_qs(urlparse(oauth_start["authorization_url"]).query)
    state_tok = parsed_qs["state"][0]
    cb = client.get(f"/api/v1/channels/{ch_id}/oauth/callback", params={"code": "valid_oauth_code", "state": state_tok})
    assert cb.status_code == 200

    sync_vids = client.post(f"/api/v1/channels/{ch_id}/sync-owned-videos")
    assert sync_vids.status_code == 200
    assert sync_vids.json()["imported_count"] == 2

    # 2. Extract Channel DNA & Approve ChannelSkill v1 (measure SQLite atomic claim latency)
    client.post(f"/api/v1/channels/{ch_id}/analysis-runs", headers={"Idempotency-Key": "e2e-dna"}, json={})
    t_claim_0 = time.perf_counter()
    claimed_job = container.queue_repo.claim_next_job(worker_id="bench-worker", lease_seconds=60)
    claim_latency_ms = round((time.perf_counter() - t_claim_0) * 1000.0, 3)
    assert claimed_job is not None
    # Release back / run via worker handler by expiring lease or re-enqueueing cleanly:
    # Let's execute the claimed job directly via worker._execute_claimed_job or reset queued!
    with container.db.write_tx() as conn:
        conn.execute(
            "UPDATE jobs SET status = 'queued', lease_owner = NULL, lease_until = NULL, attempt = 0 WHERE id = ?",
            (claimed_job["id"],),
        )
    container.worker.run_once()

    v1_id = client.get(f"/api/v1/channels/{ch_id}/skill-versions").json()["skill_versions"][0]["id"]
    client.post(f"/api/v1/skill-versions/{v1_id}/approve", json={"expected_version": 1})

    # 3. Create & Approve Strategy v1 -> Calendar Entry -> Create Project
    st = client.post(
        f"/api/v1/channels/{ch_id}/strategy-versions",
        json={"rules": {"content_pillars": ["Năng suất cá nhân", "Thói quen làm việc sâu"], "target_cadence_per_week": 3}},
    ).json()
    st_id = st["id"]
    client.post(f"/api/v1/strategy-versions/{st_id}/approve")
    cal = client.post(
        f"/api/v1/strategy-versions/{st_id}/calendar-entries",
        json={"topic": "Quy tắc hai phút xử lý việc nhỏ không trì hoãn", "planned_at": "2027-01-15T11:00:00Z"},
    ).json()
    proj_resp = client.post(f"/api/v1/calendar-entries/{cal['id']}/create-project")
    assert proj_resp.status_code == 201
    proj_id = proj_resp.json()["id"]
    # Clear auto-generated calendar reference note digits so claim check stays zero-external-URL clean
    with container.db.write_tx() as conn:
        conn.execute("UPDATE video_projects SET reference_notes = '' WHERE id = ?", (proj_id,))

    # 4. Generate Script & Storyboard (wf-03) & Approve Script Revision 1
    client.post(f"/api/v1/projects/{proj_id}/script-runs", headers={"Idempotency-Key": "e2e-sc"}, json={})
    container.worker.run_once()
    rev1_id = client.get(f"/api/v1/projects/{proj_id}").json()["current_script_revision_id"]
    ap_sc = client.post(
        f"/api/v1/projects/{proj_id}/script-approval",
        json={"script_revision_id": rev1_id, "decision": "approve", "note": "Kịch bản đạt chuẩn G1"},
    )
    assert ap_sc.status_code == 200

    # 5. Upload Licensed BGM & Bind to Project
    bgm_wav = synthesize_fixture_wav_speech("Nhạc nền điện tử nhẹ cho video năng suất")
    bgm_up = client.post(
        f"/api/v1/projects/{proj_id}/assets",
        files={"file": ("licensed_ambient.wav", bgm_wav, "audio/wav")},
        data={"kind": "audio", "rights_basis": "royalty_free_licensed", "source_note": "Studio ambient loop"},
    ).json()
    client.put(f"/api/v1/projects/{proj_id}/bgm", json={"bgm_asset_id": bgm_up["id"]})

    # 6. Prepare VideoManifest v1 -> Verify Ken Burns motion presets & Karaoke ASS (\kf)
    client.post(f"/api/v1/projects/{proj_id}/manifests", headers={"Idempotency-Key": "e2e-mf"}, json={})
    container.worker.run_once()
    manifests = client.get(f"/api/v1/projects/{proj_id}/manifests").json()["manifests"]
    assert len(manifests) == 1
    mf_id = manifests[0]["id"]
    mf_payload = manifests[0]["manifest"]
    motion_presets = {sc["motion_preset"] for sc in mf_payload["scenes"]}
    assert "slow_zoom_in" in motion_presets or "slow_zoom_out" in motion_presets
    assert mf_payload["bgm_cue"]["audio_asset_id"] == bgm_up["id"]

    ass_preview = tmp_path / "karaoke_check.ass"
    cues = [ManifestSubtitleCue.model_validate(c) for c in mf_payload["subtitle_cues"]]
    write_shorts_ass_subtitles(cues, ass_preview, karaoke_highlight=True)
    ass_text = ass_preview.read_text(encoding="utf-8")
    assert "{\\kf" in ass_text, "Expected karaoke word-highlight \\kf tags in generated .ass file"

    # 7. Real Local FFmpeg 8.1 Render (Ken Burns zoompan + Karaoke ASS + BGM + 1080x1920 Thumbnail)
    client.post(
        f"/api/v1/projects/{proj_id}/renders",
        headers={"Idempotency-Key": "e2e-rn"},
        json={"manifest_id": mf_id},
    )
    t_render_0 = time.perf_counter()
    container.worker.run_once()
    render_wall_ms = round((time.perf_counter() - t_render_0) * 1000.0, 1)

    artifacts = client.get(f"/api/v1/projects/{proj_id}/artifacts").json()["artifacts"]
    assert len(artifacts) == 1
    art = artifacts[0]
    assert art["qa_status"] == "passed"
    assert art["thumbnail_asset_id"] is not None
    assert art["thumbnail_url"].endswith(f"/artifacts/{art['id']}/thumbnail")

    # 8. Stream & Inspect 1080x1920 PNG Cover Thumbnail
    thumb_resp = client.get(art["thumbnail_url"])
    assert thumb_resp.status_code == 200
    assert thumb_resp.headers["content-type"] == "image/png"
    assert thumb_resp.content.startswith(b"\x89PNG\r\n\x1a\n")
    thumb_w, thumb_h = struct.unpack(">II", thumb_resp.content[16:24])
    assert thumb_w == 1080
    assert thumb_h == 1920

    # 9. Final Approval (Gate G2)
    proj_after_render = client.get(f"/api/v1/projects/{proj_id}").json()
    meta_rev_num = proj_after_render["metadata_revision"]
    fin_ap = client.post(
        f"/api/v1/projects/{proj_id}/final-approval",
        json={
            "render_artifact_id": art["id"],
            "render_hash": art["render_hash"],
            "metadata_revision": meta_rev_num,
            "decision": "approve",
            "qa_confirmed": True,
            "note": "Duyệt xuất bản G2 kèm thumbnail 9:16",
        },
    )
    assert fin_ap.status_code == 200
    final_approval_id = fin_ap.json()["approval_id"]

    # 10. Export G2 .zip Package -> Verify thumbnail.png + video.mp4 + metadata.json + provenance.json
    exp_resp = client.post(f"/api/v1/projects/{proj_id}/export", json={"render_artifact_id": art["id"]})
    assert exp_resp.status_code == 200
    with zipfile.ZipFile(io.BytesIO(exp_resp.content), "r") as zf:
        names = set(zf.namelist())
        assert names == {
            "video.mp4",
            "thumbnail.png",
            "metadata.json",
            "provenance.json",
        }
        assert zf.read("thumbnail.png").startswith(b"\x89PNG")

    # 11. Scheduled YouTube Upload -> Simulate Mid-Transfer Timeout -> Reconcile without Duplicate Session
    container.youtube_adapter.next_failure_mode = "timeout_during_transfer"  # type: ignore[attr-defined]
    pub_enq = client.post(
        f"/api/v1/projects/{proj_id}/publish",
        headers={"Idempotency-Key": "e2e-pub"},
        json={
            "approval_id": final_approval_id,
            "privacy_status": "private",
            "publish_at": "2027-01-15T12:00:00Z",
        },
    )
    assert pub_enq.status_code == 202
    container.worker.run_once()

    attempts = client.get(f"/api/v1/projects/{proj_id}/publish-attempts").json()["attempts"]
    assert len(attempts) == 1
    att_id = attempts[0]["id"]
    assert attempts[0]["status"] == "unknown"
    assert attempts[0]["reconciliation_required"] is True
    assert container.youtube_adapter.insert_session_calls == 1  # type: ignore[attr-defined]

    container.youtube_adapter.next_failure_mode = "none"  # type: ignore[attr-defined]
    rec_resp = client.post(f"/api/v1/publish-attempts/{att_id}/reconcile", json={})
    assert rec_resp.status_code == 202
    container.worker.run_once()

    attempts_after = client.get(f"/api/v1/projects/{proj_id}/publish-attempts").json()["attempts"]
    assert attempts_after[0]["status"] == "published"
    assert attempts_after[0]["external_id"] is not None
    # Zero duplicate videos.insert calls during reconciliation!
    assert container.youtube_adapter.insert_session_calls == 1  # type: ignore[attr-defined]

    # 12. Sync YouTube Analytics -> Run Cohort Learning -> Accept as Skill Draft v2
    sync_an = client.post(f"/api/v1/projects/{proj_id}/sync-youtube-analytics", json={"age_hours": 48})
    assert sync_an.status_code == 200
    learn = client.post(f"/api/v1/channels/{ch_id}/learning-runs")
    assert learn.status_code == 201
    recs = learn.json()["recommendations"]
    assert len(recs) >= 1

    dec = client.post(
        f"/api/v1/recommendations/{recs[0]['id']}/decision",
        json={"decision": "accept_as_draft"},
    )
    assert dec.status_code == 200
    assert dec.json()["created_skill_draft"]["version"] == 2
    assert dec.json()["created_skill_draft"]["status"] == "draft"
    # Active approved skill on channel remains v1
    ch_now = client.get(f"/api/v1/channels/{ch_id}").json()
    assert ch_now["latest_approved_skill"]["version"] == 1

    # 13. Create & Integrity-Verify Online SQLite Backup Snapshot
    bkp = client.post("/api/v1/operations/backups", json={"label": "e2e-gate-g10"}).json()
    ver = client.post(f"/api/v1/operations/backups/{bkp['backup_id']}/verify").json()
    assert ver["verified"] is True
    assert ver["sqlite_integrity_ok"] is True

    # 14. Emit Measured Host Benchmark Summary
    benchmark_summary = {
        "os": f"{platform.system()} {platform.release()} ({platform.version()})",
        "python": sys.version.split()[0],
        "sqlite": sqlite3.sqlite_version,
        "scenes_rendered": len(mf_payload["scenes"]),
        "video_duration_ms": art["qa_report"]["technical"]["actual_duration_ms"],
        "mp4_size_bytes": art["size_bytes"],
        "thumbnail_png_bytes": len(thumb_resp.content),
        "sqlite_atomic_claim_ms": claim_latency_ms,
        "ffmpeg_ken_burns_karaoke_bgm_render_ms": render_wall_ms,
    }
    print(f"\n[MUSE_BENCHMARK_SUMMARY] {json.dumps(benchmark_summary, ensure_ascii=False)}")
