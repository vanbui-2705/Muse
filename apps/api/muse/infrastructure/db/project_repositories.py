from __future__ import annotations

import json
import sqlite3
from typing import Any

from muse.domains.common import ConflictDomainError, NotFoundError, new_id, utc_now_iso
from muse.domains.content import ApprovalDecision, MetadataDraftPayload
from muse.infrastructure.db.repositories import AuditRepository
from muse.infrastructure.db.sqlite_conn import SqliteDatabase


class ProjectsAndApprovalsRepository:
    """Persistence owner for video_projects, script_revisions, metadata_revisions, and approvals."""

    def __init__(self, db: SqliteDatabase, audit: AuditRepository) -> None:
        self.db = db
        self.audit = audit

    def create_project(
        self,
        *,
        channel_id: str,
        skill_version_id: str,
        topic: str,
        reference_notes: str,
        initial_metadata: MetadataDraftPayload,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        pr_id = new_id("pr")
        mr_id = new_id("mrev")
        now = utc_now_iso()
        meta_dict = initial_metadata.model_dump()
        meta_sha = initial_metadata.canonical_sha256()

        with self.db.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO video_projects
                    (id, channel_id, skill_version_id, topic, reference_notes, status,
                     current_script_revision_id, metadata_revision, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, 'draft', NULL, 1, ?, ?)
                """,
                (pr_id, channel_id, skill_version_id, topic, reference_notes, now, now),
            )
            conn.execute(
                """
                INSERT INTO metadata_revisions
                    (id, project_id, revision, metadata_json, sha256, created_at)
                VALUES (?, ?, 1, ?, ?, ?)
                """,
                (mr_id, pr_id, json.dumps(meta_dict, ensure_ascii=False), meta_sha, now),
            )
            self.audit.append_in_tx(
                conn,
                entity_type="video_project",
                entity_id=pr_id,
                action="project_created",
                actor_id=actor_id,
                correlation_id=correlation_id,
                details={
                    "channel_id": channel_id,
                    "skill_version_id": skill_version_id,
                    "topic": topic,
                },
            )
        return self.get_project(pr_id)

    def list_projects(self, channel_id: str | None = None) -> list[dict[str, Any]]:
        with self.db.read_conn() as conn:
            if channel_id:
                rows = conn.execute(
                    "SELECT * FROM video_projects WHERE channel_id = ? ORDER BY created_at DESC",
                    (channel_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM video_projects ORDER BY created_at DESC"
                ).fetchall()
            return [self._hydrate_project(conn, r) for r in rows]

    def get_project(self, project_id: str) -> dict[str, Any]:
        with self.db.read_conn() as conn:
            row = conn.execute(
                "SELECT * FROM video_projects WHERE id = ?", (project_id,)
            ).fetchone()
            if not row:
                raise NotFoundError("project_not_found", f"VideoProject '{project_id}' not found.")
            return self._hydrate_project(conn, row)

    def list_script_revisions(self, project_id: str) -> list[dict[str, Any]]:
        self.get_project(project_id)
        with self.db.read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM script_revisions WHERE project_id = ? ORDER BY revision DESC",
                (project_id,),
            ).fetchall()
            return [self._row_to_script_revision(r) for r in rows]

    def get_script_revision(self, script_revision_id: str) -> dict[str, Any]:
        with self.db.read_conn() as conn:
            row = conn.execute(
                "SELECT * FROM script_revisions WHERE id = ?", (script_revision_id,)
            ).fetchone()
            if not row:
                raise NotFoundError("script_revision_not_found", f"Script revision '{script_revision_id}' not found.")
            return self._row_to_script_revision(row)

    def create_script_revision(
        self,
        *,
        project_id: str,
        script: dict[str, Any],
        storyboard: list[dict[str, Any]],
        claims: list[dict[str, Any]],
        rubric: dict[str, Any] | None = None,
        workflow_meta: dict[str, Any] | None = None,
        expected_revision: int | None = None,
        actor_id: str = "local_operator",
        correlation_id: str = "system",
    ) -> dict[str, Any]:
        """Appends revision k+1 atomically and invalidates all active script/final approvals."""
        sr_id = new_id("srev")
        now = utc_now_iso()

        with self.db.write_tx() as conn:
            proj = conn.execute("SELECT id, status FROM video_projects WHERE id = ?", (project_id,)).fetchone()
            if not proj:
                raise NotFoundError("project_not_found", f"VideoProject '{project_id}' not found.")
            if proj["status"] == "published":
                raise ConflictDomainError("project_already_published", "Published projects cannot be edited.")

            max_row = conn.execute(
                "SELECT COALESCE(MAX(revision), 0) AS max_rev FROM script_revisions WHERE project_id = ?",
                (project_id,),
            ).fetchone()
            current_rev = int(max_row["max_rev"])
            if expected_revision is not None and expected_revision != current_rev:
                raise ConflictDomainError(
                    "revision_conflict",
                    f"Script revision conflict: expected {expected_revision}, server is at {current_rev}.",
                )

            next_rev = current_rev + 1
            conn.execute(
                """
                INSERT INTO script_revisions
                    (id, project_id, revision, script_json, storyboard_json, claims_json, rubric_json, workflow_meta_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    sr_id,
                    project_id,
                    next_rev,
                    json.dumps(script, ensure_ascii=False),
                    json.dumps(storyboard, ensure_ascii=False),
                    json.dumps(claims, ensure_ascii=False),
                    json.dumps(rubric or {}, ensure_ascii=False),
                    json.dumps(workflow_meta or {}, ensure_ascii=False),
                    now,
                ),
            )

            # Move project back to script_review and point to new revision
            conn.execute(
                """
                UPDATE video_projects
                SET current_script_revision_id = ?,
                    status = 'script_review',
                    updated_at = ?
                WHERE id = ?
                """,
                (sr_id, now, project_id),
            )

            # Invalidate any previously approved script or final approvals!
            inv_cur = conn.execute(
                """
                UPDATE approvals
                SET status = 'invalidated'
                WHERE project_id = ? AND status = 'approved' AND kind IN ('script', 'final')
                """,
                (project_id,),
            )
            if inv_cur.rowcount > 0:
                self.audit.append_in_tx(
                    conn,
                    entity_type="video_project",
                    entity_id=project_id,
                    action="approval_invalidated_by_script_edit",
                    actor_id=actor_id,
                    correlation_id=correlation_id,
                    details={"new_script_revision": next_rev, "invalidated_count": inv_cur.rowcount},
                )

        return self.get_script_revision(sr_id)

    def create_metadata_revision(
        self,
        *,
        project_id: str,
        metadata: MetadataDraftPayload,
        expected_revision: int | None,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        """Appends metadata revision m+1 and invalidates any final approval."""
        mr_id = new_id("mrev")
        now = utc_now_iso()
        meta_dict = metadata.model_dump()
        sha256 = metadata.canonical_sha256()

        with self.db.write_tx() as conn:
            proj = conn.execute(
                "SELECT id, status, metadata_revision FROM video_projects WHERE id = ?",
                (project_id,),
            ).fetchone()
            if not proj:
                raise NotFoundError("project_not_found", f"VideoProject '{project_id}' not found.")
            if proj["status"] == "published":
                raise ConflictDomainError("project_already_published", "Published projects cannot be edited.")

            current_rev = int(proj["metadata_revision"])
            if expected_revision is not None and expected_revision != current_rev:
                raise ConflictDomainError(
                    "revision_conflict",
                    f"Metadata revision conflict: expected {expected_revision}, server is at {current_rev}.",
                )

            next_rev = current_rev + 1
            conn.execute(
                """
                INSERT INTO metadata_revisions (id, project_id, revision, metadata_json, sha256, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (mr_id, project_id, next_rev, json.dumps(meta_dict, ensure_ascii=False), sha256, now),
            )
            next_status = "final_review" if proj["status"] == "approved" else proj["status"]
            conn.execute(
                """
                UPDATE video_projects
                SET metadata_revision = ?, status = ?, updated_at = ?
                WHERE id = ?
                """,
                (next_rev, next_status, now, project_id),
            )

            # Metadata edit invalidates final approval (does NOT invalidate script approval)
            inv_cur = conn.execute(
                """
                UPDATE approvals
                SET status = 'invalidated'
                WHERE project_id = ? AND kind = 'final' AND status = 'approved'
                """,
                (project_id,),
            )
            if inv_cur.rowcount > 0:
                self.audit.append_in_tx(
                    conn,
                    entity_type="video_project",
                    entity_id=project_id,
                    action="final_approval_invalidated_by_metadata_edit",
                    actor_id=actor_id,
                    correlation_id=correlation_id,
                    details={"new_metadata_revision": next_rev},
                )

        return {
            "id": mr_id,
            "project_id": project_id,
            "revision": next_rev,
            "metadata": meta_dict,
            "sha256": sha256,
            "etag": f"mrev-{next_rev}",
            "created_at": now,
        }

    def decide_script_approval(
        self,
        *,
        project_id: str,
        script_revision_id: str,
        decision: ApprovalDecision,
        note: str,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        ap_id = new_id("apr")
        now = utc_now_iso()
        target_status = "approved" if decision == "approve" else "rejected"

        with self.db.write_tx() as conn:
            proj = conn.execute(
                "SELECT id, current_script_revision_id FROM video_projects WHERE id = ?",
                (project_id,),
            ).fetchone()
            if not proj:
                raise NotFoundError("project_not_found", f"VideoProject '{project_id}' not found.")
            if proj["current_script_revision_id"] != script_revision_id:
                raise ConflictDomainError(
                    "stale_script_revision",
                    "Script revision changed concurrently before approval was recorded.",
                )

            # Supersede earlier active script approvals for this project
            conn.execute(
                """
                UPDATE approvals
                SET status = 'invalidated'
                WHERE project_id = ? AND kind = 'script' AND status = 'approved'
                """,
                (project_id,),
            )
            conn.execute(
                """
                INSERT INTO approvals
                    (id, project_id, kind, script_revision_id, status, note, actor_id, decided_at)
                VALUES (?, ?, 'script', ?, ?, ?, ?, ?)
                """,
                (ap_id, project_id, script_revision_id, target_status, note.strip(), actor_id, now),
            )
            self.audit.append_in_tx(
                conn,
                entity_type="approval",
                entity_id=ap_id,
                action="script_approved" if target_status == "approved" else "script_rejected",
                actor_id=actor_id,
                correlation_id=correlation_id,
                details={
                    "project_id": project_id,
                    "script_revision_id": script_revision_id,
                    "status": target_status,
                },
            )

        return {
            "approval_id": ap_id,
            "project_id": project_id,
            "kind": "script",
            "script_revision_id": script_revision_id,
            "status": target_status,
            "note": note.strip(),
            "actor_id": actor_id,
            "decided_at": now,
        }

    def _hydrate_project(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        pr_id = row["id"]
        sk_row = conn.execute(
            "SELECT id, version, status, rules_json FROM channel_skill_versions WHERE id = ?",
            (row["skill_version_id"],),
        ).fetchone()
        ch_row = conn.execute(
            "SELECT id, name FROM channels WHERE id = ?",
            (row["channel_id"],),
        ).fetchone()

        cur_script = None
        if row["current_script_revision_id"]:
            sr_row = conn.execute(
                "SELECT * FROM script_revisions WHERE id = ?",
                (row["current_script_revision_id"],),
            ).fetchone()
            if sr_row:
                cur_script = self._row_to_script_revision(sr_row)

        mr_row = conn.execute(
            "SELECT * FROM metadata_revisions WHERE project_id = ? AND revision = ?",
            (pr_id, int(row["metadata_revision"])),
        ).fetchone()
        cur_meta = (
            {
                "id": mr_row["id"],
                "revision": int(mr_row["revision"]),
                "metadata": json.loads(mr_row["metadata_json"]),
                "sha256": mr_row["sha256"],
                "etag": f"mrev-{mr_row['revision']}",
                "created_at": mr_row["created_at"],
            }
            if mr_row
            else None
        )

        # Latest script approval record for this project (to show approved / rejected / invalidated clearly!)
        ap_row = conn.execute(
            """
            SELECT id, script_revision_id, status, note, actor_id, decided_at
            FROM approvals
            WHERE project_id = ? AND kind = 'script'
            ORDER BY rowid DESC LIMIT 1
            """,
            (pr_id,),
        ).fetchone()

        spent_row = conn.execute(
            """
            SELECT COALESCE(SUM(u.cost_minor), 0) AS total_minor
            FROM provider_usage u
            JOIN jobs j ON j.id = u.job_id
            JOIN workflow_runs r ON r.id = j.run_id
            WHERE r.project_id = ?
            """,
            (pr_id,),
        ).fetchone()

        scene_bindings: list[dict[str, Any]] = []
        if row["current_script_revision_id"]:
            sb_rows = conn.execute(
                """
                SELECT sequence, visual_asset_id, audio_asset_id, duration_ms, updated_at
                FROM scene_media_bindings
                WHERE project_id = ? AND script_revision_id = ?
                ORDER BY sequence ASC
                """,
                (pr_id, row["current_script_revision_id"]),
            ).fetchall()
            scene_bindings = [
                {
                    "sequence": int(sb["sequence"]),
                    "visual_asset_id": sb["visual_asset_id"],
                    "audio_asset_id": sb["audio_asset_id"],
                    "duration_ms": int(sb["duration_ms"]) if sb["duration_ms"] is not None else None,
                    "updated_at": sb["updated_at"],
                }
                for sb in sb_rows
            ]

        mf_row = conn.execute(
            "SELECT * FROM video_manifests WHERE project_id = ? ORDER BY revision DESC LIMIT 1",
            (pr_id,),
        ).fetchone()
        latest_manifest = (
            {
                "id": mf_row["id"],
                "revision": int(mf_row["revision"]),
                "script_revision_id": mf_row["script_revision_id"],
                "manifest": json.loads(mf_row["manifest_json"]),
                "sha256": mf_row["sha256"],
                "created_at": mf_row["created_at"],
            }
            if mf_row
            else None
        )

        art_row = conn.execute(
            "SELECT * FROM render_artifacts WHERE project_id = ? ORDER BY created_at DESC LIMIT 1",
            (pr_id,),
        ).fetchone()
        latest_render_artifact = None
        if art_row:
            qa_row = conn.execute(
                "SELECT * FROM qa_reports WHERE render_artifact_id = ?",
                (art_row["id"],),
            ).fetchone()
            art_keys = art_row.keys()
            thumb_id = art_row["thumbnail_asset_id"] if "thumbnail_asset_id" in art_keys else None
            latest_render_artifact = {
                "id": art_row["id"],
                "manifest_id": art_row["manifest_id"],
                "asset_id": art_row["asset_id"],
                "thumbnail_asset_id": thumb_id,
                "thumbnail_url": (
                    f"/api/v1/projects/{pr_id}/artifacts/{art_row['id']}/thumbnail"
                    if thumb_id
                    else None
                ),
                "render_hash": art_row["render_hash"],
                "qa_status": art_row["qa_status"],
                "qa_report": (
                    {
                        "id": qa_row["id"],
                        "status": qa_row["status"],
                        "technical": json.loads(qa_row["technical_json"]),
                        "rights": json.loads(qa_row["rights_json"]),
                        "content": json.loads(qa_row["content_json"]),
                        "created_at": qa_row["created_at"],
                    }
                    if qa_row
                    else None
                ),
                "stream_url": f"/api/v1/projects/{pr_id}/artifacts/{art_row['id']}/stream",
                "created_at": art_row["created_at"],
            }

        fap_row = conn.execute(
            """
            SELECT id, render_artifact_id, render_hash, metadata_revision, status, note, actor_id, decided_at
            FROM approvals
            WHERE project_id = ? AND kind = 'final'
            ORDER BY rowid DESC LIMIT 1
            """,
            (pr_id,),
        ).fetchone()

        pub_row = conn.execute(
            "SELECT * FROM publish_attempts WHERE project_id = ? ORDER BY created_at DESC LIMIT 1",
            (pr_id,),
        ).fetchone()

        row_keys = row.keys()
        return {
            "id": pr_id,
            "channel_id": row["channel_id"],
            "channel_name": ch_row["name"] if ch_row else row["channel_id"],
            "skill_version_id": row["skill_version_id"],
            "skill_version": int(sk_row["version"]) if sk_row else None,
            "skill_rules": json.loads(sk_row["rules_json"]) if sk_row else None,
            "topic": row["topic"],
            "reference_notes": row["reference_notes"],
            "bgm_asset_id": row["bgm_asset_id"] if "bgm_asset_id" in row_keys else None,
            "status": row["status"],
            "current_script_revision_id": row["current_script_revision_id"],
            "current_script_revision": cur_script,
            "metadata_revision": int(row["metadata_revision"]),
            "current_metadata": cur_meta,
            "script_approval": (
                {
                    "approval_id": ap_row["id"],
                    "script_revision_id": ap_row["script_revision_id"],
                    "status": ap_row["status"],
                    "note": ap_row["note"],
                    "actor_id": ap_row["actor_id"],
                    "decided_at": ap_row["decided_at"],
                }
                if ap_row
                else None
            ),
            "scene_bindings": scene_bindings,
            "latest_manifest": latest_manifest,
            "latest_render_artifact": latest_render_artifact,
            "final_approval": (
                {
                    "approval_id": fap_row["id"],
                    "render_artifact_id": fap_row["render_artifact_id"],
                    "render_hash": fap_row["render_hash"],
                    "metadata_revision": int(fap_row["metadata_revision"]) if fap_row["metadata_revision"] is not None else None,
                    "status": fap_row["status"],
                    "note": fap_row["note"],
                    "actor_id": fap_row["actor_id"],
                    "decided_at": fap_row["decided_at"],
                }
                if fap_row
                else None
            ),
            "latest_publish_attempt": (
                {
                    "id": pub_row["id"],
                    "approval_id": pub_row["approval_id"],
                    "privacy_status": pub_row["privacy_status"],
                    "status": pub_row["status"],
                    "reconciliation_required": pub_row["status"] == "unknown",
                    "external_id": pub_row["external_id"],
                    "remote_url": pub_row["remote_url"],
                    "error_code": pub_row["error_code"],
                    "error_message": pub_row["error_message"],
                    "updated_at": pub_row["updated_at"],
                }
                if pub_row
                else None
            ),
            "spent_minor": int(spent_row["total_minor"]) if spent_row else 0,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    @staticmethod
    def _row_to_script_revision(row: sqlite3.Row) -> dict[str, Any]:
        rev = int(row["revision"])
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "revision": rev,
            "etag": f"srev-{rev}",
            "script": json.loads(row["script_json"]),
            "storyboard": json.loads(row["storyboard_json"]),
            "claims": json.loads(row["claims_json"]),
            "rubric": json.loads(row["rubric_json"]),
            "workflow_meta": json.loads(row["workflow_meta_json"]),
            "created_at": row["created_at"],
        }
