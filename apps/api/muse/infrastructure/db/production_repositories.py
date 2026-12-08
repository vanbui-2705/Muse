from __future__ import annotations

import json
import sqlite3
from typing import Any

from muse.domains.common import ConflictDomainError, NotFoundError, new_id, utc_now_iso
from muse.domains.content import ApprovalDecision
from muse.domains.production import VideoManifestV1
from muse.infrastructure.db.repositories import AuditRepository
from muse.infrastructure.db.sqlite_conn import SqliteDatabase


class ProductionRepository:
    """Persistence owner for media_assets, scene_media_bindings, video_manifests, render_artifacts, qa_reports, and final approvals."""

    def __init__(self, db: SqliteDatabase, audit: AuditRepository) -> None:
        self.db = db
        self.audit = audit

    def create_media_asset(
        self,
        *,
        project_id: str | None,
        kind: str,
        relative_path: str,
        sha256: str,
        size_bytes: int,
        mime: str,
        rights_basis: str,
        provenance: dict[str, Any],
    ) -> dict[str, Any]:
        asset_id = new_id("ast")
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO media_assets
                    (id, project_id, kind, relative_path, sha256, size_bytes, mime, provenance_json, rights_basis, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    asset_id,
                    project_id,
                    kind,
                    relative_path,
                    sha256,
                    int(size_bytes),
                    mime,
                    json.dumps(provenance, ensure_ascii=False),
                    rights_basis,
                    now,
                ),
            )
        return self.get_media_asset(asset_id)

    def get_media_asset(self, asset_id: str) -> dict[str, Any]:
        with self.db.read_conn() as conn:
            row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (asset_id,)).fetchone()
            if not row:
                raise NotFoundError("asset_not_found", f"Media asset '{asset_id}' not found.")
            return self._row_to_asset(row)

    def get_assets_map(self, asset_ids: list[str]) -> dict[str, dict[str, Any]]:
        if not asset_ids:
            return {}
        placeholders = ",".join("?" for _ in asset_ids)
        with self.db.read_conn() as conn:
            rows = conn.execute(
                f"SELECT * FROM media_assets WHERE id IN ({placeholders})",
                tuple(asset_ids),
            ).fetchall()
            return {r["id"]: self._row_to_asset(r) for r in rows}

    def list_project_assets(self, project_id: str) -> list[dict[str, Any]]:
        with self.db.read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM media_assets WHERE project_id = ? ORDER BY created_at DESC",
                (project_id,),
            ).fetchall()
            return [self._row_to_asset(r) for r in rows]

    def get_scene_bindings(self, project_id: str, script_revision_id: str) -> dict[int, dict[str, Any]]:
        with self.db.read_conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM scene_media_bindings
                WHERE project_id = ? AND script_revision_id = ?
                ORDER BY sequence ASC
                """,
                (project_id, script_revision_id),
            ).fetchall()
            return {
                int(r["sequence"]): {
                    "sequence": int(r["sequence"]),
                    "visual_asset_id": r["visual_asset_id"],
                    "audio_asset_id": r["audio_asset_id"],
                    "duration_ms": int(r["duration_ms"]) if r["duration_ms"] is not None else None,
                    "updated_at": r["updated_at"],
                }
                for r in rows
            }

    def upsert_scene_binding(
        self,
        *,
        project_id: str,
        script_revision_id: str,
        sequence: int,
        visual_asset_id: str | None = None,
        audio_asset_id: str | None = None,
        duration_ms: int | None = None,
        invalidate_final_approval: bool = True,
        actor_id: str = "system",
        correlation_id: str = "system",
    ) -> None:
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            proj = conn.execute("SELECT channel_id FROM video_projects WHERE id = ?", (project_id,)).fetchone()
            if not proj:
                raise NotFoundError("project_not_found", f"Project '{project_id}' not found.")
            for candidate_asset_id in (visual_asset_id, audio_asset_id):
                if candidate_asset_id is not None:
                    ast = conn.execute(
                        "SELECT project_id FROM media_assets WHERE id = ?",
                        (candidate_asset_id,),
                    ).fetchone()
                    if not ast:
                        raise NotFoundError("asset_not_found", f"Asset '{candidate_asset_id}' not found.")
                    if ast["project_id"]:
                        owner_proj = conn.execute(
                            "SELECT channel_id FROM video_projects WHERE id = ?",
                            (ast["project_id"],),
                        ).fetchone()
                        if owner_proj and owner_proj["channel_id"] != proj["channel_id"]:
                            raise ConflictDomainError(
                                "asset_channel_mismatch",
                                "Cannot bind an asset owned by another channel's project.",
                            )

            existing = conn.execute(
                """
                SELECT * FROM scene_media_bindings
                WHERE project_id = ? AND script_revision_id = ? AND sequence = ?
                """,
                (project_id, script_revision_id, int(sequence)),
            ).fetchone()
            v_id = visual_asset_id if visual_asset_id is not None else (existing["visual_asset_id"] if existing else None)
            a_id = audio_asset_id if audio_asset_id is not None else (existing["audio_asset_id"] if existing else None)
            d_ms = duration_ms if duration_ms is not None else (existing["duration_ms"] if existing else None)

            conn.execute(
                """
                INSERT INTO scene_media_bindings
                    (project_id, script_revision_id, sequence, visual_asset_id, audio_asset_id, duration_ms, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (project_id, script_revision_id, sequence) DO UPDATE SET
                    visual_asset_id = excluded.visual_asset_id,
                    audio_asset_id = excluded.audio_asset_id,
                    duration_ms = excluded.duration_ms,
                    updated_at = excluded.updated_at
                """,
                (project_id, script_revision_id, int(sequence), v_id, a_id, d_ms, now),
            )

            if invalidate_final_approval:
                inv = conn.execute(
                    """
                    UPDATE approvals
                    SET status = 'invalidated'
                    WHERE project_id = ? AND kind = 'final' AND status = 'approved'
                    """,
                    (project_id,),
                )
                if inv.rowcount > 0:
                    conn.execute(
                        "UPDATE video_projects SET status = 'final_review', updated_at = ? WHERE id = ? AND status = 'approved'",
                        (now, project_id),
                    )
                    self.audit.append_in_tx(
                        conn,
                        entity_type="video_project",
                        entity_id=project_id,
                        action="final_approval_invalidated_by_scene_edit",
                        actor_id=actor_id,
                        correlation_id=correlation_id,
                        details={"sequence": int(sequence)},
                    )

    def set_project_bgm(
        self,
        *,
        project_id: str,
        bgm_asset_id: str | None,
        actor_id: str,
        correlation_id: str,
    ) -> None:
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            proj = conn.execute("SELECT id, channel_id, status FROM video_projects WHERE id = ?", (project_id,)).fetchone()
            if not proj:
                raise NotFoundError("project_not_found", f"Project '{project_id}' not found.")
            if proj["status"] == "published":
                raise ConflictDomainError("project_already_published", "Published projects cannot be edited.")
            if bgm_asset_id is not None:
                ast = conn.execute(
                    "SELECT project_id, kind, rights_basis FROM media_assets WHERE id = ?",
                    (bgm_asset_id,),
                ).fetchone()
                if not ast:
                    raise NotFoundError("asset_not_found", f"BGM asset '{bgm_asset_id}' not found.")
                if ast["kind"] != "audio":
                    raise ConflictDomainError("wrong_bgm_kind", "BGM asset must be an audio file.")
                if not str(ast["rights_basis"] or "").strip():
                    raise ConflictDomainError("missing_bgm_rights", "BGM asset lacks rights_basis.")
                if ast["project_id"]:
                    owner_proj = conn.execute(
                        "SELECT channel_id FROM video_projects WHERE id = ?",
                        (ast["project_id"],),
                    ).fetchone()
                    if owner_proj and owner_proj["channel_id"] != proj["channel_id"]:
                        raise ConflictDomainError(
                            "asset_channel_mismatch",
                            "Cannot bind an asset owned by another channel's project.",
                        )

            next_status = "final_review" if proj["status"] == "approved" else proj["status"]
            conn.execute(
                "UPDATE video_projects SET bgm_asset_id = ?, status = ?, updated_at = ? WHERE id = ?",
                (bgm_asset_id, next_status, now, project_id),
            )
            inv = conn.execute(
                """
                UPDATE approvals
                SET status = 'invalidated'
                WHERE project_id = ? AND kind = 'final' AND status = 'approved'
                """,
                (project_id,),
            )
            if inv.rowcount > 0:
                self.audit.append_in_tx(
                    conn,
                    entity_type="video_project",
                    entity_id=project_id,
                    action="final_approval_invalidated_by_bgm_change",
                    actor_id=actor_id,
                    correlation_id=correlation_id,
                    details={"bgm_asset_id": bgm_asset_id},
                )

    def create_manifest(
        self,
        *,
        manifest: VideoManifestV1,
        actor_id: str = "system",
        correlation_id: str = "system",
    ) -> dict[str, Any]:
        mf_id = new_id("mf")
        now = utc_now_iso()
        mf_dict = manifest.model_dump()
        sha256 = manifest.canonical_sha256()

        with self.db.write_tx() as conn:
            max_row = conn.execute(
                "SELECT COALESCE(MAX(revision), 0) AS max_rev FROM video_manifests WHERE project_id = ?",
                (manifest.project_id,),
            ).fetchone()
            next_rev = int(max_row["max_rev"]) + 1
            conn.execute(
                """
                INSERT INTO video_manifests
                    (id, project_id, schema_version, revision, script_revision_id, manifest_json, sha256, created_at)
                VALUES (?, ?, 1, ?, ?, ?, ?, ?)
                """,
                (
                    mf_id,
                    manifest.project_id,
                    next_rev,
                    manifest.script_revision_id,
                    json.dumps(mf_dict, ensure_ascii=False),
                    sha256,
                    now,
                ),
            )
            for sc in manifest.scenes:
                conn.execute(
                    """
                    INSERT INTO video_scenes (id, manifest_id, sequence, scene_json, created_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (new_id("vsc"), mf_id, sc.sequence, json.dumps(sc.model_dump(), ensure_ascii=False), now),
                )

            conn.execute(
                "UPDATE video_projects SET status = 'production', updated_at = ? WHERE id = ?",
                (now, manifest.project_id),
            )
            conn.execute(
                """
                UPDATE approvals
                SET status = 'invalidated'
                WHERE project_id = ? AND kind = 'final' AND status = 'approved'
                """,
                (manifest.project_id,),
            )

        return self.get_manifest(mf_id)

    def get_manifest(self, manifest_id: str) -> dict[str, Any]:
        with self.db.read_conn() as conn:
            row = conn.execute("SELECT * FROM video_manifests WHERE id = ?", (manifest_id,)).fetchone()
            if not row:
                raise NotFoundError("manifest_not_found", f"VideoManifest '{manifest_id}' not found.")
            return {
                "id": row["id"],
                "project_id": row["project_id"],
                "schema_version": int(row["schema_version"]),
                "revision": int(row["revision"]),
                "script_revision_id": row["script_revision_id"],
                "manifest": json.loads(row["manifest_json"]),
                "sha256": row["sha256"],
                "created_at": row["created_at"],
            }

    def list_manifests(self, project_id: str) -> list[dict[str, Any]]:
        with self.db.read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM video_manifests WHERE project_id = ? ORDER BY revision DESC",
                (project_id,),
            ).fetchall()
            return [
                {
                    "id": r["id"],
                    "project_id": r["project_id"],
                    "schema_version": int(r["schema_version"]),
                    "revision": int(r["revision"]),
                    "script_revision_id": r["script_revision_id"],
                    "manifest": json.loads(r["manifest_json"]),
                    "sha256": r["sha256"],
                    "created_at": r["created_at"],
                }
                for r in rows
            ]

    def commit_render_artifact_and_qa(
        self,
        *,
        artifact_id: str,
        project_id: str,
        manifest_id: str,
        mp4_relative_path: str,
        render_hash: str,
        size_bytes: int,
        thumbnail_relative_path: str | None = None,
        thumbnail_sha256: str | None = None,
        thumbnail_size_bytes: int = 0,
        provenance: dict[str, Any],
        qa_passed: bool,
        technical_report: dict[str, Any],
        rights_report: dict[str, Any],
        content_report: dict[str, Any],
    ) -> dict[str, Any]:
        ast_id = new_id("ast")
        thumb_ast_id = new_id("thmb") if thumbnail_relative_path and thumbnail_sha256 else None
        qa_id = new_id("qar")
        now = utc_now_iso()
        qa_status = "passed" if qa_passed else "failed"

        with self.db.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO media_assets
                    (id, project_id, kind, relative_path, sha256, size_bytes, mime, provenance_json, rights_basis, created_at)
                VALUES (?, ?, 'video', ?, ?, ?, 'video/mp4', ?, 'muse_rendered_output', ?)
                """,
                (
                    ast_id,
                    project_id,
                    mp4_relative_path,
                    render_hash,
                    int(size_bytes),
                    json.dumps(provenance, ensure_ascii=False),
                    now,
                ),
            )
            if thumb_ast_id:
                conn.execute(
                    """
                    INSERT INTO media_assets
                        (id, project_id, kind, relative_path, sha256, size_bytes, mime, provenance_json, rights_basis, created_at)
                    VALUES (?, ?, 'image', ?, ?, ?, 'image/png', ?, 'muse_rendered_thumbnail', ?)
                    """,
                    (
                        thumb_ast_id,
                        project_id,
                        thumbnail_relative_path,
                        thumbnail_sha256,
                        int(thumbnail_size_bytes),
                        json.dumps({"artifact_id": artifact_id, "kind": "cover_frame"}, ensure_ascii=False),
                        now,
                    ),
                )
            conn.execute(
                """
                INSERT INTO render_artifacts
                    (id, project_id, manifest_id, asset_id, thumbnail_asset_id, render_hash, qa_status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (artifact_id, project_id, manifest_id, ast_id, thumb_ast_id, render_hash, qa_status, now),
            )
            conn.execute(
                """
                INSERT INTO qa_reports
                    (id, render_artifact_id, technical_json, content_json, rights_json, status, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    qa_id,
                    artifact_id,
                    json.dumps(technical_report, ensure_ascii=False),
                    json.dumps(content_report, ensure_ascii=False),
                    json.dumps(rights_report, ensure_ascii=False),
                    qa_status,
                    now,
                ),
            )
            conn.execute(
                "UPDATE video_projects SET status = 'final_review', updated_at = ? WHERE id = ?",
                (now, project_id),
            )
            conn.execute(
                """
                UPDATE approvals
                SET status = 'invalidated'
                WHERE project_id = ? AND kind = 'final' AND status = 'approved'
                """,
                (project_id,),
            )

        return self.get_render_artifact(artifact_id)

    def get_render_artifact(self, artifact_id: str) -> dict[str, Any]:
        with self.db.read_conn() as conn:
            row = conn.execute("SELECT * FROM render_artifacts WHERE id = ?", (artifact_id,)).fetchone()
            if not row:
                raise NotFoundError("artifact_not_found", f"Render artifact '{artifact_id}' not found.")
            return self._hydrate_artifact(conn, row)

    def list_render_artifacts(self, project_id: str) -> list[dict[str, Any]]:
        with self.db.read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM render_artifacts WHERE project_id = ? ORDER BY created_at DESC",
                (project_id,),
            ).fetchall()
            return [self._hydrate_artifact(conn, r) for r in rows]

    def get_latest_final_approval(self, project_id: str) -> dict[str, Any] | None:
        with self.db.read_conn() as conn:
            row = conn.execute(
                """
                SELECT id, render_artifact_id, render_hash, metadata_revision, status, note, actor_id, decided_at
                FROM approvals
                WHERE project_id = ? AND kind = 'final'
                ORDER BY rowid DESC LIMIT 1
                """,
                (project_id,),
            ).fetchone()
            if not row:
                return None
            return {
                "approval_id": row["id"],
                "render_artifact_id": row["render_artifact_id"],
                "render_hash": row["render_hash"],
                "metadata_revision": int(row["metadata_revision"]) if row["metadata_revision"] is not None else None,
                "status": row["status"],
                "note": row["note"],
                "actor_id": row["actor_id"],
                "decided_at": row["decided_at"],
            }

    def decide_final_approval(
        self,
        *,
        project_id: str,
        render_artifact_id: str,
        render_hash: str,
        metadata_revision: int,
        decision: ApprovalDecision,
        note: str,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        ap_id = new_id("fapr")
        now = utc_now_iso()
        target_status = "approved" if decision == "approve" else "rejected"

        with self.db.write_tx() as conn:
            proj = conn.execute(
                "SELECT id, metadata_revision FROM video_projects WHERE id = ?",
                (project_id,),
            ).fetchone()
            if not proj:
                raise NotFoundError("project_not_found", f"Project '{project_id}' not found.")
            if int(proj["metadata_revision"]) != int(metadata_revision):
                raise ConflictDomainError(
                    "stale_metadata_revision",
                    "Metadata revision changed concurrently before final approval was recorded.",
                )

            conn.execute(
                """
                UPDATE approvals
                SET status = 'invalidated'
                WHERE project_id = ? AND kind = 'final' AND status = 'approved'
                """,
                (project_id,),
            )
            conn.execute(
                """
                INSERT INTO approvals
                    (id, project_id, kind, render_artifact_id, metadata_revision, render_hash, status, note, actor_id, decided_at)
                VALUES (?, ?, 'final', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ap_id,
                    project_id,
                    render_artifact_id,
                    int(metadata_revision),
                    render_hash,
                    target_status,
                    note.strip(),
                    actor_id,
                    now,
                ),
            )
            conn.execute(
                "UPDATE video_projects SET status = ?, updated_at = ? WHERE id = ?",
                ("approved" if target_status == "approved" else "final_review", now, project_id),
            )
            self.audit.append_in_tx(
                conn,
                entity_type="approval",
                entity_id=ap_id,
                action="final_approved" if target_status == "approved" else "final_rejected",
                actor_id=actor_id,
                correlation_id=correlation_id,
                details={
                    "project_id": project_id,
                    "render_artifact_id": render_artifact_id,
                    "render_hash": render_hash,
                    "metadata_revision": int(metadata_revision),
                },
            )

        return {
            "approval_id": ap_id,
            "project_id": project_id,
            "kind": "final",
            "render_artifact_id": render_artifact_id,
            "render_hash": render_hash,
            "metadata_revision": int(metadata_revision),
            "status": target_status,
            "note": note.strip(),
            "actor_id": actor_id,
            "decided_at": now,
        }

    def _hydrate_artifact(self, conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
        qa_row = conn.execute(
            "SELECT * FROM qa_reports WHERE render_artifact_id = ?",
            (row["id"],),
        ).fetchone()
        ast_row = conn.execute(
            "SELECT relative_path, size_bytes, mime FROM media_assets WHERE id = ?",
            (row["asset_id"],),
        ).fetchone()
        rkeys = row.keys()
        thumb_id = row["thumbnail_asset_id"] if "thumbnail_asset_id" in rkeys else None
        thumb_row = (
            conn.execute("SELECT relative_path FROM media_assets WHERE id = ?", (thumb_id,)).fetchone()
            if thumb_id
            else None
        )
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "manifest_id": row["manifest_id"],
            "asset_id": row["asset_id"],
            "thumbnail_asset_id": thumb_id,
            "thumbnail_relative_path": thumb_row["relative_path"] if thumb_row else None,
            "thumbnail_url": (
                f"/api/v1/projects/{row['project_id']}/artifacts/{row['id']}/thumbnail"
                if thumb_row
                else None
            ),
            "relative_path": ast_row["relative_path"] if ast_row else None,
            "size_bytes": int(ast_row["size_bytes"]) if ast_row else 0,
            "mime": ast_row["mime"] if ast_row else "video/mp4",
            "render_hash": row["render_hash"],
            "qa_status": row["qa_status"],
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
            "stream_url": f"/api/v1/projects/{row['project_id']}/artifacts/{row['id']}/stream",
            "created_at": row["created_at"],
        }

    def list_global_assets(
        self,
        *,
        channel_id: str | None = None,
        project_id: str | None = None,
        kind: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        safe_limit = max(1, min(int(limit), 300))
        clauses: list[str] = []
        params: list[Any] = []
        if channel_id:
            clauses.append("p.channel_id = ?")
            params.append(channel_id)
        if project_id:
            clauses.append("a.project_id = ?")
            params.append(project_id)
        if kind:
            clauses.append("a.kind = ?")
            params.append(kind)
        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""

        with self.db.read_conn() as conn:
            rows = conn.execute(
                f"""
                SELECT a.*, p.channel_id, p.topic AS project_topic
                FROM media_assets a
                LEFT JOIN video_projects p ON p.id = a.project_id
                {where_sql}
                ORDER BY a.created_at DESC
                LIMIT ?
                """,
                (*params, safe_limit),
            ).fetchall()
            mf_blobs = [r["manifest_json"] for r in conn.execute("SELECT manifest_json FROM video_manifests").fetchall()]
            out: list[dict[str, Any]] = []
            for r in rows:
                aid = str(r["id"])
                ref_count = self._count_asset_references(conn, aid, mf_blobs)
                base = self._row_to_asset(r)
                base["channel_id"] = r["channel_id"]
                base["project_topic"] = r["project_topic"]
                base["ref_count"] = ref_count
                base["deletable"] = ref_count == 0
                out.append(base)
            return out

    def delete_unreferenced_asset(
        self,
        *,
        asset_id: str,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        with self.db.write_tx() as conn:
            row = conn.execute("SELECT * FROM media_assets WHERE id = ?", (asset_id,)).fetchone()
            if not row:
                raise NotFoundError("asset_not_found", f"Media asset '{asset_id}' not found.")
            mf_blobs = [r["manifest_json"] for r in conn.execute("SELECT manifest_json FROM video_manifests").fetchall()]
            refs = self._count_asset_references(conn, asset_id, mf_blobs)
            if refs > 0:
                raise ConflictDomainError(
                    "asset_in_use",
                    f"Cannot delete asset '{asset_id}' because it has {refs} active reference(s) in bindings/manifests/renders.",
                )
            conn.execute("DELETE FROM media_assets WHERE id = ?", (asset_id,))
            self.audit.append_in_tx(
                conn,
                entity_type="media_asset",
                entity_id=asset_id,
                action="media_asset_deleted",
                actor_id=actor_id,
                correlation_id=correlation_id,
                details={"relative_path": row["relative_path"], "size_bytes": int(row["size_bytes"])},
            )
            return self._row_to_asset(row)

    @staticmethod
    def _count_asset_references(conn: sqlite3.Connection, asset_id: str, manifest_blobs: list[str]) -> int:
        sb_cnt = int(
            conn.execute(
                "SELECT COUNT(*) FROM scene_media_bindings WHERE visual_asset_id = ? OR audio_asset_id = ?",
                (asset_id, asset_id),
            ).fetchone()[0]
        )
        bgm_cnt = int(
            conn.execute(
                "SELECT COUNT(*) FROM video_projects WHERE bgm_asset_id = ?",
                (asset_id,),
            ).fetchone()[0]
        )
        ra_cnt = int(
            conn.execute(
                "SELECT COUNT(*) FROM render_artifacts WHERE asset_id = ? OR thumbnail_asset_id = ?",
                (asset_id, asset_id),
            ).fetchone()[0]
        )
        ex_cnt = int(
            conn.execute(
                "SELECT COUNT(*) FROM channel_examples WHERE asset_id = ?",
                (asset_id,),
            ).fetchone()[0]
        )
        mf_cnt = sum(1 for blob in manifest_blobs if f'"{asset_id}"' in blob)
        return sb_cnt + bgm_cnt + ra_cnt + ex_cnt + mf_cnt

    @staticmethod
    def _row_to_asset(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "project_id": row["project_id"],
            "kind": row["kind"],
            "relative_path": row["relative_path"],
            "sha256": row["sha256"],
            "size_bytes": int(row["size_bytes"]),
            "mime": row["mime"],
            "rights_basis": row["rights_basis"],
            "provenance": json.loads(row["provenance_json"]),
            "created_at": row["created_at"],
        }
