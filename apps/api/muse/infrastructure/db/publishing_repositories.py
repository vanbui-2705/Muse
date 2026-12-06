from __future__ import annotations

import sqlite3
from typing import Any

from muse.domains.common import ConflictDomainError, NotFoundError, new_id, utc_now_iso, utc_plus_seconds_iso
from muse.domains.publishing import BLOCKING_PUBLISH_STATUSES, PrivacyStatus
from muse.infrastructure.db.repositories import AuditRepository
from muse.infrastructure.db.sqlite_conn import SqliteDatabase
from muse.logging_utils import GLOBAL_REDACTOR


class PublishingRepository:
    """Persistence owner for oauth_states, channel connection status, and publish_attempts."""

    def __init__(self, db: SqliteDatabase, audit: AuditRepository) -> None:
        self.db = db
        self.audit = audit

    def create_oauth_state(self, *, channel_id: str, state: str, code_verifier: str, ttl_seconds: int = 600) -> None:
        now = utc_now_iso()
        exp = utc_plus_seconds_iso(ttl_seconds)
        with self.db.write_tx() as conn:
            conn.execute("DELETE FROM oauth_states WHERE expires_at < ?", (now,))
            conn.execute(
                """
                INSERT INTO oauth_states (state, channel_id, code_verifier, expires_at, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (state, channel_id, code_verifier, exp, now),
            )

    def consume_oauth_state(self, state: str) -> dict[str, str]:
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            row = conn.execute("SELECT * FROM oauth_states WHERE state = ?", (state,)).fetchone()
            if not row:
                raise ConflictDomainError("invalid_oauth_state", "OAuth CSRF state not found or already used.")
            conn.execute("DELETE FROM oauth_states WHERE state = ?", (state,))
            if row["expires_at"] < now:
                raise ConflictDomainError("expired_oauth_state", "OAuth state has expired.")
            return {"channel_id": row["channel_id"], "code_verifier": row["code_verifier"]}

    def mark_channel_connected(
        self,
        *,
        channel_id: str,
        external_channel_id: str,
        actor_id: str,
        correlation_id: str,
    ) -> None:
        with self.db.write_tx() as conn:
            row = conn.execute("SELECT external_channel_id FROM channels WHERE id = ?", (channel_id,)).fetchone()
            if not row:
                raise NotFoundError("channel_not_found", f"Channel '{channel_id}' not found.")
            locked_ext = row["external_channel_id"]
            if locked_ext and locked_ext != external_channel_id:
                raise ConflictDomainError(
                    "channel_mismatch",
                    f"OAuth account channel '{external_channel_id}' does not match locked channel '{locked_ext}'.",
                )
            conn.execute(
                """
                UPDATE channels
                SET external_channel_id = ?, status = 'connected'
                WHERE id = ?
                """,
                (external_channel_id, channel_id),
            )
            self.audit.append_in_tx(
                conn,
                entity_type="channel",
                entity_id=channel_id,
                action="youtube_oauth_connected",
                actor_id=actor_id,
                correlation_id=correlation_id,
                details={"external_channel_id": external_channel_id},
            )

    def reserve_publish_attempt(
        self,
        *,
        project_id: str,
        approval_id: str,
        operation_key: str,
        privacy_status: PrivacyStatus,
        publish_at: str | None = None,
        actor_id: str,
        correlation_id: str,
    ) -> tuple[dict[str, Any], bool]:
        """Atomically returns existing attempt for same operation_key, or blocks if another active attempt exists."""
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            existing_op = conn.execute(
                "SELECT * FROM publish_attempts WHERE operation_key = ?",
                (operation_key,),
            ).fetchone()
            if existing_op:
                return self._public_attempt_dict(existing_op), False

            blocking = conn.execute(
                """
                SELECT status FROM publish_attempts
                WHERE project_id = ? AND status IN ('pending', 'uploading', 'unknown', 'published')
                LIMIT 1
                """,
                (project_id,),
            ).fetchone()
            if blocking:
                st = blocking["status"]
                code = (
                    "already_published"
                    if st == "published"
                    else ("publish_unknown_requires_reconcile" if st == "unknown" else "publish_in_progress")
                )
                raise ConflictDomainError(code, f"Cannot create new publish attempt while existing attempt is '{st}'.")

            att_id = new_id("pub")
            conn.execute(
                """
                INSERT INTO publish_attempts
                    (id, project_id, approval_id, operation_key, privacy_status, publish_at, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, 'pending', ?, ?)
                """,
                (att_id, project_id, approval_id, operation_key, privacy_status, publish_at, now, now),
            )
            conn.execute(
                "UPDATE video_projects SET status = 'publishing', updated_at = ? WHERE id = ?",
                (now, project_id),
            )
            self.audit.append_in_tx(
                conn,
                entity_type="publish_attempt",
                entity_id=att_id,
                action="publish_attempt_reserved",
                actor_id=actor_id,
                correlation_id=correlation_id,
                details={
                    "project_id": project_id,
                    "approval_id": approval_id,
                    "privacy_status": privacy_status,
                    "publish_at": publish_at,
                },
            )
            created = conn.execute("SELECT * FROM publish_attempts WHERE id = ?", (att_id,)).fetchone()
            return self._public_attempt_dict(created), True

    def get_attempt_internal(self, attempt_id: str) -> dict[str, Any]:
        """Returns internal record including session_ref (for worker execution ONLY — never return directly from API)."""
        with self.db.read_conn() as conn:
            row = conn.execute("SELECT * FROM publish_attempts WHERE id = ?", (attempt_id,)).fetchone()
            if not row:
                raise NotFoundError("publish_attempt_not_found", f"Publish attempt '{attempt_id}' not found.")
            return dict(row)

    def get_attempt_public(self, attempt_id: str) -> dict[str, Any]:
        with self.db.read_conn() as conn:
            row = conn.execute("SELECT * FROM publish_attempts WHERE id = ?", (attempt_id,)).fetchone()
            if not row:
                raise NotFoundError("publish_attempt_not_found", f"Publish attempt '{attempt_id}' not found.")
            return self._public_attempt_dict(row)

    def list_project_attempts_public(self, project_id: str) -> list[dict[str, Any]]:
        with self.db.read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM publish_attempts WHERE project_id = ? ORDER BY created_at DESC",
                (project_id,),
            ).fetchall()
            return [self._public_attempt_dict(r) for r in rows]

    def mark_uploading_session(self, *, attempt_id: str, session_ref: str) -> None:
        GLOBAL_REDACTOR.register(session_ref)
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            conn.execute(
                """
                UPDATE publish_attempts
                SET status = 'uploading', session_ref = ?, updated_at = ?
                WHERE id = ?
                """,
                (session_ref, now, attempt_id),
            )

    def mark_published(
        self,
        *,
        attempt_id: str,
        external_id: str,
        actor_id: str = "worker",
        correlation_id: str = "system",
    ) -> dict[str, Any]:
        now = utc_now_iso()
        remote_url = f"https://www.youtube.com/shorts/{external_id}"
        with self.db.write_tx() as conn:
            row = conn.execute("SELECT project_id FROM publish_attempts WHERE id = ?", (attempt_id,)).fetchone()
            if not row:
                raise NotFoundError("publish_attempt_not_found", f"Publish attempt '{attempt_id}' not found.")
            conn.execute(
                """
                UPDATE publish_attempts
                SET status = 'published',
                    external_id = ?,
                    remote_url = ?,
                    error_code = NULL,
                    error_message = NULL,
                    updated_at = ?
                WHERE id = ?
                """,
                (external_id, remote_url, now, attempt_id),
            )
            conn.execute(
                "UPDATE video_projects SET status = 'published', updated_at = ? WHERE id = ?",
                (now, row["project_id"]),
            )
            self.audit.append_in_tx(
                conn,
                entity_type="publish_attempt",
                entity_id=attempt_id,
                action="publish_confirmed",
                actor_id=actor_id,
                correlation_id=correlation_id,
                details={"project_id": row["project_id"], "external_id": external_id, "remote_url": remote_url},
            )
            updated = conn.execute("SELECT * FROM publish_attempts WHERE id = ?", (attempt_id,)).fetchone()
            return self._public_attempt_dict(updated)

    def mark_unknown(self, *, attempt_id: str, error_code: str, error_message: str) -> dict[str, Any]:
        now = utc_now_iso()
        safe_msg = GLOBAL_REDACTOR.scrub_text(error_message)[:400]
        with self.db.write_tx() as conn:
            row = conn.execute("SELECT project_id FROM publish_attempts WHERE id = ?", (attempt_id,)).fetchone()
            if not row:
                raise NotFoundError("publish_attempt_not_found", f"Publish attempt '{attempt_id}' not found.")
            conn.execute(
                """
                UPDATE publish_attempts
                SET status = 'unknown', error_code = ?, error_message = ?, updated_at = ?
                WHERE id = ?
                """,
                (error_code, safe_msg, now, attempt_id),
            )
            conn.execute(
                "UPDATE video_projects SET status = 'publish_unknown', updated_at = ? WHERE id = ?",
                (now, row["project_id"]),
            )
            updated = conn.execute("SELECT * FROM publish_attempts WHERE id = ?", (attempt_id,)).fetchone()
            return self._public_attempt_dict(updated)

    def mark_failed_before_upload(
        self,
        *,
        attempt_id: str,
        error_code: str,
        error_message: str,
        actor_id: str = "worker",
        correlation_id: str = "system",
    ) -> dict[str, Any]:
        now = utc_now_iso()
        safe_msg = GLOBAL_REDACTOR.scrub_text(error_message)[:400]
        with self.db.write_tx() as conn:
            row = conn.execute("SELECT project_id FROM publish_attempts WHERE id = ?", (attempt_id,)).fetchone()
            if not row:
                raise NotFoundError("publish_attempt_not_found", f"Publish attempt '{attempt_id}' not found.")
            conn.execute(
                """
                UPDATE publish_attempts
                SET status = 'failed', error_code = ?, error_message = ?, updated_at = ?
                WHERE id = ?
                """,
                (error_code, safe_msg, now, attempt_id),
            )
            # Revert project status back to 'approved' if final approval is still valid so operator can fix auth/quota
            conn.execute(
                "UPDATE video_projects SET status = 'approved', updated_at = ? WHERE id = ? AND status IN ('publishing', 'publish_unknown')",
                (now, row["project_id"]),
            )
            self.audit.append_in_tx(
                conn,
                entity_type="publish_attempt",
                entity_id=attempt_id,
                action="publish_failed_or_cleared",
                actor_id=actor_id,
                correlation_id=correlation_id,
                details={"project_id": row["project_id"], "error_code": error_code},
            )
            updated = conn.execute("SELECT * FROM publish_attempts WHERE id = ?", (attempt_id,)).fetchone()
            return self._public_attempt_dict(updated)

    @staticmethod
    def _public_attempt_dict(row: sqlite3.Row) -> dict[str, Any]:
        # Strictly strip session_ref so upload tokens never reach browser responses! (AC-S4-03)
        keys = row.keys()
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "approval_id": row["approval_id"],
            "operation_key": row["operation_key"],
            "privacy_status": row["privacy_status"],
            "publish_at": row["publish_at"] if "publish_at" in keys else None,
            "status": row["status"],
            "reconciliation_required": row["status"] == "unknown",
            "has_resumable_session": bool(row["session_ref"]),
            "external_id": row["external_id"],
            "remote_url": row["remote_url"],
            "error_code": row["error_code"],
            "error_message": row["error_message"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
