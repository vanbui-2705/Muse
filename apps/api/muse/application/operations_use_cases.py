from __future__ import annotations

import hashlib
import json
import re
import shutil
import sqlite3
from pathlib import Path
from typing import Any

from muse.domains.common import ConflictDomainError, NotFoundError, ValidationDomainError, new_id, utc_now_iso
from muse.infrastructure.db.publishing_repositories import PublishingRepository
from muse.infrastructure.db.repositories import AuditRepository, JobQueueRepository
from muse.infrastructure.db.sqlite_conn import SqliteDatabase
from muse.infrastructure.storage.managed_fs import ManagedFileStore
from muse.logging_utils import GLOBAL_REDACTOR

_BACKUP_ID_RE = re.compile(r"^bkp_[a-zA-Z0-9_]{4,64}$")


class OperationsUseCases:
    """Implements SPEC_06 (OP-01): Extended Health, Job History & Safe Retry, Usage Ledger, Audit Log, Online Backup/Verify & Lease-Safe GC."""

    def __init__(
        self,
        *,
        db: SqliteDatabase,
        file_store: ManagedFileStore,
        queue_repo: JobQueueRepository,
        audit_repo: AuditRepository,
        publishing_repo: PublishingRepository,
    ) -> None:
        self.db = db
        self.file_store = file_store
        self.queue_repo = queue_repo
        self.audit_repo = audit_repo
        self.publishing_repo = publishing_repo
        self.backups_dir = self.file_store.root_dir / "backups"
        self.backups_dir.mkdir(parents=True, exist_ok=True)

    def get_storage_telemetry(self) -> dict[str, int]:
        usage = shutil.disk_usage(self.file_store.root_dir)
        used = 0
        for sub in (self.file_store.assets_dir, self.file_store.renders_dir):
            if sub.exists():
                for f in sub.rglob("*"):
                    if f.is_file():
                        used += f.stat().st_size
        return {"disk_free_bytes": int(usage.free), "storage_used_bytes": used}

    def list_all_jobs(self, *, status: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 200))
        with self.db.read_conn() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM jobs WHERE status = ? ORDER BY created_at DESC LIMIT ?",
                    (status, safe_limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM jobs ORDER BY created_at DESC LIMIT ?",
                    (safe_limit,),
                ).fetchall()
            return [self.queue_repo._row_to_job(conn, r) for r in rows]

    def retry_job(self, *, job_id: str, actor_id: str, correlation_id: str) -> dict[str, Any]:
        """Re-queues a terminal failed/cancelled job safely while blocking blind retry of unknown YouTube uploads (AC-S6-02)."""
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if not row:
                raise NotFoundError("job_not_found", f"Job '{job_id}' not found.")
            if row["status"] not in ("failed", "cancelled"):
                raise ConflictDomainError(
                    "job_not_retryable_state",
                    f"Only failed or cancelled jobs can be manually retried (current: {row['status']}).",
                )

            payload = json.loads(row["payload_json"])
            if row["kind"] == "youtube_publish" and payload.get("attempt_id"):
                att_row = conn.execute(
                    "SELECT status FROM publish_attempts WHERE id = ?",
                    (payload["attempt_id"],),
                ).fetchone()
                if att_row and att_row["status"] in ("unknown", "published", "uploading"):
                    raise ConflictDomainError(
                        "publish_unknown_requires_reconcile",
                        f"Cannot retry YouTube publish job while attempt is '{att_row['status']}'; run reconcile instead.",
                    )

            new_max = max(int(row["max_attempts"]), int(row["attempt"]) + 1)
            conn.execute(
                """
                UPDATE jobs
                SET status = 'queued',
                    max_attempts = ?,
                    available_at = ?,
                    lease_owner = NULL,
                    lease_until = NULL,
                    last_error_code = NULL,
                    last_error_message = NULL,
                    updated_at = ?
                WHERE id = ?
                """,
                (new_max, now, now, job_id),
            )
            conn.execute(
                "UPDATE workflow_steps SET status = 'queued', updated_at = ? WHERE id = ?",
                (now, row["step_id"]),
            )
            conn.execute(
                "UPDATE workflow_runs SET status = 'running', updated_at = ? WHERE id = ?",
                (now, row["run_id"]),
            )
            self.audit_repo.append_in_tx(
                conn,
                entity_type="job",
                entity_id=job_id,
                action="job_manual_retry",
                actor_id=actor_id,
                correlation_id=correlation_id,
                details={"kind": row["kind"], "new_max_attempts": new_max},
            )
        return self.queue_repo.get_job(job_id)

    def get_usage_ledger(self, *, limit: int = 50) -> dict[str, Any]:
        with self.db.read_conn() as conn:
            totals = conn.execute(
                """
                SELECT
                    COALESCE(SUM(CASE WHEN cost_kind = 'estimated' THEN cost_minor ELSE 0 END), 0) AS est_minor,
                    COALESCE(SUM(CASE WHEN cost_kind = 'billed' THEN cost_minor ELSE 0 END), 0) AS billed_minor
                FROM provider_usage
                """
            ).fetchone()

            by_prov_rows = conn.execute(
                """
                SELECT provider, model, unit, COUNT(*) AS calls_count, COALESCE(SUM(cost_minor), 0) AS total_minor
                FROM provider_usage
                GROUP BY provider, model, unit
                ORDER BY total_minor DESC
                """
            ).fetchall()

            by_proj_rows = conn.execute(
                """
                SELECT r.project_id, COALESCE(SUM(u.cost_minor), 0) AS total_minor, COUNT(*) AS calls_count
                FROM provider_usage u
                JOIN jobs j ON j.id = u.job_id
                JOIN workflow_runs r ON r.id = j.run_id
                WHERE r.project_id IS NOT NULL
                GROUP BY r.project_id
                ORDER BY total_minor DESC
                """
            ).fetchall()

            recent_rows = conn.execute(
                "SELECT * FROM provider_usage ORDER BY observed_at DESC LIMIT ?",
                (max(1, min(limit, 200)),),
            ).fetchall()

        return {
            "total_estimated_minor": int(totals["est_minor"]) if totals else 0,
            "total_billed_minor": int(totals["billed_minor"]) if totals else 0,
            "by_provider": [dict(r) for r in by_prov_rows],
            "by_project": [dict(r) for r in by_proj_rows],
            "recent_calls": [dict(r) for r in recent_rows],
        }

    def list_audit_events(self, *, limit: int = 100) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 300))
        with self.db.read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM audit_events ORDER BY occurred_at DESC LIMIT ?",
                (safe_limit,),
            ).fetchall()
            events: list[dict[str, Any]] = []
            for r in rows:
                scrubbed_details = GLOBAL_REDACTOR.scrub_text(r["details_json"] or "{}")
                try:
                    details = json.loads(scrubbed_details)
                except ValueError:
                    details = {}
                events.append(
                    {
                        "id": r["id"],
                        "entity_type": r["entity_type"],
                        "entity_id": r["entity_id"],
                        "action": r["action"],
                        "actor_id": r["actor_id"],
                        "correlation_id": r["correlation_id"],
                        "details": details,
                        "created_at": r["occurred_at"],
                    }
                )
            return events

    def create_backup(
        self,
        *,
        label: str = "",
        actor_id: str = "local_operator",
        correlation_id: str = "system",
    ) -> dict[str, Any]:
        """Creates a consistent SQLite Online Backup + media checksum snapshot (ADR-08 / AC-S6-01)."""
        backup_id = new_id("bkp")
        now = utc_now_iso()
        target_dir = self.backups_dir / backup_id
        files_dir = target_dir / "files"
        files_dir.mkdir(parents=True, exist_ok=True)

        db_target = target_dir / "muse.sqlite3"
        self.db.backup_to(db_target)
        db_bytes = db_target.read_bytes()
        db_sha = hashlib.sha256(db_bytes).hexdigest()

        with self.db.read_conn() as conn:
            asset_rows = conn.execute("SELECT id, relative_path, sha256, size_bytes FROM media_assets").fetchall()

        copied_files: list[dict[str, Any]] = []
        for r in asset_rows:
            rel = str(r["relative_path"])
            src_path = self.file_store.resolve_safe_relative(rel)
            if src_path.exists():
                dst_path = files_dir / rel
                dst_path.parent.mkdir(parents=True, exist_ok=True)
                data = src_path.read_bytes()
                dst_path.write_bytes(data)
                copied_files.append(
                    {
                        "asset_id": r["id"],
                        "relative_path": rel,
                        "sha256": hashlib.sha256(data).hexdigest(),
                        "size_bytes": len(data),
                    }
                )

        manifest_payload = {
            "backup_id": backup_id,
            "label": label.strip()[:120],
            "created_at": now,
            "db_bytes": len(db_bytes),
            "db_sha256": db_sha,
            "media_files_count": len(copied_files),
            "files": copied_files,
        }
        manifest_bytes = json.dumps(manifest_payload, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")
        manifest_sha = hashlib.sha256(manifest_bytes).hexdigest()
        (target_dir / "manifest_checksums.json").write_bytes(manifest_bytes)

        with self.db.write_tx() as conn:
            self.audit_repo.append_in_tx(
                conn,
                entity_type="backup",
                entity_id=backup_id,
                action="workspace_backup_created",
                actor_id=actor_id,
                correlation_id=correlation_id,
                details={"media_files_count": len(copied_files), "manifest_sha256": manifest_sha},
            )

        return {
            "backup_id": backup_id,
            "label": manifest_payload["label"],
            "created_at": now,
            "db_bytes": len(db_bytes),
            "media_files_count": len(copied_files),
            "manifest_sha256": manifest_sha,
        }

    def list_backups(self) -> list[dict[str, Any]]:
        if not self.backups_dir.exists():
            return []
        items: list[dict[str, Any]] = []
        for child in sorted(self.backups_dir.iterdir(), reverse=True):
            mf_file = child / "manifest_checksums.json"
            if child.is_dir() and mf_file.exists():
                raw = mf_file.read_bytes()
                parsed = json.loads(raw.decode("utf-8"))
                items.append(
                    {
                        "backup_id": parsed["backup_id"],
                        "label": parsed.get("label") or "",
                        "created_at": parsed["created_at"],
                        "db_bytes": parsed["db_bytes"],
                        "media_files_count": parsed["media_files_count"],
                        "manifest_sha256": hashlib.sha256(raw).hexdigest(),
                    }
                )
        return items

    def verify_backup(self, *, backup_id: str) -> dict[str, Any]:
        if not _BACKUP_ID_RE.match(backup_id):
            raise ValidationDomainError("invalid_backup_id", "Invalid backup_id format.")
        target_dir = (self.backups_dir / backup_id).resolve()
        try:
            target_dir.relative_to(self.backups_dir.resolve())
        except ValueError as exc:
            raise ValidationDomainError("path_escape", "Backup path escapes backups root.") from exc

        mf_path = target_dir / "manifest_checksums.json"
        db_path = target_dir / "muse.sqlite3"
        if not mf_path.exists() or not db_path.exists():
            raise NotFoundError("backup_not_found", f"Backup '{backup_id}' not found.")

        manifest = json.loads(mf_path.read_text(encoding="utf-8"))
        mismatches: list[str] = []

        actual_db_sha = hashlib.sha256(db_path.read_bytes()).hexdigest()
        if actual_db_sha != manifest["db_sha256"]:
            mismatches.append("muse.sqlite3:db_sha256_mismatch")

        sqlite_ok = False
        restored_counts: dict[str, int] = {}
        conn = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
        try:
            chk = conn.execute("PRAGMA integrity_check;").fetchone()
            sqlite_ok = bool(chk and chk[0] == "ok")
            if not sqlite_ok:
                mismatches.append("muse.sqlite3:integrity_check_failed")
            for tbl in ("channels", "video_projects", "approvals"):
                restored_counts[tbl] = int(conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
        finally:
            conn.close()

        verified_files = 0
        for f_entry in manifest.get("files") or []:
            rel = str(f_entry["relative_path"])
            fpath = target_dir / "files" / rel
            if not fpath.exists():
                mismatches.append(f"{rel}:missing")
                continue
            digest = hashlib.sha256(fpath.read_bytes()).hexdigest()
            if digest != f_entry["sha256"]:
                mismatches.append(f"{rel}:sha256_mismatch")
            else:
                verified_files += 1

        return {
            "backup_id": backup_id,
            "verified": sqlite_ok and len(mismatches) == 0,
            "sqlite_integrity_ok": sqlite_ok,
            "restored_table_counts": restored_counts,
            "verified_files_count": verified_files,
            "mismatches": mismatches,
        }

    def run_lease_safe_gc(self) -> dict[str, Any]:
        """Cleans orphan temporary files while strictly preserving directories of actively leased jobs (AC-S6-02)."""
        with self.db.read_conn() as conn:
            leased_rows = conn.execute("SELECT id FROM jobs WHERE status = 'leased'").fetchall()
            active_leased_ids = {str(r["id"]) for r in leased_rows}

        removed_temps = self.file_store.cleanup_orphan_temps(active_job_ids=active_leased_ids)
        return {
            "removed_temp_items": removed_temps,
            "active_leased_jobs_count": len(active_leased_ids),
            "protected_job_ids": sorted(active_leased_ids),
        }
