from __future__ import annotations

import hashlib
import os
import shutil
from dataclasses import dataclass
from pathlib import Path

from muse.domains.common import ValidationDomainError

ALLOWED_MIMES: dict[str, set[str]] = {
    "image": {"image/png", "image/jpeg", "image/webp"},
    "video": {"video/mp4"},
    "audio": {"audio/mpeg", "audio/wav", "audio/x-wav", "audio/mp4", "audio/aac"},
    "subtitle": {"text/plain", "text/vtt", "application/x-subrip"},
    "document": {"text/plain", "application/json"},
}


def detect_magic_mime(head: bytes, declared_mime: str) -> str:
    """Checks basic binary magic headers to block disguised executables or mismatched uploads."""
    if head.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if head.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "image/webp"
    if len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio/wav"
    if len(head) >= 12 and head[4:8] == b"ftyp":
        return declared_mime if declared_mime in ("video/mp4", "audio/mp4") else "video/mp4"
    if head.startswith(b"ID3") or (len(head) >= 2 and head[0] == 0xFF and (head[1] & 0xE0) == 0xE0):
        return "audio/mpeg"
    if head.startswith(b"MZ"):
        raise ValidationDomainError("invalid_media_magic", "Executable binaries are forbidden in managed media storage.")
    return declared_mime


@dataclass(frozen=True)
class StoredFileInfo:
    relative_path: str
    sha256: str
    size_bytes: int
    mime: str


class ManagedFileStore:
    """Enforces canonical root confinement, atomic writes, SHA-256 checksums, and orphan temp cleanup."""

    def __init__(self, root_dir: Path, *, max_upload_bytes: int = 104_857_600) -> None:
        self.root_dir = root_dir.resolve()
        self.max_upload_bytes = max_upload_bytes
        self.assets_dir = self.root_dir / "assets"
        self.tmp_dir = self.root_dir / "tmp"
        self.renders_dir = self.root_dir / "renders"
        for sub in (self.assets_dir, self.tmp_dir, self.renders_dir):
            sub.mkdir(parents=True, exist_ok=True)

    def resolve_safe_relative(self, relative_path: str) -> Path:
        if not relative_path or os.path.isabs(relative_path):
            raise ValidationDomainError("invalid_path", "Path must be a non-empty relative path inside managed storage.")
        norm = Path(relative_path)
        if ".." in norm.parts or norm.drive or norm.root:
            raise ValidationDomainError("path_traversal", "Path traversal sequences ('..') are forbidden.")
        candidate = (self.root_dir / norm).resolve()
        try:
            candidate.relative_to(self.root_dir)
        except ValueError as exc:
            raise ValidationDomainError("path_escape", "Resolved path escapes managed storage root.") from exc
        return candidate

    def store_bytes_atomically(
        self,
        *,
        kind: str,
        target_relative_path: str,
        data: bytes,
        declared_mime: str,
    ) -> StoredFileInfo:
        if kind not in ALLOWED_MIMES:
            raise ValidationDomainError("invalid_asset_kind", f"Unsupported asset kind: {kind}")
        size = len(data)
        if size == 0:
            raise ValidationDomainError("empty_file", "Uploaded media cannot be empty.")
        if size > self.max_upload_bytes:
            raise ValidationDomainError(
                "file_too_large",
                f"Media size {size} exceeds limit {self.max_upload_bytes} bytes.",
            )
        detected_mime = detect_magic_mime(data[:32], declared_mime)
        if detected_mime not in ALLOWED_MIMES[kind]:
            raise ValidationDomainError(
                "disallowed_mime",
                f"MIME '{detected_mime}' is not allowed for kind '{kind}'.",
            )

        dest_path = self.resolve_safe_relative(target_relative_path)
        dest_path.parent.mkdir(parents=True, exist_ok=True)
        sha256 = hashlib.sha256(data).hexdigest()

        tmp_file = self.tmp_dir / f"stage_{os.getpid()}_{sha256[:16]}.tmp"
        try:
            with open(tmp_file, "wb") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_file, dest_path)
        finally:
            if tmp_file.exists():
                tmp_file.unlink(missing_ok=True)

        rel_posix = dest_path.relative_to(self.root_dir).as_posix()
        return StoredFileInfo(
            relative_path=rel_posix,
            sha256=sha256,
            size_bytes=size,
            mime=detected_mime,
        )

    def cleanup_orphan_temps(self, active_job_ids: set[str] | None = None) -> int:
        """Removes stale staging files and non-active job temp folders on startup."""
        active = active_job_ids or set()
        removed = 0
        if not self.tmp_dir.exists():
            return 0
        for child in self.tmp_dir.iterdir():
            if child.is_dir() and child.name in active:
                continue
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
                removed += 1
            else:
                child.unlink(missing_ok=True)
                removed += 1
        return removed

    def check_health(self) -> bool:
        return self.root_dir.exists() and os.access(self.root_dir, os.W_OK)
