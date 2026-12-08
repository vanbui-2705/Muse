from __future__ import annotations

from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

import httpx
from fastapi.testclient import TestClient

from muse.api.app import create_app
from muse.config import AppConfig
from muse.container import build_container
from muse.domains.channels import ChannelDnaResult, ChannelSkillRulesV1
from muse.domains.content import GeneratedScriptBundle
from muse.infrastructure.providers.llm_adapters import TopicIdeaBatch, _flatten_json_schema
from muse.infrastructure.secrets.secret_store import InMemorySecretBackend


def _assert_openai_gemini_strict_schema_compliant(node: Any, path: str = "$") -> None:
    """Recursively verifies every object node satisfies OpenAI & Gemini strict JSON Schema rules."""
    forbidden = {
        "$defs",
        "$ref",
        "default",
        "minLength",
        "maxLength",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "minItems",
        "maxItems",
    }
    if isinstance(node, dict):
        overlap = forbidden.intersection(node.keys())
        assert not overlap, f"Forbidden non-strict schema keys {overlap} found at {path}"
        if node.get("type") == "object" and isinstance(node.get("properties"), dict):
            assert node.get("additionalProperties") is False, f"Missing additionalProperties=False at {path}"
            props = set(node["properties"].keys())
            reqs = set(node.get("required") or [])
            assert props == reqs, f"OpenAI strict mode requires required==properties at {path}: missing {props - reqs}"
        for k, v in node.items():
            _assert_openai_gemini_strict_schema_compliant(v, f"{path}.{k}")
    elif isinstance(node, list):
        for idx, item in enumerate(node):
            _assert_openai_gemini_strict_schema_compliant(item, f"{path}[{idx}]")


def test_all_llm_structured_schemas_pass_strict_openai_and_gemini_rules() -> None:
    for model_cls in (ChannelDnaResult, ChannelSkillRulesV1, GeneratedScriptBundle, TopicIdeaBatch):
        flat = _flatten_json_schema(model_cls.model_json_schema())
        _assert_openai_gemini_strict_schema_compliant(flat, model_cls.__name__)


def test_hot_swap_runtime_backends_and_official_youtube_oauth_callback_and_refresh(tmp_path: Path) -> None:
    """Simulates operator booting default app, entering API keys + Client ID in /settings UI, and running OAuth + refresh."""
    cfg = AppConfig(
        MUSE_STORAGE_ROOT=tmp_path / "storage",
        MUSE_SQLITE_PATH=tmp_path / "storage" / "db" / "turnkey.sqlite3",
        MUSE_SECRET_BACKEND="memory",
    )
    container = build_container(cfg, secret_backend_override=InMemorySecretBackend(), env_override={})
    client = TestClient(create_app(container, start_embedded_worker=False))

    # 1. Out of the box: fake mode
    h0 = client.get("/api/v1/health").json()
    assert h0["llm_backend"] == "fake"
    assert h0["youtube_backend"] == "fake"

    # 2. Operator switches runtime backends live via /settings UI (zero .env edit, zero server restart!)
    rt_put = client.put(
        "/api/v1/settings/runtime-backends",
        json={
            "llm_backend": "gemini",
            "llm_model": "gemini-2.5-flash",
            "image_backend": "gemini",
            "tts_backend": "windows_sapi",
            "tts_voice_name": "vi-VN-Neural2-D",
            "youtube_backend": "official",
            "youtube_client_id": "mock_yt_oauth_client_id_local_test",
        },
    )
    assert rt_put.status_code == 200
    assert rt_put.json()["oauth_redirect_uri"] == "http://127.0.0.1:8000/api/v1/channels/oauth/callback"

    h1 = client.get("/api/v1/health").json()
    assert h1["llm_backend"] == "gemini"
    assert h1["image_backend"] == "gemini"
    assert h1["tts_backend"] == "windows_sapi"
    assert h1["youtube_backend"] == "official"

    # 3. Operator pastes Google OAuth Client Secret in /settings
    client_secret_val = "mock_yt_oauth_client_secret_local_test"
    client.put("/api/v1/settings/providers/youtube/credentials", json={"secret": client_secret_val})

    # Hook mock Google OAuth & YouTube HTTP transport onto the live official YouTube adapter
    token_calls = {"refresh": 0, "videos_401_once": True}

    def google_mock(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        if "oauth2.googleapis.com/token" in url:
            body_txt = req.content.decode("utf-8")
            assert "mock_yt_oauth_client_id_local_test" in body_txt
            assert client_secret_val in body_txt
            if "grant_type=refresh_token" in body_txt:
                token_calls["refresh"] += 1
                return httpx.Response(200, json={"access_token": "ya29.fresh_token_after_refresh"})
            return httpx.Response(
                200,
                json={
                    "access_token": "ya29.initial_expired_soon",
                    "refresh_token": "1//real_google_refresh_token",
                },
            )
        if "youtube/v3/channels" in url and "part=snippet" in url:
            return httpx.Response(
                200,
                json={"items": [{"id": "UC_REAL_USER_CHANNEL", "snippet": {"title": "Kênh Thật Của Tôi"}}]},
            )
        if "youtube/v3/channels" in url and "part=contentDetails" in url:
            if token_calls["videos_401_once"]:
                token_calls["videos_401_once"] = False
                return httpx.Response(401, json={"error": "token_expired"})
            assert req.headers["authorization"] == "Bearer ya29.fresh_token_after_refresh"
            return httpx.Response(
                200,
                json={"items": [{"contentDetails": {"relatedPlaylists": {"uploads": "UU_UPLOADS_1"}}}]},
            )
        if "youtube/v3/playlistItems" in url:
            return httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "snippet": {
                                "title": "Video Shorts Thật #1",
                                "description": "Mô tả thật",
                                "publishedAt": "2026-12-07T01:00:00Z",
                                "resourceId": {"videoId": "yt_real_vid_01"},
                            }
                        }
                    ]
                },
            )
        return httpx.Response(404)

    container.youtube_adapter._official.transport = httpx.MockTransport(google_mock)  # type: ignore[attr-defined]

    # 4. Create channel & start official OAuth
    ch = client.post(
        "/api/v1/channels",
        json={"name": "Kênh YouTube Chính Thức", "platform": "youtube", "profile": {"niche": "công nghệ", "language": "vi"}},
    ).json()
    ch_id = ch["id"]

    start = client.post(f"/api/v1/channels/{ch_id}/oauth/start")
    assert start.status_code == 200
    assert start.json()["mode"] == "official"
    qs = parse_qs(urlparse(start.json()["authorization_url"]).query)
    assert qs["client_id"] == ["mock_yt_oauth_client_id_local_test"]
    assert qs["redirect_uri"] == ["http://127.0.0.1:8000/api/v1/channels/oauth/callback"]
    state_tok = qs["state"][0]

    # 5. Google redirects browser (Accept: text/html) to fixed `/api/v1/channels/oauth/callback`
    cb = client.get(
        "/api/v1/channels/oauth/callback",
        params={"code": "4/0A_google_auth_code", "state": state_tok},
        headers={"Accept": "text/html"},
        follow_redirects=False,
    )
    assert cb.status_code == 302
    assert cb.headers["location"].endswith(f"/channels/{ch_id}")

    # Client Secret in 'youtube' slot MUST remain intact (never overwritten by access_token!)
    assert container.secret_store.get_secret("youtube") == client_secret_val

    # 6. Sync owned videos triggers 401 -> automatically refreshes via refresh_token -> imports owned video!
    synced = client.post(f"/api/v1/channels/{ch_id}/sync-owned-videos")
    assert synced.status_code == 200
    assert synced.json()["imported_count"] == 1
    assert token_calls["refresh"] == 1
