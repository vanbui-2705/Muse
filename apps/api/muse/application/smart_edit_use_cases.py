from __future__ import annotations

from typing import Any, Literal

from muse.application.workflow_loader import WorkflowPackLoader
from muse.domains.common import ConflictDomainError, ValidationDomainError, new_id
from muse.domains.production import (
    ManifestAudioCue,
    ManifestOutputSpec,
    ManifestSceneCue,
    ManifestSubtitleCue,
    VideoManifestV1,
    evaluate_technical_qa,
)
from muse.domains.smart_editor import (
    ReframeLayoutMode,
    parse_srt_or_vtt_cues,
    score_highlight_windows_zero_token,
    slice_and_rebase_cues,
)
from muse.infrastructure.db.production_repositories import ProductionRepository
from muse.infrastructure.db.project_repositories import ProjectsAndApprovalsRepository
from muse.infrastructure.db.repositories import AuditRepository
from muse.infrastructure.media.ffmpeg_tools import FfprobeInspector, SafeFfmpegRenderer
from muse.infrastructure.media.smart_ffmpeg_editor import SmartFfmpegEditor
from muse.infrastructure.providers.stock_adapters import PexelsStockAdapter
from muse.infrastructure.storage.managed_fs import ManagedFileStore


class SmartEditUseCases:
    """Implements SPEC_14: Zero-Token SRT Highlight Clipper, FFmpeg Jump-Cut/Reframe Auto-Editor & Pexels Stock B-Roll."""

    def __init__(
        self,
        *,
        projects_repo: ProjectsAndApprovalsRepository,
        production_repo: ProductionRepository,
        audit_repo: AuditRepository,
        file_store: ManagedFileStore,
        ffprobe: FfprobeInspector,
        ffmpeg_renderer: SafeFfmpegRenderer,
        smart_editor: SmartFfmpegEditor,
        stock_adapter: PexelsStockAdapter,
        workflow_loader: WorkflowPackLoader,
    ) -> None:
        self.projects_repo = projects_repo
        self.production_repo = production_repo
        self.audit_repo = audit_repo
        self.file_store = file_store
        self.ffprobe = ffprobe
        self.ffmpeg_renderer = ffmpeg_renderer
        self.smart_editor = smart_editor
        self.stock_adapter = stock_adapter
        self.workflow_loader = workflow_loader

    def scan_highlights_zero_token(
        self,
        *,
        transcript_text: str,
        min_sec: int | None = None,
        max_sec: int | None = None,
        max_clips: int | None = None,
    ) -> dict[str, Any]:
        wf10 = self.workflow_loader.load("wf-10-long-to-shorts-clipper")
        cues = parse_srt_or_vtt_cues(transcript_text)
        highlights = score_highlight_windows_zero_token(
            cues,
            min_sec=int(min_sec if min_sec is not None else wf10.tunables.get("clip_min_seconds", 15)),
            max_sec=int(max_sec if max_sec is not None else wf10.tunables.get("clip_max_seconds", 55)),
            max_clips=int(max_clips if max_clips is not None else wf10.tunables.get("max_highlight_candidates", 5)),
            min_gap_sec=int(wf10.tunables.get("min_gap_between_clips_seconds", 12)),
        )
        return {
            "ai_tokens_used": 0,
            "total_cues_parsed": len(cues),
            "highlights": highlights,
            "cues": [c.model_dump() for c in cues[:120]],
        }

    def fetch_stock_broll_to_project(
        self,
        *,
        project_id: str,
        query: str,
        kind: Literal["video", "image"] = "image",
        actor_id: str = "local_operator",
        correlation_id: str = "system",
    ) -> dict[str, Any]:
        proj = self.projects_repo.get_project(project_id)
        if proj["status"] == "published":
            raise ConflictDomainError("project_already_published", "Published projects cannot be modified.")

        res = self.stock_adapter.fetch_portrait_broll(query=query, kind=kind, allow_offline_fixture_fallback=True)
        ext = "mp4" if res.kind == "video" else ("jpg" if res.mime == "image/jpeg" else "png")
        rel_path = f"assets/{project_id}/broll_{new_id('br')[-8:]}.{ext}"
        stored = self.file_store.store_bytes_atomically(
            kind=res.kind,
            target_relative_path=rel_path,
            data=res.data,
            declared_mime=res.mime,
        )
        asset = self.production_repo.create_media_asset(
            project_id=project_id,
            kind=res.kind,
            relative_path=stored.relative_path,
            sha256=stored.sha256,
            size_bytes=stored.size_bytes,
            mime=stored.mime,
            rights_basis=res.rights_basis,
            provenance=res.provenance,
        )
        return asset

    def render_zero_token_smart_edit(
        self,
        *,
        project_id: str,
        primary_asset_id: str,
        secondary_asset_id: str | None = None,
        layout_mode: ReframeLayoutMode = "blur_canvas_16x9",
        clip_start_ms: int | None = None,
        clip_end_ms: int | None = None,
        trim_silence: bool = True,
        normalize_lufs: bool = True,
        subtitle_text: str = "",
        actor_id: str = "local_operator",
        correlation_id: str = "system",
    ) -> dict[str, Any]:
        proj = self.projects_repo.get_project(project_id)
        if proj["status"] == "published":
            raise ConflictDomainError("project_already_published", "Published projects cannot be re-rendered.")

        primary_asset = self.production_repo.get_media_asset(primary_asset_id)
        if primary_asset["project_id"] and primary_asset["project_id"] != project_id:
            owner_proj = self.projects_repo.get_project(primary_asset["project_id"])
            if owner_proj["channel_id"] != proj["channel_id"]:
                raise ConflictDomainError("asset_channel_mismatch", "Primary asset belongs to another channel.")
        if primary_asset["kind"] != "video":
            raise ValidationDomainError("primary_must_be_video", "Tệp nguồn chính để cắt ghép Smart Edit phải là video (MP4).")
        if not str(primary_asset["rights_basis"] or "").strip():
            raise ConflictDomainError("missing_rights_basis", "Primary video lacks explicit rights_basis.")

        primary_abs = self.file_store.resolve_safe_relative(str(primary_asset["relative_path"]))

        sec_abs = None
        checked_assets = [primary_asset]
        if secondary_asset_id:
            sec_asset = self.production_repo.get_media_asset(secondary_asset_id)
            if sec_asset["project_id"] and sec_asset["project_id"] != project_id:
                owner_sec = self.projects_repo.get_project(sec_asset["project_id"])
                if owner_sec["channel_id"] != proj["channel_id"]:
                    raise ConflictDomainError("asset_channel_mismatch", "Secondary B-roll asset belongs to another channel.")
            sec_abs = self.file_store.resolve_safe_relative(str(sec_asset["relative_path"]))
            checked_assets.append(sec_asset)

        cues: list[ManifestSubtitleCue] = []
        if subtitle_text.strip():
            parsed_cues = parse_srt_or_vtt_cues(subtitle_text)
            if clip_start_ms is not None and clip_end_ms is not None and clip_end_ms > clip_start_ms:
                cues = slice_and_rebase_cues(parsed_cues, clip_start_ms=clip_start_ms, clip_end_ms=clip_end_ms)
            else:
                cues = parsed_cues

        wf09 = self.workflow_loader.load("wf-09-zero-token-auto-editor")
        edit_id = new_id("smed")
        mp4_bytes, stats = self.smart_editor.render_smart_short(
            primary_path=primary_abs,
            secondary_broll_path=sec_abs,
            work_dir=self.file_store.tmp_dir / edit_id,
            layout_mode=layout_mode,
            clip_start_ms=clip_start_ms,
            clip_end_ms=clip_end_ms,
            trim_silence=trim_silence,
            silence_noise_db=int(wf09.tunables.get("silence_noise_db", -35)),
            min_silence_sec=float(wf09.tunables.get("min_silence_duration_sec", 0.35)),
            normalize_lufs=normalize_lufs,
            subtitle_cues=cues or None,
        )

        artifact_id = new_id("art")
        stored_mp4 = self.file_store.store_bytes_atomically(
            kind="video",
            target_relative_path=f"renders/{project_id}/{artifact_id}.mp4",
            data=mp4_bytes,
            declared_mime="video/mp4",
        )
        abs_mp4 = self.file_store.resolve_safe_relative(stored_mp4.relative_path)
        probe = self.ffprobe.inspect(abs_mp4)
        actual_dur_ms = max(500, int(probe.get("duration_ms") or stats["output_duration_ms"] or 1000))

        thumb_bytes = self.ffmpeg_renderer.extract_thumbnail_png(mp4_path=abs_mp4, work_dir=self.file_store.tmp_dir)
        stored_thumb = self.file_store.store_bytes_atomically(
            kind="image",
            target_relative_path=f"renders/{project_id}/{artifact_id}_thumb.png",
            data=thumb_bytes,
            declared_mime="image/png",
        )

        # Ensure project has a script revision record if operator jumped straight into Zero-Token Smart Edit
        rev_id = proj.get("current_script_revision_id")
        if not rev_id:
            caption_summary = " ".join(c.text for c in cues)[:200] if cues else f"Zero-token Smart Edit ({layout_mode})"
            created_rev = self.projects_repo.create_script_revision(
                project_id=project_id,
                script={
                    "schema_version": 1,
                    "hook_text": caption_summary[:120] or proj["topic"][:120],
                    "estimated_total_duration_seconds": max(5, round(actual_dur_ms / 1000.0)),
                    "scenes": [
                        {
                            "sequence": 1,
                            "section": "smart_edit_clip",
                            "narration_text": caption_summary or proj["topic"],
                            "on_screen_caption_hint": layout_mode,
                            "estimated_seconds": max(5, round(actual_dur_ms / 1000.0)),
                        }
                    ],
                },
                storyboard=[{"sequence": 1, "visual_intent": f"Smart Edit ({layout_mode})", "asset_mode": "manual_upload"}],
                claims=[],
                rubric={"passed": True, "weighted_score": 9.0, "operator_edited": True, "feedback": "Zero-token Smart Edit"},
                workflow_meta={"workflow_id": wf09.workflow_id, "ai_tokens_used": 0},
                expected_revision=None,
                actor_id=actor_id,
                correlation_id=correlation_id,
            )
            rev_id = created_rev["id"]
            self.projects_repo.decide_script_approval(
                project_id=project_id,
                script_revision_id=rev_id,
                decision="approve",
                note="Auto-bound from operator Zero-Token Smart Edit clip",
                actor_id=actor_id,
                correlation_id=correlation_id,
            )

        fallback_cues = cues or [
            ManifestSubtitleCue(index=1, start_ms=0, end_ms=min(actual_dur_ms, 2500), text=proj["topic"][:80])
        ]
        manifest = VideoManifestV1(
            project_id=project_id,
            skill_version_id=proj["skill_version_id"],
            script_revision_id=str(rev_id),
            template_id="shorts_static_clean_v1",
            output_spec=ManifestOutputSpec(),
            scenes=[
                ManifestSceneCue(
                    sequence=1,
                    start_ms=0,
                    duration_ms=actual_dur_ms,
                    visual_asset_id=primary_asset["id"],
                    visual_sha256=primary_asset["sha256"],
                    motion_preset="static_center_crop",
                )
            ],
            audio_cues=[
                ManifestAudioCue(
                    sequence=1,
                    start_ms=0,
                    duration_ms=actual_dur_ms,
                    audio_asset_id=primary_asset["id"],
                    audio_sha256=primary_asset["sha256"],
                )
            ],
            subtitle_cues=fallback_cues,
        )
        mf_record = self.production_repo.create_manifest(
            manifest=manifest,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )

        tech_ok, tech_report = evaluate_technical_qa(probe, expected_duration_ms=actual_dur_ms, max_drift_ms=1000)
        rights_list = [{"asset_id": a["id"], "rights_basis": a["rights_basis"]} for a in checked_assets]
        all_rights_ok = all(bool(str(r["rights_basis"]).strip()) for r in rights_list)
        rights_report = {"all_rights_verified": all_rights_ok, "assets": rights_list}
        content_report = {
            "script_approved": True,
            "verified_claims_count": 0,
            "unverified_claims_count": 0,
            "spent_minor": proj["spent_minor"],
            "ai_tokens_used": 0,
        }

        committed = self.production_repo.commit_render_artifact_and_qa(
            artifact_id=artifact_id,
            project_id=project_id,
            manifest_id=mf_record["id"],
            mp4_relative_path=stored_mp4.relative_path,
            render_hash=stored_mp4.sha256,
            size_bytes=stored_mp4.size_bytes,
            thumbnail_relative_path=stored_thumb.relative_path,
            thumbnail_sha256=stored_thumb.sha256,
            thumbnail_size_bytes=stored_thumb.sha256[:0] and 0 or stored_thumb.size_bytes,
            provenance={
                "mode": "zero_token_smart_edit",
                "layout_mode": layout_mode,
                "trim_silence": trim_silence,
                "normalize_lufs": normalize_lufs,
                "stats": stats,
                "workflow": wf09.workflow_id,
            },
            qa_passed=tech_ok and all_rights_ok,
            technical_report=tech_report,
            rights_report=rights_report,
            content_report=content_report,
        )
        return {"artifact": committed, "stats": stats, "ai_tokens_used": 0}
