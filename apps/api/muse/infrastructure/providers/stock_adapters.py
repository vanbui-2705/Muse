from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import httpx

from muse.domains.common import ProviderCallError
from muse.infrastructure.media.ffmpeg_tools import synthesize_fixture_png_1080x1920
from muse.infrastructure.secrets.secret_store import SecretStoreService


@dataclass(frozen=True)
class StockMediaResult:
    data: bytes
    mime: str
    kind: Literal["video", "image"]
    rights_basis: str
    provenance: dict[str, Any]


def _verify_stock_magic(data: bytes, expected_kind: Literal["video", "image"]) -> str:
    if expected_kind == "image":
        if data.startswith(b"\x89PNG\r\n\x1a\n"):
            return "image/png"
        if data.startswith(b"\xff\xd8\xff"):
            return "image/jpeg"
        raise ProviderCallError("invalid_output", "Stock image payload lacked PNG/JPEG magic bytes.")
    # MP4 ISO Base Media File Format carries 'ftyp' at byte offset 4
    if len(data) >= 12 and data[4:8] == b"ftyp":
        return "video/mp4"
    raise ProviderCallError("invalid_output", "Stock video payload lacked MP4 ftyp magic header.")


class PexelsStockAdapter:
    """Official Pexels Royalty-Free Stock Video/Photo API adapter (0 AI token cost, commercial YouTube license)."""

    def __init__(
        self,
        secret_store: SecretStoreService,
        *,
        video_search_url: str = "https://api.pexels.com/videos/search",
        photo_search_url: str = "https://api.pexels.com/v1/search",
        timeout_seconds: float = 30.0,
        http_transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._secrets = secret_store
        self.video_search_url = video_search_url
        self.photo_search_url = photo_search_url
        self.timeout_seconds = timeout_seconds
        self.transport = http_transport

    def fetch_portrait_broll(
        self,
        *,
        query: str,
        kind: Literal["video", "image"] = "image",
        allow_offline_fixture_fallback: bool = True,
    ) -> StockMediaResult:
        api_key = self._secrets.get_secret("pexels")
        if not api_key:
            if allow_offline_fixture_fallback:
                png = synthesize_fixture_png_1080x1920(2)
                return StockMediaResult(
                    data=png,
                    mime="image/png",
                    kind="image",
                    rights_basis="local_synthetic_broll",
                    provenance={
                        "source": "offline_broll_fixture",
                        "query": query.strip()[:120],
                        "note": "Chưa đặt khóa Pexels API; dùng khung B-Roll mẫu offline (0 USD).",
                    },
                )
            raise ProviderCallError("auth", "Chưa cấu hình Pexels API Key (slot 'pexels') trong kho bí mật.")

        # Official Pexels API uses `Authorization: <API_KEY>` (without Bearer prefix)
        headers = {"Authorization": api_key}
        clean_q = query.strip()[:120] or "minimalist workspace"

        try:
            with httpx.Client(timeout=self.timeout_seconds, follow_redirects=True, transport=self.transport) as client:
                if kind == "video":
                    resp = client.get(
                        self.video_search_url,
                        params={"query": clean_q, "orientation": "portrait", "per_page": 3},
                        headers=headers,
                    )
                    self._check_status(resp)
                    videos = resp.json().get("videos") or []
                    if not videos:
                        raise ProviderCallError("invalid_output", f"Pexels không tìm thấy video dọc cho '{clean_q}'.")
                    v0 = videos[0]
                    files = v0.get("video_files") or []
                    chosen = next(
                        (f for f in files if str(f.get("file_type")) == "video/mp4" and int(f.get("height") or 0) >= 720),
                        files[0] if files else None,
                    )
                    if not chosen or not chosen.get("link"):
                        raise ProviderCallError("invalid_output", "Pexels video entry lacked downloadable MP4 link.")
                    dl = client.get(str(chosen["link"]))
                    self._check_status(dl)
                    mime = _verify_stock_magic(dl.content, "video")
                    return StockMediaResult(
                        data=dl.content,
                        mime=mime,
                        kind="video",
                        rights_basis="pexels_royalty_free",
                        provenance={
                            "source": "pexels_official_api",
                            "pexels_id": v0.get("id"),
                            "page_url": v0.get("url"),
                            "author": (v0.get("user") or {}).get("name"),
                            "query": clean_q,
                        },
                    )
                else:
                    resp = client.get(
                        self.photo_search_url,
                        params={"query": clean_q, "orientation": "portrait", "per_page": 3},
                        headers=headers,
                    )
                    self._check_status(resp)
                    photos = resp.json().get("photos") or []
                    if not photos:
                        raise ProviderCallError("invalid_output", f"Pexels không tìm thấy ảnh dọc cho '{clean_q}'.")
                    p0 = photos[0]
                    src_url = (p0.get("src") or {}).get("large2x") or (p0.get("src") or {}).get("portrait")
                    if not src_url:
                        raise ProviderCallError("invalid_output", "Pexels photo entry lacked downloadable URL.")
                    dl = client.get(str(src_url))
                    self._check_status(dl)
                    mime = _verify_stock_magic(dl.content, "image")
                    return StockMediaResult(
                        data=dl.content,
                        mime=mime,
                        kind="image",
                        rights_basis="pexels_royalty_free",
                        provenance={
                            "source": "pexels_official_api",
                            "pexels_id": p0.get("id"),
                            "page_url": p0.get("url"),
                            "photographer": p0.get("photographer"),
                            "query": clean_q,
                        },
                    )
        except httpx.TimeoutException as exc:
            raise ProviderCallError("timeout", "Pexels API request timed out.") from exc
        except httpx.RequestError as exc:
            raise ProviderCallError("unavailable", f"Pexels network error: {type(exc).__name__}") from exc

    @staticmethod
    def _check_status(resp: httpx.Response) -> None:
        if resp.status_code in (401, 403):
            raise ProviderCallError("auth", f"Pexels API rejected key (HTTP {resp.status_code}).")
        if resp.status_code == 429:
            raise ProviderCallError("rate_limited", "Pexels API rate limit reached (HTTP 429).")
        if resp.status_code >= 500:
            raise ProviderCallError("unavailable", f"Pexels server error (HTTP {resp.status_code}).")
        if resp.status_code >= 400:
            raise ProviderCallError("invalid_output", f"Pexels HTTP {resp.status_code}.")
