from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal, Protocol
from urllib.parse import urlencode

import httpx

from muse.domains.common import ProviderCallError, ValidationDomainError, new_id
from muse.logging_utils import GLOBAL_REDACTOR


@dataclass(frozen=True)
class OAuthTokenBundle:
    access_token: str
    refresh_token: str
    external_channel_id: str
    channel_title: str


@dataclass(frozen=True)
class ReconcileProbeResult:
    outcome: Literal["completed", "incomplete", "absent", "ambiguous"]
    external_id: str | None = None
    bytes_received: int = 0


class YouTubePublishPort(Protocol):
    def build_authorization_url(self, *, state: str, code_challenge: str, redirect_uri: str) -> str: ...
    def exchange_code(self, *, code: str, code_verifier: str, redirect_uri: str) -> OAuthTokenBundle: ...
    def refresh_access_token(self, *, refresh_token: str) -> str: ...
    def start_resumable_upload(
        self,
        *,
        access_token: str,
        title: str,
        description: str,
        tags: list[str],
        privacy_status: str,
        total_bytes: int,
        publish_at: str | None = None,
    ) -> str: ...
    def transfer_resumable_bytes(
        self,
        *,
        session_uri: str,
        access_token: str,
        mp4_bytes: bytes,
        start_offset: int = 0,
    ) -> str: ...
    def probe_resumable_session(
        self,
        *,
        session_uri: str,
        access_token: str,
        total_bytes: int,
    ) -> ReconcileProbeResult: ...
    def list_owned_channel_videos(
        self,
        *,
        access_token: str,
        max_results: int = 10,
    ) -> list[dict[str, Any]]: ...
    def fetch_owned_video_metrics(
        self,
        *,
        access_token: str,
        external_video_id: str,
    ) -> list[dict[str, Any]]: ...
    def upload_custom_thumbnail(
        self,
        *,
        access_token: str,
        external_video_id: str,
        png_bytes: bytes,
    ) -> bool: ...


class FakeYouTubePublishAdapter:
    """Deterministic in-memory simulator of YouTube OAuth 2.0 + Resumable Upload + Owned Channel Sync (SPEC_04 & SPEC_07)."""

    def __init__(self) -> None:
        self.next_failure_mode: Literal[
            "none",
            "auth_401",
            "quota_403",
            "timeout_during_transfer",
        ] = "none"
        self.mock_oauth_channel_id: str = "UC_OWNED_CHANNEL_A"
        self.mock_oauth_channel_title: str = "Owned Channel A"
        self.sessions: dict[str, dict[str, Any]] = {}
        self.insert_session_calls: int = 0
        self.uploaded_thumbnails: dict[str, int] = {}
        self.simulate_thumbnail_403: bool = False
        self.mock_analytics_avp: float | None = None
        self.mock_owned_videos: list[dict[str, Any]] = [
            {
                "video_id": "yt_owned_sample_01",
                "title": "3 thói quen đọc sách sâu không quên #Shorts",
                "description": "Tổng kết từ kênh sở hữu qua videos.list",
                "published_at": "2026-12-01T09:00:00Z",
                "duration_seconds": 42,
            },
            {
                "video_id": "yt_owned_sample_02",
                "title": "Vì sao ghi chú tay giúp nhớ lâu hơn? #Shorts",
                "description": "Ví dụ chính chủ thứ hai",
                "published_at": "2026-12-03T09:00:00Z",
                "duration_seconds": 38,
            },
        ]

    def build_authorization_url(self, *, state: str, code_challenge: str, redirect_uri: str) -> str:
        qs = urlencode(
            {
                "response_type": "code",
                "state": state,
                "code_challenge": code_challenge,
                "redirect_uri": redirect_uri,
                "scope": (
                    "https://www.googleapis.com/auth/youtube.upload "
                    "https://www.googleapis.com/auth/youtube.readonly "
                    "https://www.googleapis.com/auth/yt-analytics.readonly"
                ),
            }
        )
        return f"https://accounts.google.com/o/oauth2/v2/auth?{qs}"

    def exchange_code(self, *, code: str, code_verifier: str, redirect_uri: str) -> OAuthTokenBundle:
        if code == "invalid_code":
            raise ProviderCallError("auth", "Invalid OAuth authorization code.")
        access_tok = f"ya29.fake_access_{new_id('tok')}"
        refresh_tok = f"1//fake_refresh_{new_id('rtok')}"
        GLOBAL_REDACTOR.register(access_tok)
        GLOBAL_REDACTOR.register(refresh_tok)
        return OAuthTokenBundle(
            access_token=access_tok,
            refresh_token=refresh_tok,
            external_channel_id=self.mock_oauth_channel_id,
            channel_title=self.mock_oauth_channel_title,
        )

    def refresh_access_token(self, *, refresh_token: str) -> str:
        if not refresh_token:
            raise ProviderCallError("auth", "Missing YouTube refresh token.")
        new_tok = f"ya29.fake_refreshed_{new_id('tok')}"
        GLOBAL_REDACTOR.register(new_tok)
        return new_tok

    def start_resumable_upload(
        self,
        *,
        access_token: str,
        title: str,
        description: str,
        tags: list[str],
        privacy_status: str,
        total_bytes: int,
        publish_at: str | None = None,
    ) -> str:
        self.insert_session_calls += 1
        if self.next_failure_mode == "auth_401":
            self.next_failure_mode = "none"
            raise ProviderCallError("auth", "YouTube OAuth token expired or revoked (HTTP 401).")
        if self.next_failure_mode == "quota_403":
            self.next_failure_mode = "none"
            raise ProviderCallError("budget", "YouTube Data API daily upload quota exceeded (HTTP 403).")

        session_id = new_id("ytsess")
        session_uri = f"https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id={session_id}"
        GLOBAL_REDACTOR.register(session_uri)
        self.sessions[session_uri] = {
            "title": title,
            "privacy_status": privacy_status,
            "publish_at": publish_at,
            "total_bytes": total_bytes,
            "bytes_received": 0,
            "external_id": None,
            "expired": False,
        }
        return session_uri

    def transfer_resumable_bytes(
        self,
        *,
        session_uri: str,
        access_token: str,
        mp4_bytes: bytes,
        start_offset: int = 0,
    ) -> str:
        sess = self.sessions.get(session_uri)
        if not sess or sess.get("expired"):
            raise ProviderCallError("invalid_output", "Resumable upload session expired or not found.")

        if self.next_failure_mode == "timeout_during_transfer":
            self.next_failure_mode = "none"
            sess["bytes_received"] = max(1, len(mp4_bytes) // 2)
            raise ProviderCallError("timeout", "Network timeout while streaming MP4 bytes to YouTube.")

        sess["bytes_received"] = len(mp4_bytes)
        if not sess["external_id"]:
            sess["external_id"] = f"yt_{new_id('vid')[-11:]}"
        return str(sess["external_id"])

    def probe_resumable_session(
        self,
        *,
        session_uri: str,
        access_token: str,
        total_bytes: int,
    ) -> ReconcileProbeResult:
        sess = self.sessions.get(session_uri)
        if not sess or sess.get("expired"):
            return ReconcileProbeResult(outcome="absent")
        if sess["external_id"] and sess["bytes_received"] >= total_bytes:
            return ReconcileProbeResult(outcome="completed", external_id=str(sess["external_id"]), bytes_received=total_bytes)
        return ReconcileProbeResult(outcome="incomplete", bytes_received=int(sess["bytes_received"]))

    def list_owned_channel_videos(
        self,
        *,
        access_token: str,
        max_results: int = 10,
    ) -> list[dict[str, Any]]:
        if not access_token:
            raise ProviderCallError("auth", "Missing YouTube access token.")
        return list(self.mock_owned_videos[:max_results])

    def fetch_owned_video_metrics(
        self,
        *,
        access_token: str,
        external_video_id: str,
    ) -> list[dict[str, Any]]:
        if not access_token:
            raise ProviderCallError("auth", "Missing YouTube access token.")
        # Simulates YouTube Data API v3 videos.list(part=statistics): views/likes/comments available,
        # while Analytics-only metrics (impressions_ctr, average_view_percentage) are honestly marked missing!
        avp_entry: dict[str, Any] = (
            {"metric_name": "average_view_percentage", "availability": "available", "value": float(self.mock_analytics_avp), "unit": "percent"}
            if self.mock_analytics_avp is not None
            else {"metric_name": "average_view_percentage", "availability": "missing", "value": None, "unit": "percent"}
        )
        return [
            {"metric_name": "views", "availability": "available", "value": 1850.0, "unit": "count"},
            {"metric_name": "likes", "availability": "available", "value": 142.0, "unit": "count"},
            {"metric_name": "comments", "availability": "available", "value": 19.0, "unit": "count"},
            {"metric_name": "impressions_ctr", "availability": "missing", "value": None, "unit": "percent"},
            avp_entry,
        ]

    def upload_custom_thumbnail(
        self,
        *,
        access_token: str,
        external_video_id: str,
        png_bytes: bytes,
    ) -> bool:
        if not access_token or not png_bytes.startswith(b"\x89PNG"):
            return False
        if self.simulate_thumbnail_403:
            return False
        self.uploaded_thumbnails[external_video_id] = len(png_bytes)
        return True


class OfficialYouTubeDataApiAdapter:
    """Official YouTube Data API v3 Resumable Upload, OAuth2, Scheduled Publish & Owned Video Sync adapter."""

    def __init__(
        self,
        *,
        client_id: str = "",
        client_secret: str = "",
        client_id_getter: Any = None,
        client_secret_getter: Any = None,
        timeout_seconds: float = 60.0,
        http_transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._static_client_id = client_id
        self._static_client_secret = client_secret
        self._client_id_getter = client_id_getter
        self._client_secret_getter = client_secret_getter
        self.timeout_seconds = timeout_seconds
        self.transport = http_transport
        if client_secret:
            GLOBAL_REDACTOR.register(client_secret)

    @property
    def client_id(self) -> str:
        if callable(self._client_id_getter):
            val = str(self._client_id_getter() or "").strip()
            if val:
                return val
        return self._static_client_id.strip()

    @property
    def client_secret(self) -> str:
        if callable(self._client_secret_getter):
            val = str(self._client_secret_getter() or "").strip()
            if val:
                GLOBAL_REDACTOR.register(val)
                return val
        return self._static_client_secret.strip()

    def _require_oauth_client_credentials(self) -> tuple[str, str]:
        cid = self.client_id
        csec = self.client_secret
        if not cid or not csec:
            raise ValidationDomainError(
                "youtube_oauth_not_configured",
                "Chưa cấu hình đủ YouTube OAuth Client ID và Client Secret tại màn hình /settings.",
            )
        return cid, csec

    def build_authorization_url(self, *, state: str, code_challenge: str, redirect_uri: str) -> str:
        cid, _ = self._require_oauth_client_credentials()
        qs = urlencode(
            {
                "client_id": cid,
                "redirect_uri": redirect_uri,
                "response_type": "code",
                "scope": (
                    "https://www.googleapis.com/auth/youtube.upload "
                    "https://www.googleapis.com/auth/youtube.readonly "
                    "https://www.googleapis.com/auth/yt-analytics.readonly"
                ),
                "access_type": "offline",
                "prompt": "consent",
                "state": state,
                "code_challenge": code_challenge,
                "code_challenge_method": "S256",
            }
        )
        return f"https://accounts.google.com/o/oauth2/v2/auth?{qs}"

    def exchange_code(self, *, code: str, code_verifier: str, redirect_uri: str) -> OAuthTokenBundle:
        cid, csec = self._require_oauth_client_credentials()
        with httpx.Client(timeout=self.timeout_seconds, transport=self.transport) as client:
            tok_resp = client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": cid,
                    "client_secret": csec,
                    "code": code,
                    "code_verifier": code_verifier,
                    "grant_type": "authorization_code",
                    "redirect_uri": redirect_uri,
                },
            )
            if tok_resp.status_code >= 400:
                raise ProviderCallError("auth", f"Google OAuth token exchange failed (HTTP {tok_resp.status_code}).")
            tok_json = tok_resp.json()
            access_token = str(tok_json["access_token"])
            refresh_token = str(tok_json.get("refresh_token") or "")
            GLOBAL_REDACTOR.register(access_token)
            GLOBAL_REDACTOR.register(refresh_token)

            ch_resp = client.get(
                "https://www.googleapis.com/youtube/v3/channels?part=snippet&mine=true",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if ch_resp.status_code >= 400:
                raise ProviderCallError("auth", "Failed to verify owned YouTube channel identity.")
            items = ch_resp.json().get("items") or []
            if not items:
                raise ProviderCallError("auth", "Google account has no YouTube channel.")
            ext_id = str(items[0]["id"])
            ch_title = str(items[0].get("snippet", {}).get("title") or ext_id)
            return OAuthTokenBundle(
                access_token=access_token,
                refresh_token=refresh_token,
                external_channel_id=ext_id,
                channel_title=ch_title,
            )

    def start_resumable_upload(
        self,
        *,
        access_token: str,
        title: str,
        description: str,
        tags: list[str],
        privacy_status: str,
        total_bytes: int,
        publish_at: str | None = None,
    ) -> str:
        status_block: dict[str, Any] = {
            "privacyStatus": privacy_status,
            "selfDeclaredMadeForKids": False,
        }
        if publish_at:
            status_block["publishAt"] = publish_at

        body = {
            "snippet": {"title": title, "description": description, "tags": tags, "categoryId": "22"},
            "status": status_block,
        }
        try:
            with httpx.Client(timeout=self.timeout_seconds, transport=self.transport) as client:
                resp = client.post(
                    "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&part=snippet,status",
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": "application/json; charset=UTF-8",
                        "X-Upload-Content-Length": str(total_bytes),
                        "X-Upload-Content-Type": "video/mp4",
                    },
                    content=json.dumps(body).encode("utf-8"),
                )
        except httpx.TimeoutException as exc:
            raise ProviderCallError("timeout", "Timed out initiating YouTube resumable session.") from exc

        if resp.status_code in (401, 403):
            code = "budget" if "quota" in resp.text.lower() else "auth"
            raise ProviderCallError(code, f"YouTube upload initiation rejected (HTTP {resp.status_code}).")  # type: ignore[arg-type]
        if resp.status_code >= 400 or "Location" not in resp.headers:
            raise ProviderCallError("unavailable", f"YouTube did not return resumable Location (HTTP {resp.status_code}).")

        loc = resp.headers["Location"]
        GLOBAL_REDACTOR.register(loc)
        return loc

    def transfer_resumable_bytes(
        self,
        *,
        session_uri: str,
        access_token: str,
        mp4_bytes: bytes,
        start_offset: int = 0,
    ) -> str:
        total = len(mp4_bytes)
        chunk = mp4_bytes[start_offset:]
        headers = {
            "Authorization": f"Bearer {access_token}",
            "Content-Length": str(len(chunk)),
            "Content-Type": "video/mp4",
        }
        if start_offset > 0:
            headers["Content-Range"] = f"bytes {start_offset}-{total - 1}/{total}"

        try:
            with httpx.Client(timeout=self.timeout_seconds, transport=self.transport) as client:
                resp = client.put(session_uri, headers=headers, content=chunk)
        except httpx.TimeoutException as exc:
            raise ProviderCallError("timeout", "Timed out transferring MP4 bytes to YouTube.") from exc

        if resp.status_code in (200, 201):
            return str(resp.json()["id"])
        raise ProviderCallError("unavailable", f"YouTube resumable transfer returned HTTP {resp.status_code}.")

    def probe_resumable_session(
        self,
        *,
        session_uri: str,
        access_token: str,
        total_bytes: int,
    ) -> ReconcileProbeResult:
        try:
            with httpx.Client(timeout=self.timeout_seconds, transport=self.transport) as client:
                resp = client.put(
                    session_uri,
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Length": "0",
                        "Content-Range": f"bytes */{total_bytes}",
                    },
                )
        except httpx.RequestError:
            return ReconcileProbeResult(outcome="ambiguous")

        if resp.status_code in (200, 201):
            return ReconcileProbeResult(outcome="completed", external_id=str(resp.json()["id"]), bytes_received=total_bytes)
        if resp.status_code == 308:
            rng = resp.headers.get("Range", "")
            rec = int(rng.split("-")[-1]) + 1 if "-" in rng and rng.split("-")[-1].isdigit() else 0
            return ReconcileProbeResult(outcome="incomplete", bytes_received=rec)
        if resp.status_code in (404, 410):
            return ReconcileProbeResult(outcome="absent")
        return ReconcileProbeResult(outcome="ambiguous")

    def list_owned_channel_videos(
        self,
        *,
        access_token: str,
        max_results: int = 10,
    ) -> list[dict[str, Any]]:
        with httpx.Client(timeout=self.timeout_seconds, transport=self.transport) as client:
            ch_resp = client.get(
                "https://www.googleapis.com/youtube/v3/channels?part=contentDetails&mine=true",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if ch_resp.status_code >= 400:
                raise ProviderCallError("auth", f"YouTube channels.list failed (HTTP {ch_resp.status_code}).")
            items = ch_resp.json().get("items") or []
            if not items:
                return []
            uploads_pl = items[0]["contentDetails"]["relatedPlaylists"]["uploads"]
            pl_resp = client.get(
                f"https://www.googleapis.com/youtube/v3/playlistItems?part=snippet&playlistId={uploads_pl}&maxResults={max_results}",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if pl_resp.status_code >= 400:
                raise ProviderCallError("unavailable", f"YouTube playlistItems.list failed (HTTP {pl_resp.status_code}).")
            results: list[dict[str, Any]] = []
            for it in pl_resp.json().get("items") or []:
                snip = it.get("snippet") or {}
                vid = snip.get("resourceId", {}).get("videoId")
                if vid:
                    results.append(
                        {
                            "video_id": str(vid),
                            "title": str(snip.get("title") or vid),
                            "description": str(snip.get("description") or ""),
                            "published_at": str(snip.get("publishedAt") or ""),
                            "duration_seconds": None,
                        }
                    )
            return results

    def fetch_owned_video_metrics(
        self,
        *,
        access_token: str,
        external_video_id: str,
    ) -> list[dict[str, Any]]:
        with httpx.Client(timeout=self.timeout_seconds, transport=self.transport) as client:
            resp = client.get(
                f"https://www.googleapis.com/youtube/v3/videos?part=statistics&id={external_video_id}",
                headers={"Authorization": f"Bearer {access_token}"},
            )
            if resp.status_code >= 400:
                raise ProviderCallError("unavailable", f"YouTube videos.list failed (HTTP {resp.status_code}).")
            items = resp.json().get("items") or []
            stats = items[0].get("statistics", {}) if items else {}

            def _metric(name: str, key: str, unit: str = "count") -> dict[str, Any]:
                raw = stats.get(key)
                if raw is None:
                    return {"metric_name": name, "availability": "missing", "value": None, "unit": unit}
                return {"metric_name": name, "availability": "available", "value": float(raw), "unit": unit}

            avp_metric: dict[str, Any] = {
                "metric_name": "average_view_percentage",
                "availability": "missing",
                "value": None,
                "unit": "percent",
            }
            # Probe Official YouTube Analytics API v2 for owned-channel retention (SPEC_12 / AN-01)
            try:
                an_resp = client.get(
                    "https://youtubeanalytics.googleapis.com/v2/reports",
                    params={
                        "ids": "channel==MINE",
                        "startDate": "2020-01-01",
                        "endDate": "2030-12-31",
                        "metrics": "averageViewPercentage",
                        "filters": f"video=={external_video_id}",
                    },
                    headers={"Authorization": f"Bearer {access_token}"},
                )
                if an_resp.status_code == 200:
                    rows = an_resp.json().get("rows") or []
                    if rows and rows[0] and rows[0][0] is not None:
                        avp_metric = {
                            "metric_name": "average_view_percentage",
                            "availability": "available",
                            "value": float(rows[0][0]),
                            "unit": "percent",
                        }
            except Exception:
                # Honest missing != 0 fallback if Analytics scope or retention row is unavailable
                pass

            return [
                _metric("views", "viewCount"),
                _metric("likes", "likeCount"),
                _metric("comments", "commentCount"),
                {"metric_name": "impressions_ctr", "availability": "missing", "value": None, "unit": "percent"},
                avp_metric,
            ]

    def upload_custom_thumbnail(
        self,
        *,
        access_token: str,
        external_video_id: str,
        png_bytes: bytes,
    ) -> bool:
        """Uploads 1080x1920 PNG thumbnail via YouTube Data API v3 thumbnails.set; returns False non-fatally on 403."""
        try:
            with httpx.Client(timeout=self.timeout_seconds, transport=self.transport) as client:
                resp = client.post(
                    f"https://www.googleapis.com/upload/youtube/v3/thumbnails/set?videoId={external_video_id}&uploadType=media",
                    headers={
                        "Authorization": f"Bearer {access_token}",
                        "Content-Type": "image/png",
                        "Content-Length": str(len(png_bytes)),
                    },
                    content=png_bytes,
                )
            return resp.status_code in (200, 201)
        except Exception:
            return False

    def refresh_access_token(self, *, refresh_token: str) -> str:
        cid, csec = self._require_oauth_client_credentials()
        with httpx.Client(timeout=self.timeout_seconds, transport=self.transport) as client:
            resp = client.post(
                "https://oauth2.googleapis.com/token",
                data={
                    "client_id": cid,
                    "client_secret": csec,
                    "refresh_token": refresh_token,
                    "grant_type": "refresh_token",
                },
            )
        if resp.status_code >= 400:
            raise ProviderCallError("auth", f"Google OAuth refresh_token exchange failed (HTTP {resp.status_code}).")
        new_access = str(resp.json()["access_token"])
        GLOBAL_REDACTOR.register(new_access)
        return new_access


class DynamicRoutingYouTubeAdapter:
    """Hot-swappable YouTube adapter switching between Fake offline simulator and Official YouTube Data/Analytics APIs."""

    def __init__(
        self,
        *,
        fake: FakeYouTubePublishAdapter,
        official: OfficialYouTubeDataApiAdapter,
        runtime_getter: Any,
    ) -> None:
        self._fake = fake
        self._official = official
        self._runtime_getter = runtime_getter

    @property
    def is_official(self) -> bool:
        return str(self._runtime_getter().get("youtube_backend") or "fake") == "official"

    def _active(self) -> YouTubePublishPort:
        return self._official if self.is_official else self._fake

    def __getattr__(self, name: str) -> Any:
        # Delegate test-inspection properties (next_failure_mode, insert_session_calls, uploaded_thumbnails, etc.) to fake
        return getattr(self._fake, name)

    def __setattr__(self, name: str, value: Any) -> None:
        if name in ("_fake", "_official", "_runtime_getter"):
            object.__setattr__(self, name, value)
        elif hasattr(self._fake, name):
            setattr(self._fake, name, value)
        else:
            object.__setattr__(self, name, value)

    def build_authorization_url(self, *, state: str, code_challenge: str, redirect_uri: str) -> str:
        return self._active().build_authorization_url(state=state, code_challenge=code_challenge, redirect_uri=redirect_uri)

    def exchange_code(self, *, code: str, code_verifier: str, redirect_uri: str) -> OAuthTokenBundle:
        return self._active().exchange_code(code=code, code_verifier=code_verifier, redirect_uri=redirect_uri)

    def refresh_access_token(self, *, refresh_token: str) -> str:
        return self._active().refresh_access_token(refresh_token=refresh_token)

    def start_resumable_upload(
        self,
        *,
        access_token: str,
        title: str,
        description: str,
        tags: list[str],
        privacy_status: str,
        total_bytes: int,
        publish_at: str | None = None,
    ) -> str:
        return self._active().start_resumable_upload(
            access_token=access_token,
            title=title,
            description=description,
            tags=tags,
            privacy_status=privacy_status,
            total_bytes=total_bytes,
            publish_at=publish_at,
        )

    def transfer_resumable_bytes(
        self,
        *,
        session_uri: str,
        access_token: str,
        mp4_bytes: bytes,
        start_offset: int = 0,
    ) -> str:
        return self._active().transfer_resumable_bytes(
            session_uri=session_uri,
            access_token=access_token,
            mp4_bytes=mp4_bytes,
            start_offset=start_offset,
        )

    def probe_resumable_session(
        self,
        *,
        session_uri: str,
        access_token: str,
        total_bytes: int,
    ) -> ReconcileProbeResult:
        return self._active().probe_resumable_session(
            session_uri=session_uri,
            access_token=access_token,
            total_bytes=total_bytes,
        )

    def list_owned_channel_videos(self, *, access_token: str, max_results: int = 10) -> list[dict[str, Any]]:
        return self._active().list_owned_channel_videos(access_token=access_token, max_results=max_results)

    def fetch_owned_video_metrics(self, *, access_token: str, external_video_id: str) -> list[dict[str, Any]]:
        return self._active().fetch_owned_video_metrics(access_token=access_token, external_video_id=external_video_id)

    def upload_custom_thumbnail(self, *, access_token: str, external_video_id: str, png_bytes: bytes) -> bool:
        return self._active().upload_custom_thumbnail(
            access_token=access_token,
            external_video_id=external_video_id,
            png_bytes=png_bytes,
        )
