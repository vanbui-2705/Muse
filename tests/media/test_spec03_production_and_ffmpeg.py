from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from muse.api.app import create_app
from muse.config import AppConfig
from muse.container import AppContainer, build_container
from muse.infrastructure.media.ffmpeg_tools import synthesize_fixture_png_1080x1920
from muse.infrastructure.secrets.secret_store import InMemorySecretBackend


def _setup_approved_script_project(tmp_path: Path) -> tuple[AppContainer, TestClient, str, str]:
    cfg = AppConfig(
        MUSE_STORAGE_ROOT=tmp_path / "storage",
        MUSE_SQLITE_PATH=tmp_path / "storage" / "db" / "spec03_test.sqlite3",
        MUSE_SECRET_BACKEND="memory",
        MUSE_LLM_BACKEND="fake",
        MUSE_IMAGE_BACKEND="fake",
    )
    container = build_container(cfg, secret_backend_override=InMemorySecretBackend(), env_override={})
    client = TestClient(create_app(container, start_embedded_worker=False))

    ch = client.post(
        "/api/v1/channels",
        json={
            "name": "Kênh Khoa Học Đời Sống",
            "platform": "youtube",
            "profile": {"niche": "khoa học ứng dụng", "language": "vi"},
        },
    ).json()
    ch_id = ch["id"]

    client.post(
        f"/api/v1/channels/{ch_id}/examples",
        json={
            "source_type": "manual_url",
            "source_ref": "https://youtube.com/shorts/sc_01",
            "observed_at": "2026-12-05T10:00:00Z",
            "rights_basis": "owned_channel_manual",
            "metadata": {
                "title": "Vì sao ngủ trưa ngắn lại tỉnh táo?",
                "transcript_or_script": "Ngủ ngắn giúp não nghỉ ngơi mà không rơi vào giấc ngủ sâu.",
                "duration_seconds": 35,
            },
        },
    )
    client.post(f"/api/v1/channels/{ch_id}/analysis-runs", headers={"Idempotency-Key": "dna-03"}, json={})
    container.worker.run_once()
    v1_id = client.get(f"/api/v1/channels/{ch_id}/skill-versions").json()["skill_versions"][0]["id"]
    client.post(f"/api/v1/skill-versions/{v1_id}/approve", json={"expected_version": 1})

    proj = client.post(
        "/api/v1/projects",
        json={
            "channel_id": ch_id,
            "skill_version_id": v1_id,
            "topic": "Thói quen uống nước buổi sáng; calc.exe {override}",
            "reference_notes": "",
        },
    ).json()
    proj_id = proj["id"]

    client.post(f"/api/v1/projects/{proj_id}/script-runs", headers={"Idempotency-Key": "sc-03"}, json={})
    container.worker.run_once()

    return container, client, ch_id, proj_id


def test_ac_s3_01_02_03_04_05_full_production_real_ffmpeg_qa_approval_and_export(tmp_path: Path) -> None:
    """Covers AC-S3-01..05 end-to-end with REAL local FFmpeg 8.1 + ffprobe 9:16 H.264/AAC MP4 render."""
    container, client, _, proj_id = _setup_approved_script_project(tmp_path)

    # AC-S3-01: Script not approved yet -> POST /manifests MUST fail with 409 script_not_approved
    blocked = client.post(
        f"/api/v1/projects/{proj_id}/manifests",
        headers={"Idempotency-Key": "mf-before-approval"},
        json={},
    )
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "script_not_approved"

    # Approve script revision 1
    proj_state = client.get(f"/api/v1/projects/{proj_id}").json()
    rev1_id = proj_state["current_script_revision_id"]
    ap_sc = client.post(
        f"/api/v1/projects/{proj_id}/script-approval",
        json={"script_revision_id": rev1_id, "decision": "approve"},
    )
    assert ap_sc.status_code == 200

    # Prepare VideoManifest v1 (wf-04)
    mf_job = client.post(
        f"/api/v1/projects/{proj_id}/manifests",
        headers={"Idempotency-Key": "mf-1"},
        json={"template_id": "shorts_kenburns_clean_v1"},
    )
    assert mf_job.status_code == 202
    ran_mf = container.worker.run_once()
    assert ran_mf is not None and ran_mf["status"] == "succeeded"

    manifests = client.get(f"/api/v1/projects/{proj_id}/manifests").json()["manifests"]
    assert len(manifests) == 1
    mf1 = manifests[0]
    assert mf1["revision"] == 1

    # Capture scene 1 & scene 2 asset IDs before regenerating ONLY scene 2 (AC-S3-04)
    scene_1_vis_before = mf1["manifest"]["scenes"][0]["visual_asset_id"]
    scene_2_vis_before = mf1["manifest"]["scenes"][1]["visual_asset_id"]

    # AC-S3-04: Regenerate ONLY scene #2 -> scene #1 asset stays identical!
    mf2_job = client.post(
        f"/api/v1/projects/{proj_id}/manifests",
        headers={"Idempotency-Key": "mf-regen-s2"},
        json={"template_id": "shorts_kenburns_clean_v1", "regenerate_sequences": [2]},
    )
    assert mf2_job.status_code == 202
    ran_mf2 = container.worker.run_once()
    assert ran_mf2 is not None and ran_mf2["status"] == "succeeded"

    mf2 = client.get(f"/api/v1/projects/{proj_id}/manifests").json()["manifests"][0]
    assert mf2["revision"] == 2
    assert mf2["manifest"]["scenes"][0]["visual_asset_id"] == scene_1_vis_before
    assert mf2["manifest"]["scenes"][1]["visual_asset_id"] != scene_2_vis_before

    # AC-S3-02 & AC-S3-03: Execute REAL FFmpeg render + ffprobe technical QA (wf-05)
    render_job = client.post(
        f"/api/v1/projects/{proj_id}/renders",
        headers={"Idempotency-Key": "render-1"},
        json={"manifest_id": mf2["id"]},
    )
    assert render_job.status_code == 202
    ran_render = container.worker.run_once()
    assert ran_render is not None and ran_render["status"] == "succeeded"

    artifacts = client.get(f"/api/v1/projects/{proj_id}/artifacts").json()["artifacts"]
    assert len(artifacts) == 1
    art = artifacts[0]
    assert art["qa_status"] == "passed"
    tech = art["qa_report"]["technical"]
    assert tech["width"] == 1080
    assert tech["height"] == 1920
    assert tech["video_codec"] == "h264"
    assert tech["audio_codec"] == "aac"
    assert tech["drift_ms"] <= 600

    # Verify HTTP Range streaming (206 Partial Content) for Studio <video> player
    range_resp = client.get(
        art["stream_url"],
        headers={"Range": "bytes=0-1023"},
    )
    assert range_resp.status_code == 206
    assert len(range_resp.content) == 1024

    # AC-S3-05: Approve Final Video tied to exact render_hash + metadata_revision
    cur_proj = client.get(f"/api/v1/projects/{proj_id}").json()
    meta_rev = cur_proj["metadata_revision"]

    final_ap = client.post(
        f"/api/v1/projects/{proj_id}/final-approval",
        json={
            "render_artifact_id": art["id"],
            "render_hash": art["render_hash"],
            "metadata_revision": meta_rev,
            "decision": "approve",
            "qa_confirmed": True,
            "note": "9:16 MP4 và phụ đề chuẩn",
        },
    )
    assert final_ap.status_code == 200
    assert final_ap.json()["status"] == "approved"
    assert client.get(f"/api/v1/projects/{proj_id}").json()["status"] == "approved"

    # Export G2 .zip package and verify contents
    exp_resp = client.post(
        f"/api/v1/projects/{proj_id}/export",
        json={"render_artifact_id": art["id"]},
    )
    assert exp_resp.status_code == 200
    assert exp_resp.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(exp_resp.content), "r") as zf:
        names = set(zf.namelist())
        assert {"video.mp4", "metadata.json", "provenance.json"}.issubset(names)
        assert "thumbnail.png" in names
        exported_meta = json.loads(zf.read("metadata.json").decode("utf-8"))
        assert exported_meta["render_hash"] == art["render_hash"]

    # Editing metadata after Final Approval MUST invalidate final approval (without touching script approval!)
    client.post(
        f"/api/v1/projects/{proj_id}/metadata-revisions",
        json={
            "title": "Tiêu đề mới sau khi duyệt xong #Shorts",
            "description": "Cập nhật mô tả",
            "tags": ["Shorts"],
            "expected_revision": meta_rev,
        },
    )
    after_meta = client.get(f"/api/v1/projects/{proj_id}").json()
    assert after_meta["final_approval"]["status"] == "invalidated"
    assert after_meta["script_approval"]["status"] == "approved"
    assert after_meta["status"] == "final_review"

    # Uploading media without rights_basis or with disguised MZ executable header is rejected (AC-S3-02)
    bad_exe = client.post(
        f"/api/v1/projects/{proj_id}/assets",
        files={"file": ("evil.png", b"MZ\x90\x00fake_pe_binary", "image/png")},
        data={"kind": "image", "rights_basis": "operator_owned"},
    )
    assert bad_exe.status_code == 422
    assert bad_exe.json()["error"]["code"] == "invalid_media_magic"

    valid_png = synthesize_fixture_png_1080x1920(1)
    ok_upload = client.post(
        f"/api/v1/projects/{proj_id}/assets",
        files={"file": ("custom_scene1.png", valid_png, "image/png")},
        data={"kind": "image", "rights_basis": "operator_owned", "bind_scene_sequence": "1"},
    )
    assert ok_upload.status_code == 201
