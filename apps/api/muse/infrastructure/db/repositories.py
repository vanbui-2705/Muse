from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timedelta, timezone
from typing import Any

from muse.domains.common import ConflictDomainError, NotFoundError, new_id, utc_now, utc_now_iso
from muse.domains.workflow import BudgetPolicy
from muse.infrastructure.db.sqlite_conn import SqliteDatabase
from muse.logging_utils import GLOBAL_REDACTOR


class AuditRepository:
    def __init__(self, db: SqliteDatabase) -> None:
        self.db = db

    def append_in_tx(
        self,
        conn: sqlite3.Connection,
        *,
        entity_type: str,
        entity_id: str,
        action: str,
        actor_id: str,
        correlation_id: str,
        details: dict[str, Any],
    ) -> str:
        event_id = new_id("aud")
        safe_details = GLOBAL_REDACTOR.scrub_obj(details)
        conn.execute(
            """
            INSERT INTO audit_events (id, entity_type, entity_id, action, actor_id, correlation_id, occurred_at, details_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                event_id,
                entity_type,
                entity_id,
                action,
                actor_id,
                correlation_id,
                utc_now_iso(),
                json.dumps(safe_details, ensure_ascii=False),
            ),
        )
        return event_id

    def append(
        self,
        *,
        entity_type: str,
        entity_id: str,
        action: str,
        actor_id: str,
        correlation_id: str,
        details: dict[str, Any],
    ) -> str:
        with self.db.write_tx() as conn:
            return self.append_in_tx(
                conn,
                entity_type=entity_type,
                entity_id=entity_id,
                action=action,
                actor_id=actor_id,
                correlation_id=correlation_id,
                details=details,
            )


class SettingsRepository:
    def __init__(self, db: SqliteDatabase, audit: AuditRepository) -> None:
        self.db = db
        self.audit = audit

    def get_setting(self, key: str) -> tuple[dict[str, Any] | None, int]:
        with self.db.read_conn() as conn:
            row = conn.execute("SELECT value_json, version FROM settings WHERE key = ?", (key,)).fetchone()
            if not row:
                return None, 0
            return json.loads(row["value_json"]), int(row["version"])

    def upsert_setting(
        self,
        *,
        key: str,
        value: dict[str, Any],
        expected_version: int | None,
        actor_id: str,
        correlation_id: str,
        audit_action: str | None = None,
    ) -> int:
        safe_val = GLOBAL_REDACTOR.scrub_obj(value)
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            row = conn.execute("SELECT version FROM settings WHERE key = ?", (key,)).fetchone()
            current_version = int(row["version"]) if row else 0
            if expected_version is not None and expected_version != current_version:
                raise ConflictDomainError(
                    "revision_conflict",
                    f"Setting '{key}' version mismatch: expected {expected_version}, actual {current_version}.",
                )
            new_version = current_version + 1
            if current_version == 0:
                conn.execute(
                    "INSERT INTO settings (key, value_json, version, updated_at) VALUES (?, ?, ?, ?)",
                    (key, json.dumps(safe_val, ensure_ascii=False), new_version, now),
                )
            else:
                conn.execute(
                    "UPDATE settings SET value_json = ?, version = ?, updated_at = ? WHERE key = ?",
                    (json.dumps(safe_val, ensure_ascii=False), new_version, now, key),
                )
            if audit_action:
                self.audit.append_in_tx(
                    conn,
                    entity_type="settings",
                    entity_id=key,
                    action=audit_action,
                    actor_id=actor_id,
                    correlation_id=correlation_id,
                    details={"version": new_version, "value": safe_val},
                )
            return new_version

    def get_budget_policy(self) -> tuple[BudgetPolicy, int]:
        raw, version = self.get_setting("budgets")
        if not raw:
            return BudgetPolicy(), 0
        return (
            BudgetPolicy(
                per_project_minor=int(raw.get("per_project_minor", 500)),
                per_run_minor=int(raw.get("per_run_minor", 150)),
                currency=str(raw.get("currency", "USD")),
            ),
            version,
        )


class ChannelsRepository:
    def __init__(self, db: SqliteDatabase, audit: AuditRepository) -> None:
        self.db = db
        self.audit = audit

    def create_channel(
        self,
        *,
        name: str,
        platform: str,
        external_channel_id: str | None,
        profile: dict[str, Any],
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        ch_id = new_id("ch")
        pv_id = new_id("cpv")
        now = utc_now_iso()
        profile_str = json.dumps(profile, ensure_ascii=False)
        try:
            with self.db.write_tx() as conn:
                conn.execute(
                    """
                    INSERT INTO channels (id, platform, external_channel_id, name, status, profile_json, created_at)
                    VALUES (?, ?, ?, ?, 'local', ?, ?)
                    """,
                    (ch_id, platform, external_channel_id or None, name.strip(), profile_str, now),
                )
                conn.execute(
                    """
                    INSERT INTO channel_profile_versions (id, channel_id, version, profile_json, created_at)
                    VALUES (?, ?, 1, ?, ?)
                    """,
                    (pv_id, ch_id, profile_str, now),
                )
                self.audit.append_in_tx(
                    conn,
                    entity_type="channel",
                    entity_id=ch_id,
                    action="channel_created",
                    actor_id=actor_id,
                    correlation_id=correlation_id,
                    details={"name": name.strip(), "platform": platform},
                )
        except sqlite3.IntegrityError as exc:
            raise ConflictDomainError("duplicate_channel", "A channel with that platform and external_channel_id already exists.") from exc

        return self.get_channel(ch_id)

    def list_channels(self) -> list[dict[str, Any]]:
        with self.db.read_conn() as conn:
            rows = conn.execute("SELECT * FROM channels ORDER BY created_at DESC").fetchall()
            return [self._hydrate_channel(conn, r) for r in rows]

    def get_channel(self, channel_id: str) -> dict[str, Any]:
        with self.db.read_conn() as conn:
            row = conn.execute("SELECT * FROM channels WHERE id = ?", (channel_id,)).fetchone()
            if not row:
                raise NotFoundError("channel_not_found", f"Channel '{channel_id}' not found.")
            return self._hydrate_channel(conn, row)

    def _hydrate_channel(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        ch_id = row["id"]
        ex_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM channel_examples WHERE channel_id = ?", (ch_id,)
        ).fetchone()["cnt"]
        latest_approved = conn.execute(
            """
            SELECT id, version, status, approved_at
            FROM channel_skill_versions
            WHERE channel_id = ? AND status = 'approved'
            ORDER BY version DESC LIMIT 1
            """,
            (ch_id,),
        ).fetchone()
        latest_any = conn.execute(
            """
            SELECT id, version, status, updated_at
            FROM channel_skill_versions
            WHERE channel_id = ?
            ORDER BY version DESC LIMIT 1
            """,
            (ch_id,),
        ).fetchone()
        return {
            "id": ch_id,
            "name": row["name"],
            "platform": row["platform"],
            "external_channel_id": row["external_channel_id"],
            "status": row["status"],
            "profile": json.loads(row["profile_json"]),
            "examples_count": int(ex_count),
            "latest_approved_skill": dict(latest_approved) if latest_approved else None,
            "latest_skill": dict(latest_any) if latest_any else None,
            "created_at": row["created_at"],
        }

    def add_example(
        self,
        *,
        channel_id: str,
        source_type: str,
        source_ref: str,
        observed_at: str,
        rights_basis: str,
        metadata: dict[str, Any],
        asset_id: str | None = None,
    ) -> dict[str, Any]:
        self.get_channel(channel_id)
        ex_id = new_id("ex")
        now = utc_now_iso()
        try:
            with self.db.write_tx() as conn:
                conn.execute(
                    """
                    INSERT INTO channel_examples
                        (id, channel_id, source_type, source_ref, observed_at, rights_basis, metadata_json, asset_id, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        ex_id,
                        channel_id,
                        source_type,
                        source_ref.strip(),
                        observed_at,
                        rights_basis,
                        json.dumps(metadata, ensure_ascii=False),
                        asset_id,
                        now,
                    ),
                )
        except sqlite3.IntegrityError as exc:
            raise ConflictDomainError(
                "duplicate_example",
                f"Example '{source_ref}' ({source_type}) already exists for this channel.",
            ) from exc

        return {
            "id": ex_id,
            "channel_id": channel_id,
            "source_type": source_type,
            "source_ref": source_ref.strip(),
            "observed_at": observed_at,
            "rights_basis": rights_basis,
            "metadata": metadata,
            "asset_id": asset_id,
            "created_at": now,
        }

    def list_examples(self, channel_id: str) -> list[dict[str, Any]]:
        self.get_channel(channel_id)
        with self.db.read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM channel_examples WHERE channel_id = ? ORDER BY created_at ASC",
                (channel_id,),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "channel_id": r["channel_id"],
                    "source_type": r["source_type"],
                    "source_ref": r["source_ref"],
                    "observed_at": r["observed_at"],
                    "rights_basis": r["rights_basis"],
                    "metadata": json.loads(r["metadata_json"]),
                    "asset_id": r["asset_id"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def save_observations(
        self,
        *,
        channel_id: str,
        run_id: str,
        observed_items: list[dict[str, Any]],
        inferred_items: list[dict[str, Any]],
    ) -> list[str]:
        now = utc_now_iso()
        inserted_ids: list[str] = []
        with self.db.write_tx() as conn:
            # Clear prior incomplete attempt observations for the exact same run_id if retried
            conn.execute("DELETE FROM channel_observations WHERE run_id = ?", (run_id,))
            for item in observed_items:
                obs_id = new_id("obs")
                primary_ex = item["supporting_example_ids"][0]
                conn.execute(
                    """
                    INSERT INTO channel_observations
                        (id, channel_id, run_id, example_id, field, value_json, kind, confidence, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, 'observed', 'high', ?)
                    """,
                    (obs_id, channel_id, run_id, primary_ex, item["field"], json.dumps(item, ensure_ascii=False), now),
                )
                inserted_ids.append(obs_id)

            for hyp in inferred_items:
                obs_id = new_id("obs")
                primary_ex = hyp["supporting_example_ids"][0]
                conn.execute(
                    """
                    INSERT INTO channel_observations
                        (id, channel_id, run_id, example_id, field, value_json, kind, confidence, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, 'inferred', ?, ?)
                    """,
                    (
                        obs_id,
                        channel_id,
                        run_id,
                        primary_ex,
                        hyp["field"],
                        json.dumps(hyp, ensure_ascii=False),
                        hyp["confidence"],
                        now,
                    ),
                )
                inserted_ids.append(obs_id)
        return inserted_ids

    def list_observations(self, channel_id: str, run_id: str | None = None) -> list[dict[str, Any]]:
        self.get_channel(channel_id)
        with self.db.read_conn() as conn:
            if run_id:
                rows = conn.execute(
                    "SELECT * FROM channel_observations WHERE channel_id = ? AND run_id = ? ORDER BY created_at ASC",
                    (channel_id, run_id),
                ).fetchall()
            else:
                latest_run = conn.execute(
                    """
                    SELECT run_id FROM channel_observations
                    WHERE channel_id = ? AND run_id IS NOT NULL
                    ORDER BY created_at DESC LIMIT 1
                    """,
                    (channel_id,),
                ).fetchone()
                if not latest_run:
                    return []
                rows = conn.execute(
                    "SELECT * FROM channel_observations WHERE channel_id = ? AND run_id = ? ORDER BY created_at ASC",
                    (channel_id, latest_run["run_id"]),
                ).fetchall()
            return [
                {
                    "id": r["id"],
                    "channel_id": r["channel_id"],
                    "run_id": r["run_id"],
                    "example_id": r["example_id"],
                    "field": r["field"],
                    "value": json.loads(r["value_json"]),
                    "kind": r["kind"],
                    "confidence": r["confidence"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def create_skill_draft(
        self,
        *,
        channel_id: str,
        rules: dict[str, Any],
        evidence: dict[str, Any],
        workflow_meta: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        self.get_channel(channel_id)
        sk_id = new_id("skv")
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            max_row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS max_v FROM channel_skill_versions WHERE channel_id = ?",
                (channel_id,),
            ).fetchone()
            next_v = int(max_row["max_v"]) + 1
            conn.execute(
                """
                INSERT INTO channel_skill_versions
                    (id, channel_id, version, status, rules_json, evidence_json, workflow_meta_json, created_at, updated_at)
                VALUES (?, ?, ?, 'draft', ?, ?, ?, ?, ?)
                """,
                (
                    sk_id,
                    channel_id,
                    next_v,
                    json.dumps(rules, ensure_ascii=False),
                    json.dumps(evidence, ensure_ascii=False),
                    json.dumps(workflow_meta or {}, ensure_ascii=False),
                    now,
                    now,
                ),
            )
        return self.get_skill_version(sk_id)

    def get_skill_version(self, skill_version_id: str) -> dict[str, Any]:
        with self.db.read_conn() as conn:
            row = conn.execute(
                "SELECT * FROM channel_skill_versions WHERE id = ?", (skill_version_id,)
            ).fetchone()
            if not row:
                raise NotFoundError("skill_version_not_found", f"Skill version '{skill_version_id}' not found.")
            return self._row_to_skill(row)

    def list_skill_versions(self, channel_id: str) -> list[dict[str, Any]]:
        self.get_channel(channel_id)
        with self.db.read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM channel_skill_versions WHERE channel_id = ? ORDER BY version DESC",
                (channel_id,),
            ).fetchall()
            return [self._row_to_skill(r) for r in rows]

    def update_skill_draft(
        self,
        *,
        skill_version_id: str,
        rules: dict[str, Any],
        evidence: dict[str, Any],
        expected_etag: str | None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            row = conn.execute(
                "SELECT * FROM channel_skill_versions WHERE id = ?", (skill_version_id,)
            ).fetchone()
            if not row:
                raise NotFoundError("skill_version_not_found", f"Skill version '{skill_version_id}' not found.")
            if row["status"] != "draft":
                raise ConflictDomainError(
                    "immutable_skill_version",
                    f"Skill version v{row['version']} has status='{row['status']}' and is immutable.",
                )
            current_etag = self._compute_skill_etag(row)
            if expected_etag and expected_etag != current_etag:
                raise ConflictDomainError(
                    "revision_conflict",
                    f"Skill version ETag mismatch: expected {expected_etag}, current {current_etag}.",
                )
            conn.execute(
                """
                UPDATE channel_skill_versions
                SET rules_json = ?, evidence_json = ?, updated_at = ?
                WHERE id = ? AND status = 'draft'
                """,
                (json.dumps(rules, ensure_ascii=False), json.dumps(evidence, ensure_ascii=False), now, skill_version_id),
            )
        return self.get_skill_version(skill_version_id)

    def approve_skill_version(
        self,
        *,
        skill_version_id: str,
        expected_version: int,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            row = conn.execute(
                "SELECT * FROM channel_skill_versions WHERE id = ?", (skill_version_id,)
            ).fetchone()
            if not row:
                raise NotFoundError("skill_version_not_found", f"Skill version '{skill_version_id}' not found.")
            if int(row["version"]) != expected_version:
                raise ConflictDomainError(
                    "revision_conflict",
                    f"Expected skill version {expected_version}, got {row['version']}.",
                )
            if row["status"] == "approved":
                return self._row_to_skill(row)
            if row["status"] != "draft":
                raise ConflictDomainError(
                    "invalid_skill_status",
                    f"Cannot approve skill version in status '{row['status']}'.",
                )
            conn.execute(
                """
                UPDATE channel_skill_versions
                SET status = 'approved', approved_by = ?, approved_at = ?, updated_at = ?
                WHERE id = ? AND status = 'draft'
                """,
                (actor_id, now, now, skill_version_id),
            )
            self.audit.append_in_tx(
                conn,
                entity_type="channel_skill_version",
                entity_id=skill_version_id,
                action="skill_version_approved",
                actor_id=actor_id,
                correlation_id=correlation_id,
                details={"channel_id": row["channel_id"], "version": int(row["version"])},
            )
        return self.get_skill_version(skill_version_id)

    @staticmethod
    def _compute_skill_etag(row: sqlite3.Row) -> str:
        return f"v{row['version']}-{row['updated_at']}"

    @classmethod
    def _row_to_skill(cls, row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "channel_id": row["channel_id"],
            "version": int(row["version"]),
            "status": row["status"],
            "rules": json.loads(row["rules_json"]),
            "evidence": json.loads(row["evidence_json"]),
            "workflow_meta": json.loads(row["workflow_meta_json"]),
            "approved_by": row["approved_by"],
            "approved_at": row["approved_at"],
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
            "etag": cls._compute_skill_etag(row),
        }


class JobQueueRepository:
    """Durable SQLite WAL job queue supporting atomic claim, lease fencing, heartbeat, retry, and cancel."""

    def __init__(self, db: SqliteDatabase, audit: AuditRepository) -> None:
        self.db = db
        self.audit = audit

    def enqueue_workflow_job(
        self,
        *,
        channel_id: str | None,
        project_id: str | None,
        kind: str,
        step_key: str,
        workflow_id: str,
        workflow_version: str,
        workflow_sha256: str,
        input_hash: str,
        idempotency_key: str,
        payload: dict[str, Any],
        max_attempts: int = 3,
    ) -> tuple[dict[str, Any], bool]:
        """Atomically creates workflow_run + workflow_step + job, or returns existing job on matching idempotency_key."""
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            existing = conn.execute(
                "SELECT * FROM jobs WHERE idempotency_key = ?", (idempotency_key,)
            ).fetchone()
            if existing:
                return self._row_to_job(conn, existing), False

            run_id = new_id("run")
            step_id = new_id("stp")
            job_id = new_id("job")

            conn.execute(
                """
                INSERT INTO workflow_runs
                    (id, project_id, channel_id, kind, workflow_id, workflow_version, workflow_sha256, status, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, 'queued', ?, ?)
                """,
                (run_id, project_id, channel_id, kind, workflow_id, workflow_version, workflow_sha256, now, now),
            )
            conn.execute(
                """
                INSERT INTO workflow_steps
                    (id, run_id, step_key, status, input_hash, output_refs_json, attempt, updated_at)
                VALUES (?, ?, ?, 'pending', ?, '[]', 0, ?)
                """,
                (step_id, run_id, step_key, input_hash, now),
            )
            conn.execute(
                """
                INSERT INTO jobs
                    (id, run_id, step_id, kind, status, progress, attempt, max_attempts, available_at,
                     idempotency_key, payload_json, output_refs_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, 'queued', 0, 0, ?, ?, ?, ?, '[]', ?, ?)
                """,
                (
                    job_id,
                    run_id,
                    step_id,
                    kind,
                    max_attempts,
                    now,
                    idempotency_key,
                    json.dumps(payload, ensure_ascii=False),
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            return self._row_to_job(conn, row), True

    def expire_exhausted_leases(self, now_iso: str | None = None) -> int:
        """Marks leased jobs whose lease expired and reached max_attempts as failed."""
        now = now_iso or utc_now_iso()
        with self.db.write_tx() as conn:
            exhausted = conn.execute(
                """
                UPDATE jobs
                SET status = 'failed',
                    lease_owner = NULL,
                    lease_until = NULL,
                    last_error_code = 'lease_expired_max_attempts',
                    last_error_message = 'Worker lease expired after reaching max_attempts.',
                    updated_at = ?
                WHERE status = 'leased' AND lease_until < ? AND attempt >= max_attempts
                RETURNING id, run_id, step_id
                """,
                (now, now),
            ).fetchall()
            for r in exhausted:
                conn.execute(
                    "UPDATE workflow_steps SET status = 'failed', updated_at = ? WHERE id = ?",
                    (now, r["step_id"]),
                )
                conn.execute(
                    "UPDATE workflow_runs SET status = 'failed', updated_at = ? WHERE id = ?",
                    (now, r["run_id"]),
                )
            return len(exhausted)

    def claim_next_job(
        self,
        *,
        worker_id: str,
        lease_seconds: int = 60,
        now_override: datetime | None = None,
    ) -> dict[str, Any] | None:
        """Atomically claims at most one eligible queued/retry_wait/expired-lease job via UPDATE ... RETURNING."""
        now_dt = now_override or utc_now()
        now_iso = now_dt.isoformat()
        lease_until_iso = (now_dt + timedelta(seconds=lease_seconds)).isoformat()

        self.expire_exhausted_leases(now_iso=now_iso)

        with self.db.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO worker_heartbeats (worker_id, updated_at, active_job_id)
                VALUES (?, ?, NULL)
                ON CONFLICT(worker_id) DO UPDATE SET updated_at = excluded.updated_at
                """,
                (worker_id, now_iso),
            )
            claimed = conn.execute(
                """
                UPDATE jobs
                SET status = 'leased',
                    lease_owner = ?,
                    lease_until = ?,
                    attempt = attempt + 1,
                    updated_at = ?
                WHERE id = (
                    SELECT id FROM jobs
                    WHERE (
                        status IN ('queued', 'retry_wait') AND available_at <= ?
                    ) OR (
                        status = 'leased' AND lease_until < ? AND attempt < max_attempts
                    )
                    ORDER BY available_at ASC, created_at ASC
                    LIMIT 1
                )
                RETURNING *
                """,
                (worker_id, lease_until_iso, now_iso, now_iso, now_iso),
            ).fetchone()

            if not claimed:
                return None

            conn.execute(
                "UPDATE workflow_steps SET status = 'running', attempt = ?, updated_at = ? WHERE id = ?",
                (int(claimed["attempt"]), now_iso, claimed["step_id"]),
            )
            conn.execute(
                "UPDATE workflow_runs SET status = 'running', updated_at = ? WHERE id = ?",
                (now_iso, claimed["run_id"]),
            )
            conn.execute(
                "UPDATE worker_heartbeats SET active_job_id = ?, updated_at = ? WHERE worker_id = ?",
                (claimed["id"], now_iso, worker_id),
            )
            return self._row_to_job(conn, claimed)

    def renew_lease(self, *, job_id: str, worker_id: str, lease_seconds: int, progress: int | None = None) -> bool:
        """Renews lease only if worker_id still owns the lease and job was not cancelled."""
        now_dt = utc_now()
        now_iso = now_dt.isoformat()
        lease_until_iso = (now_dt + timedelta(seconds=lease_seconds)).isoformat()
        with self.db.write_tx() as conn:
            if progress is not None:
                cur = conn.execute(
                    """
                    UPDATE jobs
                    SET lease_until = ?, progress = ?, updated_at = ?
                    WHERE id = ? AND lease_owner = ? AND status = 'leased'
                    """,
                    (lease_until_iso, max(0, min(99, int(progress))), now_iso, job_id, worker_id),
                )
            else:
                cur = conn.execute(
                    """
                    UPDATE jobs
                    SET lease_until = ?, updated_at = ?
                    WHERE id = ? AND lease_owner = ? AND status = 'leased'
                    """,
                    (lease_until_iso, now_iso, job_id, worker_id),
                )
            conn.execute(
                "UPDATE worker_heartbeats SET updated_at = ? WHERE worker_id = ?",
                (now_iso, worker_id),
            )
            return cur.rowcount == 1

    def has_valid_lease(self, *, job_id: str, worker_id: str) -> bool:
        now_iso = utc_now_iso()
        with self.db.read_conn() as conn:
            row = conn.execute(
                "SELECT status, lease_owner, lease_until FROM jobs WHERE id = ?",
                (job_id,),
            ).fetchone()
            if not row:
                return False
            return (
                row["status"] == "leased"
                and row["lease_owner"] == worker_id
                and bool(row["lease_until"] and row["lease_until"] >= now_iso)
            )

    def complete_job_fenced(
        self,
        *,
        job_id: str,
        worker_id: str,
        output_refs: list[dict[str, Any]],
    ) -> bool:
        """Fenced commit: succeeds ONLY if worker_id still holds an active 'leased' status."""
        now_iso = utc_now_iso()
        refs_json = json.dumps(output_refs, ensure_ascii=False)
        with self.db.write_tx() as conn:
            row = conn.execute(
                """
                UPDATE jobs
                SET status = 'succeeded',
                    progress = 100,
                    lease_owner = NULL,
                    lease_until = NULL,
                    output_refs_json = ?,
                    last_error_code = NULL,
                    last_error_message = NULL,
                    updated_at = ?
                WHERE id = ? AND lease_owner = ? AND status = 'leased' AND lease_until >= ?
                RETURNING run_id, step_id
                """,
                (refs_json, now_iso, job_id, worker_id, now_iso),
            ).fetchone()
            if not row:
                return False
            conn.execute(
                "UPDATE workflow_steps SET status = 'succeeded', output_refs_json = ?, updated_at = ? WHERE id = ?",
                (refs_json, now_iso, row["step_id"]),
            )
            conn.execute(
                "UPDATE workflow_runs SET status = 'succeeded', updated_at = ? WHERE id = ?",
                (now_iso, row["run_id"]),
            )
            conn.execute(
                "UPDATE worker_heartbeats SET active_job_id = NULL, updated_at = ? WHERE worker_id = ?",
                (now_iso, worker_id),
            )
            return True

    def fail_or_retry_job_fenced(
        self,
        *,
        job_id: str,
        worker_id: str,
        error_code: str,
        error_message: str,
        retry_delay_seconds: float | None,
    ) -> bool:
        """Marks job retry_wait (if retry_delay_seconds given) or terminal failed, fenced by lease_owner."""
        now_dt = utc_now()
        now_iso = now_dt.isoformat()
        safe_msg = GLOBAL_REDACTOR.scrub_text(error_message)[:500]

        with self.db.write_tx() as conn:
            if retry_delay_seconds is not None:
                avail_iso = (now_dt + timedelta(seconds=retry_delay_seconds)).isoformat()
                row = conn.execute(
                    """
                    UPDATE jobs
                    SET status = 'retry_wait',
                        lease_owner = NULL,
                        lease_until = NULL,
                        available_at = ?,
                        last_error_code = ?,
                        last_error_message = ?,
                        updated_at = ?
                    WHERE id = ? AND lease_owner = ? AND status = 'leased'
                    RETURNING run_id, step_id
                    """,
                    (avail_iso, error_code, safe_msg, now_iso, job_id, worker_id),
                ).fetchone()
                if not row:
                    return False
                conn.execute(
                    "UPDATE workflow_steps SET status = 'pending', updated_at = ? WHERE id = ?",
                    (now_iso, row["step_id"]),
                )
                conn.execute(
                    "UPDATE workflow_runs SET status = 'queued', updated_at = ? WHERE id = ?",
                    (now_iso, row["run_id"]),
                )
            else:
                row = conn.execute(
                    """
                    UPDATE jobs
                    SET status = 'failed',
                        lease_owner = NULL,
                        lease_until = NULL,
                        last_error_code = ?,
                        last_error_message = ?,
                        updated_at = ?
                    WHERE id = ? AND lease_owner = ? AND status = 'leased'
                    RETURNING run_id, step_id
                    """,
                    (error_code, safe_msg, now_iso, job_id, worker_id),
                ).fetchone()
                if not row:
                    return False
                conn.execute(
                    "UPDATE workflow_steps SET status = 'failed', updated_at = ? WHERE id = ?",
                    (now_iso, row["step_id"]),
                )
                conn.execute(
                    "UPDATE workflow_runs SET status = 'failed', updated_at = ? WHERE id = ?",
                    (now_iso, row["run_id"]),
                )
            conn.execute(
                "UPDATE worker_heartbeats SET active_job_id = NULL, updated_at = ? WHERE worker_id = ?",
                (now_iso, worker_id),
            )
            return True

    def cancel_job(self, *, job_id: str, actor_id: str, correlation_id: str) -> dict[str, Any]:
        """Idempotently cancels queued/leased/retry_wait jobs; terminal jobs return unchanged."""
        now_iso = utc_now_iso()
        with self.db.write_tx() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if not row:
                raise NotFoundError("job_not_found", f"Job '{job_id}' not found.")
            if row["status"] in ("succeeded", "failed", "cancelled"):
                return self._row_to_job(conn, row)

            conn.execute(
                """
                UPDATE jobs
                SET status = 'cancelled',
                    lease_owner = NULL,
                    lease_until = NULL,
                    updated_at = ?
                WHERE id = ?
                """,
                (now_iso, job_id),
            )
            conn.execute(
                "UPDATE workflow_steps SET status = 'cancelled', updated_at = ? WHERE id = ?",
                (now_iso, row["step_id"]),
            )
            conn.execute(
                "UPDATE workflow_runs SET status = 'cancelled', updated_at = ? WHERE id = ?",
                (now_iso, row["run_id"]),
            )
            self.audit.append_in_tx(
                conn,
                entity_type="job",
                entity_id=job_id,
                action="job_cancelled",
                actor_id=actor_id,
                correlation_id=correlation_id,
                details={"previous_status": row["status"]},
            )
            updated = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            return self._row_to_job(conn, updated)

    def get_job(self, job_id: str) -> dict[str, Any]:
        with self.db.read_conn() as conn:
            row = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
            if not row:
                raise NotFoundError("job_not_found", f"Job '{job_id}' not found.")
            return self._row_to_job(conn, row)

    def list_channel_jobs(self, channel_id: str) -> list[dict[str, Any]]:
        with self.db.read_conn() as conn:
            rows = conn.execute(
                """
                SELECT j.*
                FROM jobs j
                JOIN workflow_runs r ON r.id = j.run_id
                WHERE r.channel_id = ?
                ORDER BY j.created_at DESC
                LIMIT 20
                """,
                (channel_id,),
            ).fetchall()
            return [self._row_to_job(conn, r) for r in rows]

    def list_project_jobs(self, project_id: str) -> list[dict[str, Any]]:
        with self.db.read_conn() as conn:
            rows = conn.execute(
                """
                SELECT j.*
                FROM jobs j
                JOIN workflow_runs r ON r.id = j.run_id
                WHERE r.project_id = ?
                ORDER BY j.created_at DESC
                LIMIT 20
                """,
                (project_id,),
            ).fetchall()
            return [self._row_to_job(conn, r) for r in rows]

    def sum_project_spent_minor(self, project_id: str) -> int:
        with self.db.read_conn() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(SUM(u.cost_minor), 0) AS total_minor
                FROM provider_usage u
                JOIN jobs j ON j.id = u.job_id
                JOIN workflow_runs r ON r.id = j.run_id
                WHERE r.project_id = ?
                """,
                (project_id,),
            ).fetchone()
            return int(row["total_minor"]) if row else 0

    def record_provider_usage(
        self,
        *,
        provider_call_id: str,
        job_id: str | None,
        provider: str,
        model: str,
        unit: str,
        quantity: str,
        cost_minor: int | None,
        currency: str | None,
        cost_kind: str,
    ) -> None:
        with self.db.write_tx() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO provider_usage
                    (id, provider_call_id, job_id, provider, model, unit, quantity, cost_minor, currency, cost_kind, observed_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    new_id("usg"),
                    provider_call_id,
                    job_id,
                    provider,
                    model,
                    unit,
                    quantity,
                    cost_minor,
                    currency,
                    cost_kind,
                    utc_now_iso(),
                ),
            )

    def has_recent_worker_heartbeat(self, max_age_seconds: int = 45) -> bool:
        threshold = (utc_now() - timedelta(seconds=max_age_seconds)).isoformat()
        with self.db.read_conn() as conn:
            row = conn.execute(
                "SELECT 1 FROM worker_heartbeats WHERE updated_at >= ? LIMIT 1",
                (threshold,),
            ).fetchone()
            return row is not None

    @staticmethod
    def _row_to_job(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        step_row = conn.execute(
            "SELECT step_key FROM workflow_steps WHERE id = ?", (row["step_id"],)
        ).fetchone()
        run_row = conn.execute(
            "SELECT workflow_id, workflow_version, channel_id, project_id FROM workflow_runs WHERE id = ?",
            (row["run_id"],),
        ).fetchone()
        return {
            "id": row["id"],
            "run_id": row["run_id"],
            "step_id": row["step_id"],
            "step": step_row["step_key"] if step_row else row["kind"],
            "kind": row["kind"],
            "status": row["status"],
            "progress": int(row["progress"]),
            "attempt": int(row["attempt"]),
            "max_attempts": int(row["max_attempts"]),
            "available_at": row["available_at"],
            "error_code": row["last_error_code"],
            "error_message": row["last_error_message"],
            "output_refs": json.loads(row["output_refs_json"]),
            "payload": json.loads(row["payload_json"]),
            "workflow_id": run_row["workflow_id"] if run_row else None,
            "workflow_version": run_row["workflow_version"] if run_row else None,
            "channel_id": run_row["channel_id"] if run_row else None,
            "project_id": run_row["project_id"] if run_row else None,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }
