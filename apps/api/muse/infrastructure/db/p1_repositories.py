from __future__ import annotations

import json
import sqlite3
from typing import Any

from muse.domains.common import ConflictDomainError, NotFoundError, new_id, utc_now_iso
from muse.domains.p1_growth import ConfidenceLevel, MetricName, SnapshotAvailability, SnapshotSource
from muse.infrastructure.db.repositories import AuditRepository
from muse.infrastructure.db.sqlite_conn import SqliteDatabase


class P1Repository:
    """Persistence owner for P1 tables: research_runs, research_findings, strategy_versions, calendar_entries, analytics_snapshots, learning_recommendations."""

    def __init__(self, db: SqliteDatabase, audit: AuditRepository) -> None:
        self.db = db
        self.audit = audit

    # --- Research & Opportunity Scoring (RE-01, RE-02) ---
    def create_research_run(self, *, channel_id: str) -> dict[str, Any]:
        run_id = new_id("rrun")
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO research_runs (id, channel_id, status, started_at, finished_at)
                VALUES (?, ?, 'completed', ?, ?)
                """,
                (run_id, channel_id, now, now),
            )
        return {"id": run_id, "channel_id": channel_id, "status": "completed", "started_at": now, "finished_at": now}

    def upsert_research_finding(
        self,
        *,
        run_id: str,
        dedup_key: str,
        source_ref: str,
        rights_basis: str,
        observed_at: str,
        raw_payload: dict[str, Any],
        normalized_payload: dict[str, Any],
        score_payload: dict[str, Any] | None = None,
    ) -> tuple[dict[str, Any], bool]:
        """Deduplicates within (run_id, dedup_key) while preserving original source_ref and observed_at (AC-S5-01)."""
        with self.db.write_tx() as conn:
            run_row = conn.execute("SELECT id FROM research_runs WHERE id = ?", (run_id,)).fetchone()
            if not run_row:
                raise NotFoundError("research_run_not_found", f"Research run '{run_id}' not found.")

            existing = conn.execute(
                "SELECT * FROM research_findings WHERE run_id = ? AND dedup_key = ?",
                (run_id, dedup_key),
            ).fetchone()
            if existing:
                return self._row_to_finding(existing), False

            fid = new_id("rfnd")
            availability = "partial" if (score_payload and score_payload.get("missing_components")) else "available"
            conn.execute(
                """
                INSERT INTO research_findings
                    (id, run_id, dedup_key, source_ref, rights_basis, observed_at,
                     raw_json, normalized_json, score_json, availability)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    fid,
                    run_id,
                    dedup_key,
                    source_ref,
                    rights_basis,
                    observed_at,
                    json.dumps(raw_payload, ensure_ascii=False),
                    json.dumps(normalized_payload, ensure_ascii=False),
                    json.dumps(score_payload, ensure_ascii=False) if score_payload else None,
                    availability,
                ),
            )
            created = conn.execute("SELECT * FROM research_findings WHERE id = ?", (fid,)).fetchone()
            return self._row_to_finding(created), True

    def list_channel_findings(self, channel_id: str, run_id: str | None = None) -> list[dict[str, Any]]:
        with self.db.read_conn() as conn:
            if run_id:
                rows = conn.execute(
                    """
                    SELECT f.* FROM research_findings f
                    JOIN research_runs r ON r.id = f.run_id
                    WHERE r.channel_id = ? AND f.run_id = ?
                    ORDER BY f.observed_at DESC
                    """,
                    (channel_id, run_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT f.* FROM research_findings f
                    JOIN research_runs r ON r.id = f.run_id
                    WHERE r.channel_id = ?
                    ORDER BY f.observed_at DESC
                    """,
                    (channel_id,),
                ).fetchall()
            return [self._row_to_finding(r) for r in rows]

    # --- Strategy Versions & Calendar (ST-01) ---
    def create_strategy_draft(self, *, channel_id: str, rules: dict[str, Any]) -> dict[str, Any]:
        st_id = new_id("stv")
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            max_row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS max_ver FROM strategy_versions WHERE channel_id = ?",
                (channel_id,),
            ).fetchone()
            next_ver = int(max_row["max_ver"]) + 1
            conn.execute(
                """
                INSERT INTO strategy_versions
                    (id, channel_id, version, status, rules_json, created_at)
                VALUES (?, ?, ?, 'draft', ?, ?)
                """,
                (st_id, channel_id, next_ver, json.dumps(rules, ensure_ascii=False), now),
            )
        return self.get_strategy_version(st_id)

    def get_strategy_version(self, strategy_version_id: str) -> dict[str, Any]:
        with self.db.read_conn() as conn:
            row = conn.execute(
                "SELECT * FROM strategy_versions WHERE id = ?",
                (strategy_version_id,),
            ).fetchone()
            if not row:
                raise NotFoundError("strategy_not_found", f"StrategyVersion '{strategy_version_id}' not found.")
            return self._row_to_strategy(row)

    def list_strategy_versions(self, channel_id: str) -> list[dict[str, Any]]:
        with self.db.read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM strategy_versions WHERE channel_id = ? ORDER BY version DESC",
                (channel_id,),
            ).fetchall()
            return [self._row_to_strategy(r) for r in rows]

    def approve_strategy_version(
        self,
        *,
        strategy_version_id: str,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            row = conn.execute(
                "SELECT * FROM strategy_versions WHERE id = ?",
                (strategy_version_id,),
            ).fetchone()
            if not row:
                raise NotFoundError("strategy_not_found", f"StrategyVersion '{strategy_version_id}' not found.")
            if row["status"] != "draft":
                raise ConflictDomainError(
                    "strategy_not_draft",
                    f"Only draft strategy versions can be approved (current: {row['status']}).",
                )
            conn.execute(
                "UPDATE strategy_versions SET status = 'retired' WHERE channel_id = ? AND status = 'approved'",
                (row["channel_id"],),
            )
            conn.execute(
                """
                UPDATE strategy_versions
                SET status = 'approved', approved_by = ?, approved_at = ?
                WHERE id = ?
                """,
                (actor_id, now, strategy_version_id),
            )
            self.audit.append_in_tx(
                conn,
                entity_type="strategy_version",
                entity_id=strategy_version_id,
                action="strategy_version_approved",
                actor_id=actor_id,
                correlation_id=correlation_id,
                details={"channel_id": row["channel_id"], "version": int(row["version"])},
            )
        return self.get_strategy_version(strategy_version_id)

    def create_calendar_entry(
        self,
        *,
        strategy_version_id: str,
        channel_id: str,
        topic: str,
        planned_at: str,
        status: str = "approved",
    ) -> dict[str, Any]:
        ce_id = new_id("cal")
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO calendar_entries
                    (id, strategy_version_id, channel_id, topic, planned_at, status, project_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?, NULL, ?)
                """,
                (ce_id, strategy_version_id, channel_id, topic.strip(), planned_at.strip(), status, now),
            )
        return self.get_calendar_entry(ce_id)

    def get_calendar_entry(self, entry_id: str) -> dict[str, Any]:
        with self.db.read_conn() as conn:
            row = conn.execute("SELECT * FROM calendar_entries WHERE id = ?", (entry_id,)).fetchone()
            if not row:
                raise NotFoundError("calendar_entry_not_found", f"Calendar entry '{entry_id}' not found.")
            return dict(row)

    def list_calendar_entries(self, strategy_version_id: str) -> list[dict[str, Any]]:
        with self.db.read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM calendar_entries WHERE strategy_version_id = ? ORDER BY planned_at ASC",
                (strategy_version_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def bind_calendar_entry_project(self, *, entry_id: str, project_id: str) -> dict[str, Any]:
        with self.db.write_tx() as conn:
            conn.execute(
                "UPDATE calendar_entries SET project_id = ? WHERE id = ?",
                (project_id, entry_id),
            )
        return self.get_calendar_entry(entry_id)

    # --- Analytics Snapshots (AN-01: missing != 0) ---
    def record_analytics_snapshot(
        self,
        *,
        project_id: str | None,
        platform: str,
        external_post_id: str,
        age_hours: int,
        metric_name: MetricName,
        value: str | None,
        unit: str,
        collected_at: str,
        source: SnapshotSource,
        raw_payload: dict[str, Any],
        availability: SnapshotAvailability,
        error_code: str | None = None,
    ) -> dict[str, Any]:
        snap_id = new_id("asnp")
        stored_value = str(value) if (availability == "available" and value is not None) else None
        with self.db.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO analytics_snapshots
                    (id, project_id, platform, external_post_id, age_hours, metric_name,
                     value, unit, collected_at, source, raw_json, availability, error_code)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (platform, external_post_id, metric_name, collected_at, source) DO UPDATE SET
                    value = excluded.value,
                    availability = excluded.availability,
                    error_code = excluded.error_code
                """,
                (
                    snap_id,
                    project_id,
                    platform,
                    external_post_id,
                    int(age_hours),
                    metric_name,
                    stored_value,
                    unit,
                    collected_at,
                    source,
                    json.dumps(raw_payload, ensure_ascii=False),
                    availability,
                    error_code,
                ),
            )
            row = conn.execute(
                """
                SELECT * FROM analytics_snapshots
                WHERE platform = ? AND external_post_id = ? AND metric_name = ? AND collected_at = ? AND source = ?
                """,
                (platform, external_post_id, metric_name, collected_at, source),
            ).fetchone()
            return self._row_to_snapshot(row)

    def list_project_snapshots(self, project_id: str) -> list[dict[str, Any]]:
        with self.db.read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM analytics_snapshots WHERE project_id = ? ORDER BY age_hours ASC, metric_name ASC",
                (project_id,),
            ).fetchall()
            return [self._row_to_snapshot(r) for r in rows]

    def list_channel_snapshots(self, channel_id: str) -> list[dict[str, Any]]:
        with self.db.read_conn() as conn:
            rows = conn.execute(
                """
                SELECT s.* FROM analytics_snapshots s
                JOIN video_projects p ON p.id = s.project_id
                WHERE p.channel_id = ?
                ORDER BY s.age_hours ASC, s.collected_at DESC
                """,
                (channel_id,),
            ).fetchall()
            return [self._row_to_snapshot(r) for r in rows]

    # --- Learning Recommendations (LE-01) ---
    def create_recommendation(
        self,
        *,
        channel_id: str,
        confidence: ConfidenceLevel,
        evidence: dict[str, Any],
        proposed_change: dict[str, Any],
    ) -> dict[str, Any]:
        rec_id = new_id("rec")
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO learning_recommendations
                    (id, channel_id, evidence_json, confidence, status, proposed_change_json, created_at)
                VALUES (?, ?, ?, ?, 'draft', ?, ?)
                """,
                (
                    rec_id,
                    channel_id,
                    json.dumps(evidence, ensure_ascii=False),
                    confidence,
                    json.dumps(proposed_change, ensure_ascii=False),
                    now,
                ),
            )
        return self.get_recommendation(rec_id)

    def get_recommendation(self, recommendation_id: str) -> dict[str, Any]:
        with self.db.read_conn() as conn:
            row = conn.execute(
                "SELECT * FROM learning_recommendations WHERE id = ?",
                (recommendation_id,),
            ).fetchone()
            if not row:
                raise NotFoundError("recommendation_not_found", f"Recommendation '{recommendation_id}' not found.")
            return self._row_to_recommendation(row)

    def list_recommendations(self, channel_id: str) -> list[dict[str, Any]]:
        with self.db.read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM learning_recommendations WHERE channel_id = ? ORDER BY created_at DESC",
                (channel_id,),
            ).fetchall()
            return [self._row_to_recommendation(r) for r in rows]

    def mark_recommendation_decision(
        self,
        *,
        recommendation_id: str,
        status: str,
        created_skill_draft_id: str | None,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        with self.db.write_tx() as conn:
            conn.execute(
                """
                UPDATE learning_recommendations
                SET status = ?, created_skill_draft_id = ?
                WHERE id = ?
                """,
                (status, created_skill_draft_id, recommendation_id),
            )
            self.audit.append_in_tx(
                conn,
                entity_type="learning_recommendation",
                entity_id=recommendation_id,
                action=f"recommendation_{status}",
                actor_id=actor_id,
                correlation_id=correlation_id,
                details={"created_skill_draft_id": created_skill_draft_id},
            )
        return self.get_recommendation(recommendation_id)

    @staticmethod
    def _row_to_finding(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "run_id": row["run_id"],
            "dedup_key": row["dedup_key"],
            "source_ref": row["source_ref"],
            "rights_basis": row["rights_basis"],
            "observed_at": row["observed_at"],
            "raw": json.loads(row["raw_json"]),
            "normalized": json.loads(row["normalized_json"]),
            "score": json.loads(row["score_json"]) if row["score_json"] else None,
            "availability": row["availability"],
        }

    @staticmethod
    def _row_to_strategy(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "channel_id": row["channel_id"],
            "version": int(row["version"]),
            "status": row["status"],
            "rules": json.loads(row["rules_json"]),
            "approved_by": row["approved_by"],
            "approved_at": row["approved_at"],
            "created_at": row["created_at"],
        }

    @staticmethod
    def _row_to_snapshot(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "platform": row["platform"],
            "external_post_id": row["external_post_id"],
            "age_hours": int(row["age_hours"]),
            "metric_name": row["metric_name"],
            "value": float(row["value"]) if row["value"] is not None else None,
            "unit": row["unit"],
            "collected_at": row["collected_at"],
            "source": row["source"],
            "availability": row["availability"],
            "error_code": row["error_code"],
        }

    @staticmethod
    def _row_to_recommendation(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "channel_id": row["channel_id"],
            "confidence": row["confidence"],
            "status": row["status"],
            "evidence": json.loads(row["evidence_json"]),
            "proposed_change": json.loads(row["proposed_change_json"]),
            "created_skill_draft_id": row["created_skill_draft_id"],
            "created_at": row["created_at"],
        }
