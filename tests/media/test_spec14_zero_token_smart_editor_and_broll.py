from __future__ import annotations

from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from muse.api.app import create_app
from muse.config import AppConfig
from muse.container import AppContainer, build_container
from muse.infrastructure.media.ffmpeg_tools import synthesize_fixture_png_1080x1920
from muse.infrastructure.media.smart_ffmpeg_editor import synthesize_fixture_horizontal_16x9_mp4_with_pause
from muse.infrastructure.secrets.secret_store import InMemorySecretBackend


def _setup_project(tmp_path: Path) -> tuple[AppContainer, TestClient, str]:
    cfg = AppConfig(
        MUSE_STORAGE_ROOT=tmp_path / "storage",
        MUSE_SQLITE_PATH=tmp_path / "storage" / "db" / "spec14.sqlite3",
        MUSE_SECRET_BACKEND="memory",
    )
    container = build_container(cfg, secret_backend_override=InMemorySecretBackend(), env_override={})
    client = TestClient(create_app(container, start_embedded_worker=False))

    ch = client.post(
        "/api/v1/channels",
        json={"name": "Kênh Cắt Ghép Podcast", "platform": "youtube", "profile": {"niche": "kiến thức", "language": "vi"}},
    ).json()
    ch_id = ch["id"]
    client.post(
        f"/api/v1/channels/{ch_id}/examples",
        json={
            "source_type": "manual_url",
            "source_ref": "https://youtube.com/shorts/clip_01",
            "observed_at": "2026-12-08T01:00:00Z",
            "rights_basis": "owned_channel_manual",
            "metadata": {"title": "Cắt podcast chuẩn Shorts", "transcript_or_script": "Hook ngắn 3 giây đầu.", "duration_seconds": 30},
        },
    )
    client.post(f"/api/v1/channels/{ch_id}/analysis-runs", headers={"Idempotency-Key": "dna-s14"}, json={})
    container.worker.run_once()
    v1_id = client.get(f"/api/v1/channels/{ch_id}/skill-versions").json()["skill_versions"][0]["id"]
    client.post(f"/api/v1/skill-versions/{v1_id}/approve", json={"expected_version": 1})

    proj = client.post(
        "/api/v1/projects",
        json={"channel_id": ch_id, "skill_version_id": v1_id, "topic": "Trích đoạn Podcast Năng Suất", "reference_notes": ""},
    ).json()
    return container, client, proj["id"]


def test_ac_s14_01_zero_token_srt_highlight_scanner(tmp_path: Path) -> None:
    """Covers AC-S14-01: Zero-token SRT/VTT parsing and heuristic Vietnamese hook highlight ranking."""
    container, client, _ = _setup_project(tmp_path)
    usage_before = container.ops_uc.get_usage_ledger()["total_estimated_minor"]

    sample_srt = """1
00:00:00,000 --> 00:00:06,000
Xin chào mọi người hôm nay thời tiết khá bình thường chúng ta bắt đầu buổi nói chuyện dài nhé.

2
00:00:06,500 --> 00:00:16,000
Chúng ta kiểm tra âm thanh micro một chút trước khi đi vào nội dung chính của tuần này.

3
00:00:20,000 --> 00:00:28,000
Tại sao 80% người mới rèn thói quen lại mắc sai lầm thầm lặng này ngay trong tuần đầu tiên?

4
00:00:28,200 --> 00:00:38,000
Bí quyết nằm ở quy tắc 3 bước chia nhỏ khối lượng công việc để não không bao giờ bị choáng ngợp.

5
00:00:38,300 --> 00:00:46,000
Áp dụng ngay tối nay bạn sẽ thấy tốc độ hoàn thành mục tiêu tăng gấp đôi mà vẫn nhẹ nhàng.
"""

    resp = client.post(
        "/api/v1/smart-edit/highlight-scan",
        json={"transcript_text": sample_srt, "min_sec": 15, "max_sec": 35, "max_clips": 3},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["ai_tokens_used"] == 0
    assert data["total_cues_parsed"] >= 5
    assert len(data["highlights"]) >= 1
    # Top highlight should capture the curiosity hook starting at 20,000ms
    best = max(data["highlights"], key=lambda h: h["score"])
    assert best["start_ms"] == 20000
    assert best["score"] >= 80.0

    # Zero AI tokens/cost charged to provider_usage!
    usage_after = container.ops_uc.get_usage_ledger()["total_estimated_minor"]
    assert usage_after == usage_before


def test_ac_s14_02_03_real_ffmpeg_silence_jumpcut_blur_split_and_pexels_broll(tmp_path: Path) -> None:
    """Covers AC-S14-02 & AC-S14-03: Real FFmpeg silence jump-cut, 16:9->9:16 blur & split-screen, and Pexels B-Roll."""
    container, client, proj_id = _setup_project(tmp_path)

    # AC-S14-03: Configure write-only Pexels API key and fetch licensed portrait B-Roll via mock transport
    valid_png = synthesize_fixture_png_1080x1920(3)

    def pexels_mock(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "api.pexels.com/v1/search" in url:
            assert req.headers["authorization"] == "pexels_free_key_777"
            return httpx.Response(
                200,
                json={
                    "photos": [
                        {
                            "id": 99881,
                            "url": "https://www.pexels.com/photo/desk-99881/",
                            "photographer": "Minh Tran",
                            "src": {"large2x": "https://images.pexels.com/photos/99881/desk.png"},
                        }
                    ]
                },
            )
        if "images.pexels.com" in url:
            return httpx.Response(200, content=valid_png)
        return httpx.Response(404)

    container.stock_adapter.transport = httpx.MockTransport(pexels_mock)
    client.put("/api/v1/settings/providers/pexels/credentials", json={"secret": "pexels_free_key_777"})

    broll_resp = client.post(
        f"/api/v1/projects/{proj_id}/stock-broll/fetch",
        json={"query": "minimalist workspace", "kind": "image"},
    )
    assert broll_resp.status_code == 201
    broll_asset = broll_resp.json()
    assert broll_asset["rights_basis"] == "pexels_royalty_free"
    assert broll_asset["provenance"]["photographer"] == "Minh Tran"

    # Synthesize a real 1280x720 (16:9) MP4 clip (4.2s total with a 1.2s silent dead-air gap in the middle!)
    raw_16x9_mp4 = synthesize_fixture_horizontal_16x9_mp4_with_pause(tmp_path / "gen_16x9")
    up_vid = client.post(
        f"/api/v1/projects/{proj_id}/assets",
        files={"file": ("podcast_16x9.mp4", raw_16x9_mp4, "video/mp4")},
        data={"kind": "video", "rights_basis": "owned_channel_original", "source_note": "Raw 16:9 podcast"},
    )
    assert up_vid.status_code == 201
    primary_vid_id = up_vid.json()["id"]

    usage_before_render = container.ops_uc.get_usage_ledger()["total_estimated_minor"]

    # AC-S14-02A: Render blur_canvas_16x9 WITH trim_silence=True + Karaoke SRT + -14 LUFS
    srt_short = """1
00:00:00,000 --> 00:00:02,800
Bí quyết cắt khoảng lặng tự động không tốn một token AI nào!
"""
    blur_res = client.post(
        f"/api/v1/projects/{proj_id}/smart-edit/render",
        json={
            "primary_asset_id": primary_vid_id,
            "layout_mode": "blur_canvas_16x9",
            "trim_silence": True,
            "normalize_lufs": True,
            "subtitle_text": srt_short,
        },
    )
    assert blur_res.status_code == 201
    blur_body = blur_res.json()
    assert blur_body["ai_tokens_used"] == 0
    # Verify 1.2s silence was detected and trimmed down from ~4200ms to ~3160ms!
    assert blur_body["stats"]["silences_removed_count"] >= 1
    assert blur_body["stats"]["output_duration_ms"] < blur_body["stats"]["input_duration_ms"] - 600
    assert blur_body["artifact"]["qa_status"] == "passed"
    assert blur_body["artifact"]["qa_report"]["technical"]["width"] == 1080
    assert blur_body["artifact"]["qa_report"]["technical"]["height"] == 1920

    # AC-S14-02B: Render split_top_bottom combining top 16:9 video + bottom Pexels B-Roll!
    split_res = client.post(
        f"/api/v1/projects/{proj_id}/smart-edit/render",
        json={
            "primary_asset_id": primary_vid_id,
            "secondary_asset_id": broll_asset["id"],
            "layout_mode": "split_top_bottom",
            "trim_silence": False,
            "normalize_lufs": True,
            "subtitle_text": srt_short,
        },
    )
    assert split_res.status_code == 201
    split_art = split_res.json()["artifact"]
    assert split_art["qa_status"] == "passed"
    assert split_art["qa_report"]["technical"]["width"] == 1080
    assert split_art["qa_report"]["technical"]["height"] == 1920
    assert split_art["thumbnail_url"] is not None

    # Confirm 0 AI token cost spent across both Smart Edit renders!
    usage_after_render = container.ops_uc.get_usage_ledger()["total_estimated_minor"]
    assert usage_after_render == usage_before_render
