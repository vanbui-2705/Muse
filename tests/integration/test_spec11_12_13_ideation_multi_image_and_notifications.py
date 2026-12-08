from __future__ import annotations

import base64
import json
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from fastapi.testclient import TestClient

from muse.api.app import create_app
from muse.config import AppConfig
from muse.container import AppContainer, build_container
from muse.domains.common import ProviderCallError
from muse.infrastructure.media.ffmpeg_tools import synthesize_fixture_png_1080x1920
from muse.infrastructure.providers.media_adapters import OpenAiCompatibleImageAdapter
from muse.infrastructure.providers.youtube_adapters import OfficialYouTubeDataApiAdapter
from muse.infrastructure.secrets.secret_store import InMemorySecretBackend, SecretStoreService


def _setup_app(tmp_path: Path) -> tuple[AppContainer, TestClient]:
    cfg = AppConfig(
        MUSE_STORAGE_ROOT=tmp_path / "storage",
        MUSE_SQLITE_PATH=tmp_path / "storage" / "db" / "spec11_13.sqlite3",
        MUSE_SECRET_BACKEND="memory",
        MUSE_LLM_BACKEND="fake",
        MUSE_IMAGE_BACKEND="fake",
        MUSE_YOUTUBE_BACKEND="fake",
    )
    container = build_container(cfg, secret_backend_override=InMemorySecretBackend(), env_override={})
    container.secret_store.set_secret("youtube", "yt-client-secret-spec11-13")
    client = TestClient(create_app(container, start_embedded_worker=False))
    return container, client


def test_ac_s11_01_02_skill_bound_topic_ideation_and_idempotent_project_spawn(tmp_path: Path) -> None:
    """Covers AC-S11-01 & AC-S11-02: ChannelSkill-bound Topic & Hook Ideation + idempotent 1-click project spawn."""
    container, client = _setup_app(tmp_path)

    ch = client.post(
        "/api/v1/channels",
        json={"name": "Kênh Sáng Tạo Năng Suất", "platform": "youtube", "profile": {"niche": "năng suất", "language": "vi"}},
    ).json()
    ch_id = ch["id"]

    # Blocked before ChannelSkill approval
    blocked = client.post(f"/api/v1/channels/{ch_id}/idea-proposals", json={"count": 3})
    assert blocked.status_code == 409
    assert blocked.json()["error"]["code"] == "no_approved_skill"

    # Add example -> extract DNA -> approve Skill v1
    client.post(
        f"/api/v1/channels/{ch_id}/examples",
        json={
            "source_type": "manual_url",
            "source_ref": "https://youtube.com/shorts/idea_ex_01",
            "observed_at": "2026-12-07T08:00:00Z",
            "rights_basis": "owned_channel_manual",
            "metadata": {
                "title": "Cách lên lịch ngày mới trong 3 phút",
                "transcript_or_script": "Chỉ chọn ba việc quan trọng nhất trong ngày giúp bạn tránh quá tải.",
                "duration_seconds": 34,
            },
        },
    )
    client.post(f"/api/v1/channels/{ch_id}/analysis-runs", headers={"Idempotency-Key": "dna-s11"}, json={})
    container.worker.run_once()
    v1_id = client.get(f"/api/v1/channels/{ch_id}/skill-versions").json()["skill_versions"][0]["id"]
    client.post(f"/api/v1/skill-versions/{v1_id}/approve", json={"expected_version": 1})

    # Generate 4 topic & hook ideas (injecting a forbidden phrase in focus_note to verify sanitization)
    gen = client.post(
        f"/api/v1/channels/{ch_id}/idea-proposals",
        json={"count": 4, "focus_note": "làm giàu thần tốc cho dân văn phòng"},
    )
    assert gen.status_code == 201
    proposals = gen.json()["proposals"]
    assert len(proposals) == 4
    for p in proposals:
        assert "làm giàu thần tốc" not in p["title"].lower()
        assert len(p["hook_opening"]) >= 5
        assert p["skill_version_id"] == v1_id

    listed = client.get(f"/api/v1/channels/{ch_id}/idea-proposals").json()["proposals"]
    assert len(listed) == 4

    # AC-S11-02: 1-click spawn project is idempotent on repeated clicks
    first_id = proposals[0]["id"]
    p1 = client.post(f"/api/v1/idea-proposals/{first_id}/create-project")
    assert p1.status_code == 201
    p2 = client.post(f"/api/v1/idea-proposals/{first_id}/create-project")
    assert p2.status_code == 201
    assert p1.json()["id"] == p2.json()["id"]
    assert p1.json()["skill_version_id"] == v1_id


def test_ac_s12_01_03_multi_provider_image_magic_bytes_and_youtube_analytics_v2() -> None:
    """Covers AC-S12-01 & AC-S12-03: OpenAI/Gemini Image Adapter magic-byte guard + YouTube Analytics API v2 retention."""
    secret_store = SecretStoreService(InMemorySecretBackend(), env_override={})
    secret_store.set_secret("meta", "sk-img-test-key-123")

    valid_png = synthesize_fixture_png_1080x1920(1)
    captured_headers: list[httpx.Headers] = []

    def img_mock_handler(req: httpx.Request) -> httpx.Response:
        captured_headers.append(req.headers)
        body = json.loads(req.content.decode("utf-8"))
        if "corrupt-magic" in body["prompt"]:
            bad_b64 = base64.b64encode(b"NOT_AN_IMAGE_AT_ALL").decode("ascii")
            return httpx.Response(200, json={"data": [{"b64_json": bad_b64}]})
        good_b64 = base64.b64encode(valid_png).decode("ascii")
        return httpx.Response(200, json={"data": [{"b64_json": good_b64}]})

    img_adapter = OpenAiCompatibleImageAdapter(
        secret_store,
        base_url="https://generativelanguage.googleapis.com/v1beta/openai",
        provider_label="gemini",
        default_model="imagen-3.0-generate-002",
        http_transport=httpx.MockTransport(img_mock_handler),
    )

    out_bytes, mime, metric = img_adapter.generate(prompt="9:16 editorial desk illustration")
    assert mime == "image/png"
    assert out_bytes.startswith(b"\x89PNG\r\n\x1a\n")
    assert metric.provider == "gemini"
    assert "x-meta-data-mode" not in {k.lower() for k in captured_headers[0].keys()}

    # Corrupt non-image bytes MUST be rejected with invalid_output
    with pytest.raises(ProviderCallError) as exc_info:
        img_adapter.generate(prompt="corrupt-magic test")
    assert exc_info.value.code == "invalid_output"

    # AC-S12-03: OfficialYouTubeDataApiAdapter probes YouTube Analytics API v2 for averageViewPercentage
    def yt_mock_handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "youtube/v3/videos" in url:
            return httpx.Response(
                200,
                json={"items": [{"statistics": {"viewCount": "4200", "likeCount": "310", "commentCount": "28"}}]},
            )
        if "youtubeanalytics.googleapis.com/v2/reports" in url:
            if "vid_with_avp" in url:
                return httpx.Response(200, json={"rows": [[74.6]]})
            return httpx.Response(403, json={"error": {"message": "insufficientPermissions"}})
        if "upload/youtube/v3/thumbnails/set" in url:
            if "vid_403_thumb" in url:
                return httpx.Response(403, json={"error": {"message": "forbidden"}})
            return httpx.Response(200, json={"items": [{"default": {"url": "https://i.ytimg.com/vi/ok/default.jpg"}}]})
        return httpx.Response(404)

    yt_official = OfficialYouTubeDataApiAdapter(
        client_id="cid",
        client_secret="csec",
        http_transport=httpx.MockTransport(yt_mock_handler),
    )

    m_with_avp = {m["metric_name"]: m for m in yt_official.fetch_owned_video_metrics(access_token="tok", external_video_id="vid_with_avp")}
    assert m_with_avp["views"]["value"] == 4200.0
    assert m_with_avp["average_view_percentage"]["availability"] == "available"
    assert m_with_avp["average_view_percentage"]["value"] == 74.6

    m_no_perm = {m["metric_name"]: m for m in yt_official.fetch_owned_video_metrics(access_token="tok", external_video_id="vid_no_perm")}
    assert m_no_perm["average_view_percentage"]["availability"] == "missing"
    assert m_no_perm["average_view_percentage"]["value"] is None

    assert yt_official.upload_custom_thumbnail(access_token="tok", external_video_id="vid_ok", png_bytes=valid_png) is True
    assert yt_official.upload_custom_thumbnail(access_token="tok", external_video_id="vid_403_thumb", png_bytes=valid_png) is False


def test_ac_s12_02_and_s13_01_02_thumbnail_publish_and_nonblocking_notifications(tmp_path: Path) -> None:
    """Covers AC-S12-02 & AC-S13-01/02: Non-blocking Telegram/Webhook alerts, secret redaction, and YT thumbnail upload."""
    container, client = _setup_app(tmp_path)

    sent_payloads: list[dict] = []
    fail_webhook = {"active": False}

    def notify_mock_handler(req: httpx.Request) -> httpx.Response:
        if fail_webhook["active"]:
            return httpx.Response(500, text="Internal Webhook Failure")
        sent_payloads.append(json.loads(req.content.decode("utf-8")))
        return httpx.Response(200, json={"ok": True})

    container.notification_service.http_transport = httpx.MockTransport(notify_mock_handler)

    # AC-S13-01: Store write-only Telegram Bot token in 'notify' secret slot
    secret_bot_token = "99887766:AAH_SecretTelegramBotToken_XYZ"
    save_sec = client.put(
        "/api/v1/settings/providers/notify/credentials",
        json={"secret": secret_bot_token},
    )
    assert save_sec.status_code == 200
    assert secret_bot_token not in save_sec.text

    put_cfg = client.put(
        "/api/v1/operations/notifications/settings",
        json={
            "enabled": True,
            "channel_type": "telegram",
            "telegram_chat_id": "-100123456789",
            "events": ["script_review_ready", "final_review_ready", "publish_completed", "publish_unknown_alert", "job_failed"],
        },
    )
    assert put_cfg.status_code == 200
    assert put_cfg.json()["secret_configured"] is True
    assert secret_bot_token not in put_cfg.text

    # Send test ping
    ping = client.post("/api/v1/operations/notifications/test")
    assert ping.status_code == 200
    assert ping.json()["status"] == "sent"
    assert len(sent_payloads) == 1
    assert sent_payloads[0]["chat_id"] == "-100123456789"

    # AC-S13-02 & AC-S12-02: Even if remote notification endpoint returns HTTP 500, WorkerEngine jobs STILL succeed!
    fail_webhook["active"] = True

    ch = client.post(
        "/api/v1/channels",
        json={"name": "Kênh Test Cảnh Báo", "platform": "youtube", "profile": {"niche": "khoa học", "language": "vi"}},
    ).json()
    ch_id = ch["id"]
    oauth = client.post(f"/api/v1/channels/{ch_id}/oauth/start").json()
    st = parse_qs(urlparse(oauth["authorization_url"]).query)["state"][0]
    client.get(f"/api/v1/channels/{ch_id}/oauth/callback", params={"code": "ok", "state": st})
    client.post(f"/api/v1/channels/{ch_id}/sync-owned-videos")

    client.post(f"/api/v1/channels/{ch_id}/analysis-runs", headers={"Idempotency-Key": "dna-s13"}, json={})
    container.worker.run_once()
    v1_id = client.get(f"/api/v1/channels/{ch_id}/skill-versions").json()["skill_versions"][0]["id"]
    client.post(f"/api/v1/skill-versions/{v1_id}/approve", json={"expected_version": 1})

    proj = client.post(
        "/api/v1/projects",
        json={"channel_id": ch_id, "skill_version_id": v1_id, "topic": "Mẹo đọc nhanh nhớ lâu mỗi ngày", "reference_notes": ""},
    ).json()
    proj_id = proj["id"]

    # Script generation succeeds even while Telegram webhook returns HTTP 500!
    client.post(f"/api/v1/projects/{proj_id}/script-runs", headers={"Idempotency-Key": "sc-s13"}, json={})
    sc_job = container.worker.run_once()
    assert sc_job is not None and sc_job["status"] == "succeeded"

    # Re-enable healthy webhook & run full render + publish with simulate_thumbnail_403=False then True
    fail_webhook["active"] = False
    rev1_id = client.get(f"/api/v1/projects/{proj_id}").json()["current_script_revision_id"]
    client.post(f"/api/v1/projects/{proj_id}/script-approval", json={"script_revision_id": rev1_id, "decision": "approve"})
    client.post(f"/api/v1/projects/{proj_id}/manifests", headers={"Idempotency-Key": "mf-s13"}, json={})
    container.worker.run_once()
    mf_id = client.get(f"/api/v1/projects/{proj_id}/manifests").json()["manifests"][0]["id"]
    client.post(f"/api/v1/projects/{proj_id}/renders", headers={"Idempotency-Key": "rn-s13"}, json={"manifest_id": mf_id})
    container.worker.run_once()

    art = client.get(f"/api/v1/projects/{proj_id}/artifacts").json()["artifacts"][0]
    meta_rev = client.get(f"/api/v1/projects/{proj_id}").json()["metadata_revision"]
    ap = client.post(
        f"/api/v1/projects/{proj_id}/final-approval",
        json={
            "render_artifact_id": art["id"],
            "render_hash": art["render_hash"],
            "metadata_revision": meta_rev,
            "decision": "approve",
            "qa_confirmed": True,
        },
    ).json()

    # Publish -> verifies custom thumbnail PNG is attached to external_id!
    client.post(
        f"/api/v1/projects/{proj_id}/publish",
        headers={"Idempotency-Key": "pub-s13"},
        json={"approval_id": ap["approval_id"], "privacy_status": "private"},
    )
    pub_job = container.worker.run_once()
    assert pub_job is not None and pub_job["status"] == "succeeded"
    ext_id = pub_job["output_refs"][0]["external_id"]
    assert pub_job["output_refs"][0]["thumbnail_uploaded"] is True
    assert ext_id in container.youtube_adapter.uploaded_thumbnails  # type: ignore[attr-defined]

    # Deliveries log recorded both failed (500) and sent milestones WITHOUT leaking bot token!
    deliveries_resp = client.get("/api/v1/operations/notifications/deliveries")
    assert deliveries_resp.status_code == 200
    assert secret_bot_token not in deliveries_resp.text
    statuses = {d["status"] for d in deliveries_resp.json()["deliveries"]}
    assert "failed" in statuses and "sent" in statuses
