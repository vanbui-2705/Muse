from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path
from typing import Any

from muse.application.workflow_loader import WorkflowPackLoader
from muse.domains.channels import ChannelSkillRulesV1
from muse.domains.common import ConflictDomainError, ValidationDomainError, new_id
from muse.domains.content import ApprovalDecision
from muse.domains.production import (
    TemplateId,
    VideoManifestV1,
    validate_final_approval_guard,
    validate_manifest_integrity,
    validate_script_approved_before_production,
)
from muse.domains.workflow import check_budget_preflight
from muse.infrastructure.db.production_repositories import ProductionRepository
from muse.infrastructure.db.project_repositories import ProjectsAndApprovalsRepository
from muse.infrastructure.db.repositories import ChannelsRepository, JobQueueRepository, SettingsRepository
from muse.infrastructure.media.ffmpeg_tools import FfprobeInspector
from muse.infrastructure.storage.managed_fs import ManagedFileStore


class ProductionUseCases:
    def __init__(
        self,
        *,
        production_repo: ProductionRepository,
        projects_repo: ProjectsAndApprovalsRepository,
        channels_repo: ChannelsRepository,
        queue_repo: JobQueueRepository,
        settings_repo: SettingsRepository,
        workflow_loader: WorkflowPackLoader,
        file_store: ManagedFileStore,
        ffprobe: FfprobeInspector,
        max_video_duration_ms: int = 90_000,
        default_max_attempts: int = 3,
    ) -> None:
        self.production_repo = production_repo
        self.projects_repo = projects_repo
        self.channels_repo = channels_repo
        self.queue_repo = queue_repo
        self.settings_repo = settings_repo
        self.workflow_loader = workflow_loader
        self.file_store = file_store
        self.ffprobe = ffprobe
        self.max_video_duration_ms = max_video_duration_ms
        self.default_max_attempts = default_max_attempts

    def upload_project_asset(
        self,
        *,
        project_id: str,
        filename: str,
        content_type: str,
        data: bytes,
        kind: str,
        rights_basis: str,
        source_note: str = "",
        bind_scene_sequence: int | None = None,
        actor_id: str = "local_operator",
        correlation_id: str = "system",
    ) -> dict[str, Any]:
        project = self.projects_repo.get_project(project_id)
        cleaned_rights = rights_basis.strip()
        if not cleaned_rights:
            raise ValidationDomainError("missing_rights_basis", "rights_basis is required for uploaded media.")

        # Sanitize filename strictly to safe extension
        ext_map = {
            "image/png": ".png",
            "image/jpeg": ".jpg",
            "image/webp": ".webp",
            "video/mp4": ".mp4",
            "audio/wav": ".wav",
            "audio/x-wav": ".wav",
            "audio/mpeg": ".mp3",
            "audio/mp4": ".m4a",
            "audio/aac": ".aac",
        }
        safe_ext = ext_map.get(content_type.lower(), Path(filename).suffix.lower() or ".bin")
        if not safe_ext.startswith(".") or len(safe_ext) > 6 or not safe_ext[1:].isalnum():
            safe_ext = ".bin"

        digest = hashlib.sha256(data).hexdigest()
        rel_target = f"assets/{project_id}/{kind}_{new_id('u')[-8:]}_{digest[:8]}{safe_ext}"
        stored = self.file_store.store_bytes_atomically(
            kind=kind,
            target_relative_path=rel_target,
            data=data,
            declared_mime=content_type,
        )

        duration_ms: int | None = None
        if kind in ("audio", "video"):
            abs_path = self.file_store.resolve_safe_relative(stored.relative_path)
            probe = self.ffprobe.inspect(abs_path)
            duration_ms = int(probe["duration_ms"])

        asset = self.production_repo.create_media_asset(
            project_id=project_id,
            kind=kind,
            relative_path=stored.relative_path,
            sha256=stored.sha256,
            size_bytes=stored.size_bytes,
            mime=stored.mime,
            rights_basis=cleaned_rights,
            provenance={
                "source": "operator_upload",
                "original_name": Path(filename).name[:120],
                "source_note": source_note.strip()[:400],
                "duration_ms": duration_ms,
            },
        )

        if bind_scene_sequence is not None and project["current_script_revision_id"]:
            self.production_repo.upsert_scene_binding(
                project_id=project_id,
                script_revision_id=project["current_script_revision_id"],
                sequence=int(bind_scene_sequence),
                visual_asset_id=asset["id"] if kind in ("image", "video") else None,
                audio_asset_id=asset["id"] if kind == "audio" else None,
                duration_ms=duration_ms if kind == "audio" else None,
                invalidate_final_approval=True,
                actor_id=actor_id,
                correlation_id=correlation_id,
            )

        return {**asset, "duration_ms": duration_ms}

    def set_project_bgm(
        self,
        *,
        project_id: str,
        bgm_asset_id: str | None,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        self.production_repo.set_project_bgm(
            project_id=project_id,
            bgm_asset_id=bgm_asset_id,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )
        return self.projects_repo.get_project(project_id)

    def enqueue_manifest_preparation(
        self,
        *,
        project_id: str,
        idempotency_key: str,
        template_id: TemplateId = "shorts_kenburns_clean_v1",
        regenerate_sequences: list[int] | None = None,
    ) -> dict[str, Any]:
        idem = idempotency_key.strip()
        if not idem:
            raise ValidationDomainError("missing_idempotency_key", "Idempotency-Key header is required.")

        project = self.projects_repo.get_project(project_id)
        validate_script_approved_before_production(
            current_script_revision_id=project["current_script_revision_id"],
            script_approval=project["script_approval"],
        )

        budget_policy, _ = self.settings_repo.get_budget_policy()
        spent_minor = self.queue_repo.sum_project_spent_minor(project_id)
        scenes_count = len(project["current_script_revision"]["script"]["scenes"])
        regen = sorted(set(regenerate_sequences or []))
        est_calls = len(regen) if regen else scenes_count
        check_budget_preflight(
            estimated_cost_minor=max(1, est_calls),
            spent_in_run_minor=0,
            spent_in_project_minor=spent_minor,
            policy=budget_policy,
        )

        wf04 = self.workflow_loader.load("wf-04-visual-and-voice-pack")
        bound_skill = self.channels_repo.get_skill_version(project["skill_version_id"])
        ChannelSkillRulesV1.model_validate(bound_skill["rules"])

        input_hash = hashlib.sha256(
            json.dumps(
                {
                    "project_id": project_id,
                    "script_revision_id": project["current_script_revision_id"],
                    "template_id": template_id,
                    "regenerate_sequences": regen,
                },
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()

        job, _ = self.queue_repo.enqueue_workflow_job(
            channel_id=project["channel_id"],
            project_id=project_id,
            kind="manifest_preparation",
            step_key="synthesize_assets_and_build_manifest",
            workflow_id=wf04.workflow_id,
            workflow_version=wf04.version,
            workflow_sha256=wf04.sha256,
            input_hash=input_hash,
            idempotency_key=f"manifest:{project_id}:{idem}",
            payload={
                "project_id": project_id,
                "script_revision_id": project["current_script_revision_id"],
                "template_id": template_id,
                "regenerate_sequences": regen,
            },
            max_attempts=self.default_max_attempts,
        )
        return {
            "job_id": job["id"],
            "run_id": job["run_id"],
            "status": job["status"],
            "status_url": f"/api/v1/jobs/{job['id']}",
        }

    def enqueue_render(
        self,
        *,
        project_id: str,
        manifest_id: str,
        idempotency_key: str,
    ) -> dict[str, Any]:
        idem = idempotency_key.strip()
        if not idem:
            raise ValidationDomainError("missing_idempotency_key", "Idempotency-Key header is required.")

        project = self.projects_repo.get_project(project_id)
        validate_script_approved_before_production(
            current_script_revision_id=project["current_script_revision_id"],
            script_approval=project["script_approval"],
        )

        mf_record = self.production_repo.get_manifest(manifest_id)
        if mf_record["project_id"] != project_id:
            raise ConflictDomainError("manifest_project_mismatch", "Manifest belongs to another project.")
        if mf_record["script_revision_id"] != project["current_script_revision_id"]:
            raise ConflictDomainError(
                "stale_manifest_script",
                "Manifest was built from an older script revision. Rebuild manifest first.",
            )

        manifest = VideoManifestV1.model_validate(mf_record["manifest"])
        needed_ids = [s.visual_asset_id for s in manifest.scenes] + [a.audio_asset_id for a in manifest.audio_cues]
        if manifest.bgm_cue is not None:
            needed_ids.append(manifest.bgm_cue.audio_asset_id)
        assets_map = self.production_repo.get_assets_map(needed_ids)
        validate_manifest_integrity(
            manifest,
            assets_by_id=assets_map,
            max_video_duration_ms=self.max_video_duration_ms,
        )

        wf05 = self.workflow_loader.load("wf-05-render-and-qa-gate")
        job, _ = self.queue_repo.enqueue_workflow_job(
            channel_id=project["channel_id"],
            project_id=project_id,
            kind="video_render",
            step_key="ffmpeg_render_and_ffprobe_qa",
            workflow_id=wf05.workflow_id,
            workflow_version=wf05.version,
            workflow_sha256=wf05.sha256,
            input_hash=mf_record["sha256"],
            idempotency_key=f"render:{project_id}:{idem}",
            payload={"project_id": project_id, "manifest_id": manifest_id},
            max_attempts=2,
        )
        return {
            "job_id": job["id"],
            "run_id": job["run_id"],
            "status": job["status"],
            "status_url": f"/api/v1/jobs/{job['id']}",
        }

    def decide_final_approval(
        self,
        *,
        project_id: str,
        render_artifact_id: str,
        render_hash: str,
        metadata_revision: int,
        decision: ApprovalDecision,
        qa_confirmed: bool,
        note: str,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        project = self.projects_repo.get_project(project_id)
        artifacts = self.production_repo.list_render_artifacts(project_id)
        latest_art = artifacts[0] if artifacts else None

        rights_ok = False
        if latest_art and latest_art["qa_report"]:
            rights_ok = bool(latest_art["qa_report"]["rights"].get("all_rights_verified"))

        validate_final_approval_guard(
            requested_artifact_id=render_artifact_id,
            latest_artifact=latest_art,
            requested_render_hash=render_hash,
            requested_metadata_revision=metadata_revision,
            current_metadata_revision=project["metadata_revision"],
            decision=decision,
            qa_confirmed=qa_confirmed,
            rights_passed=rights_ok,
        )

        return self.production_repo.decide_final_approval(
            project_id=project_id,
            render_artifact_id=render_artifact_id,
            render_hash=render_hash,
            metadata_revision=metadata_revision,
            decision=decision,
            note=note,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )

    def build_export_package(self, *, project_id: str, render_artifact_id: str) -> tuple[bytes, dict[str, Any]]:
        project = self.projects_repo.get_project(project_id)
        artifact = self.production_repo.get_render_artifact(render_artifact_id)
        if artifact["project_id"] != project_id:
            raise ConflictDomainError("artifact_project_mismatch", "Artifact does not belong to this project.")
        if artifact["qa_status"] != "passed":
            raise ConflictDomainError("qa_not_passed", "Cannot export render artifact that failed technical QA.")

        mp4_path = self.file_store.resolve_safe_relative(str(artifact["relative_path"]))
        mp4_bytes = mp4_path.read_bytes()

        mf = self.production_repo.get_manifest(artifact["manifest_id"])
        meta_export = {
            "project_id": project_id,
            "channel_id": project["channel_id"],
            "skill_version_id": project["skill_version_id"],
            "metadata_revision": project["metadata_revision"],
            "metadata": project["current_metadata"]["metadata"] if project["current_metadata"] else {},
            "render_artifact_id": render_artifact_id,
            "render_hash": artifact["render_hash"],
            "export_kind": "local_technical_gate_g2",
            "published_live": False,
        }
        prov_export = {
            "manifest_id": mf["id"],
            "manifest_sha256": mf["sha256"],
            "qa_report": artifact["qa_report"],
            "spent_minor": project["spent_minor"],
        }

        zip_buf = io.BytesIO()
        with zipfile.ZipFile(zip_buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("video.mp4", mp4_bytes)
            if artifact.get("thumbnail_relative_path"):
                thumb_path = self.file_store.resolve_safe_relative(str(artifact["thumbnail_relative_path"]))
                if thumb_path.exists():
                    zf.writestr("thumbnail.png", thumb_path.read_bytes())
            zf.writestr("metadata.json", json.dumps(meta_export, ensure_ascii=False, indent=2))
            zf.writestr("provenance.json", json.dumps(prov_export, ensure_ascii=False, indent=2))

        zip_bytes = zip_buf.getvalue()
        export_rel = f"assets/{project_id}/export_{render_artifact_id}.txt"
        self.file_store.store_bytes_atomically(
            kind="document",
            target_relative_path=export_rel,
            data=json.dumps(meta_export, ensure_ascii=False, indent=2).encode("utf-8"),
            declared_mime="application/json",
        )
        return zip_bytes, meta_export

    def delete_asset_safely(
        self,
        *,
        asset_id: str,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        deleted = self.production_repo.delete_unreferenced_asset(
            asset_id=asset_id,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )
        abs_path = self.file_store.resolve_safe_relative(str(deleted["relative_path"]))
        abs_path.unlink(missing_ok=True)
        return {"deleted_asset_id": asset_id, "freed_bytes": deleted["size_bytes"]}
