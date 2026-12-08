from __future__ import annotations

import hashlib
import logging
import threading
from typing import Any

from muse.application.notification_service import NotificationService
from muse.application.publishing_use_cases import PublishingUseCases
from muse.application.workflow_loader import WorkflowPackLoader
from muse.domains.channels import ChannelSkillEvidence, ChannelSkillRulesV1, enforce_dna_observation_rules
from muse.domains.common import DomainError, ProviderCallError, new_id
from muse.domains.content import validate_script_bundle_against_skill
from muse.domains.production import (
    ManifestAudioCue,
    ManifestBgmCue,
    ManifestOutputSpec,
    ManifestSceneCue,
    ManifestSubtitleCue,
    VideoManifestV1,
    build_VisualPrompt_9_16,
    chunk_subtitles_for_scene,
    evaluate_technical_qa,
    normalize_tts_vietnamese,
    validate_manifest_integrity,
    validate_script_approved_before_production,
)
from muse.domains.workflow import check_budget_preflight, compute_backoff_seconds, should_retry_provider_error
from muse.infrastructure.db.production_repositories import ProductionRepository
from muse.infrastructure.db.project_repositories import ProjectsAndApprovalsRepository
from muse.infrastructure.db.publishing_repositories import PublishingRepository
from muse.infrastructure.db.repositories import ChannelsRepository, JobQueueRepository, SettingsRepository
from muse.infrastructure.media.ffmpeg_tools import FfprobeInspector, SafeFfmpegRenderer
from muse.infrastructure.providers.llm_adapters import ChannelAnalysisLlmPort
from muse.infrastructure.providers.media_adapters import FakeMediaSynthesisAdapter, MediaSynthesisPort
from muse.infrastructure.providers.youtube_adapters import FakeYouTubePublishAdapter, YouTubePublishPort
from muse.infrastructure.storage.managed_fs import ManagedFileStore

logger = logging.getLogger("muse.worker")


class WorkerEngine:
    """Executes SQLite-backed durable jobs with atomic claims, lease heartbeats, cancellation, and fenced commits."""

    def __init__(
        self,
        *,
        worker_id: str | None = None,
        queue_repo: JobQueueRepository,
        channels_repo: ChannelsRepository,
        projects_repo: ProjectsAndApprovalsRepository | None = None,
        production_repo: ProductionRepository | None = None,
        publishing_repo: PublishingRepository | None = None,
        publishing_uc: PublishingUseCases | None = None,
        settings_repo: SettingsRepository,
        workflow_loader: WorkflowPackLoader,
        llm_adapter: ChannelAnalysisLlmPort,
        media_adapter: MediaSynthesisPort | None = None,
        youtube_adapter: YouTubePublishPort | None = None,
        ffprobe: FfprobeInspector | None = None,
        ffmpeg_renderer: SafeFfmpegRenderer | None = None,
        file_store: ManagedFileStore,
        notification_service: NotificationService | None = None,
        max_video_duration_ms: int = 90_000,
        lease_seconds: int = 60,
        heartbeat_seconds: int = 15,
        poll_interval_ms: int = 500,
    ) -> None:
        self.worker_id = worker_id or new_id("wrk")
        self.queue_repo = queue_repo
        self.channels_repo = channels_repo
        self.projects_repo = projects_repo
        self.production_repo = production_repo
        self.publishing_repo = publishing_repo
        self.publishing_uc = publishing_uc
        self.settings_repo = settings_repo
        self.workflow_loader = workflow_loader
        self.llm_adapter = llm_adapter
        self.media_adapter = media_adapter or FakeMediaSynthesisAdapter()
        self.youtube_adapter = youtube_adapter or FakeYouTubePublishAdapter()
        self.ffprobe = ffprobe or FfprobeInspector()
        self.ffmpeg_renderer = ffmpeg_renderer or SafeFfmpegRenderer()
        self.file_store = file_store
        self.notification_service = notification_service
        self.max_video_duration_ms = max_video_duration_ms
        self.lease_seconds = lease_seconds
        self.heartbeat_seconds = heartbeat_seconds
        self.poll_interval_ms = poll_interval_ms

    def startup_recovery(self) -> dict[str, int]:
        """Cleans orphan temporary files and marks lease-exhausted jobs failed on startup."""
        expired_failed = self.queue_repo.expire_exhausted_leases()
        removed_temps = self.file_store.cleanup_orphan_temps()
        logger.info(
            "Worker startup recovery completed",
            extra={"status": "ready"},
        )
        return {"expired_failed": expired_failed, "removed_temps": removed_temps}

    def run_once(self) -> dict[str, Any] | None:
        """Claims and executes at most one eligible job synchronously. Returns final job dict or None."""
        job = self.queue_repo.claim_next_job(worker_id=self.worker_id, lease_seconds=self.lease_seconds)
        if not job:
            return None

        job_id = job["id"]
        stop_hb = threading.Event()

        def _heartbeat_loop() -> None:
            while not stop_hb.wait(timeout=max(self.heartbeat_seconds, 1)):
                if not self.queue_repo.renew_lease(
                    job_id=job_id,
                    worker_id=self.worker_id,
                    lease_seconds=self.lease_seconds,
                ):
                    break

        hb_thread = threading.Thread(target=_heartbeat_loop, daemon=True)
        hb_thread.start()

        try:
            kind = job["kind"]
            if kind == "channel_analysis":
                output_refs = self._execute_channel_analysis(job)
            elif kind == "script_generation":
                output_refs = self._execute_script_generation(job)
            elif kind == "manifest_preparation":
                output_refs = self._execute_manifest_preparation(job)
            elif kind == "video_render":
                output_refs = self._execute_video_render(job)
            elif kind == "youtube_publish":
                output_refs = self._execute_youtube_publish(job)
            elif kind == "youtube_reconcile":
                output_refs = self._execute_youtube_reconcile(job)
            else:
                raise DomainError("unsupported_job_kind", f"Unknown job kind: {kind}", retryable=False)

            committed = self.queue_repo.complete_job_fenced(
                job_id=job_id,
                worker_id=self.worker_id,
                output_refs=output_refs,
            )
            if not committed:
                logger.warning(
                    "Discarded job output because lease was lost or job was cancelled",
                    extra={"job_id": job_id, "status": "discarded"},
                )
        except ProviderCallError as exc:
            retry = should_retry_provider_error(exc.error_code, job["attempt"], job["max_attempts"])
            delay = (
                compute_backoff_seconds(job["attempt"], retry_after_seconds=exc.retry_after_seconds)
                if retry
                else None
            )
            self.queue_repo.fail_or_retry_job_fenced(
                job_id=job_id,
                worker_id=self.worker_id,
                error_code=exc.error_code,
                error_message=exc.message,
                retry_delay_seconds=delay,
            )
        except DomainError as exc:
            delay = compute_backoff_seconds(job["attempt"]) if (exc.retryable and job["attempt"] < job["max_attempts"]) else None
            self.queue_repo.fail_or_retry_job_fenced(
                job_id=job_id,
                worker_id=self.worker_id,
                error_code=exc.code,
                error_message=exc.message,
                retry_delay_seconds=delay,
            )
        except Exception as exc:
            logger.exception("Unexpected error during job execution", extra={"job_id": job_id})
            delay = compute_backoff_seconds(job["attempt"]) if job["attempt"] < job["max_attempts"] else None
            self.queue_repo.fail_or_retry_job_fenced(
                job_id=job_id,
                worker_id=self.worker_id,
                error_code="internal_worker_error",
                error_message=str(exc),
                retry_delay_seconds=delay,
            )
        finally:
            stop_hb.set()
            hb_thread.join(timeout=2.0)

        final_job = self.queue_repo.get_job(job_id)
        if self.notification_service is not None:
            proj_entity = str(job["payload"].get("project_id") or job_id)
            if final_job["status"] == "succeeded":
                if job["kind"] == "script_generation":
                    self.notification_service.notify_milestone_safe(
                        event_kind="script_review_ready",
                        entity_id=proj_entity,
                        summary="Kịch bản Shorts đã sinh xong, sẵn sàng duyệt Script Approval (G1).",
                    )
                elif job["kind"] == "video_render":
                    self.notification_service.notify_milestone_safe(
                        event_kind="final_review_ready",
                        entity_id=proj_entity,
                        summary="Video 9:16 đã render xong kèm Thumbnail, sẵn sàng duyệt Final Approval (G2).",
                    )
                elif job["kind"] in ("youtube_publish", "youtube_reconcile"):
                    refs = final_job.get("output_refs") or []
                    if any(r.get("status") == "published" for r in refs):
                        self.notification_service.notify_milestone_safe(
                            event_kind="publish_completed",
                            entity_id=proj_entity,
                            summary="Video đã xuất bản thành công lên kênh YouTube sở hữu.",
                        )
            elif final_job["status"] == "failed":
                if final_job.get("error_code") == "publish_unknown":
                    self.notification_service.notify_milestone_safe(
                        event_kind="publish_unknown_alert",
                        entity_id=proj_entity,
                        summary="CẢNH BÁO: Tải lên YouTube bị gián đoạn giữa chừng (publish_unknown). Cần Reconcile trước khi thử lại!",
                    )
                else:
                    self.notification_service.notify_milestone_safe(
                        event_kind="job_failed",
                        entity_id=job_id,
                        summary=f"Tác vụ nền '{job['kind']}' thất bại ({final_job.get('error_code')}).",
                    )

        return final_job

    def _execute_channel_analysis(self, job: dict[str, Any]) -> list[dict[str, Any]]:
        job_id = job["id"]
        run_id = job["run_id"]
        payload = job["payload"]
        channel_id = str(payload["channel_id"])
        model_id = str(payload.get("model_id") or "muse-spark-1.3")

        channel = self.channels_repo.get_channel(channel_id)
        examples = self.channels_repo.list_examples(channel_id)
        if not examples:
            raise DomainError("no_examples", "Channel has no authorized examples to analyze.", retryable=False)

        budget_policy, _ = self.settings_repo.get_budget_policy()
        check_budget_preflight(
            estimated_cost_minor=2,
            spent_in_run_minor=0,
            policy=budget_policy,
        )

        if not self.queue_repo.renew_lease(
            job_id=job_id, worker_id=self.worker_id, lease_seconds=self.lease_seconds, progress=20
        ):
            return []

        wf01 = self.workflow_loader.load("wf-01-channel-dna-extractor")
        wf02 = self.workflow_loader.load("wf-02-channel-skill-synthesizer")

        raw_dna, usage_1 = self.llm_adapter.extract_dna(
            channel_name=channel["name"],
            channel_profile=channel["profile"],
            examples=examples,
            model_id=model_id,
            tunables=wf01.tunables,
        )
        self.queue_repo.record_provider_usage(
            provider_call_id=usage_1.provider_call_id,
            job_id=job_id,
            provider=usage_1.provider,
            model=usage_1.model,
            unit="tokens",
            quantity=str(usage_1.input_tokens + usage_1.output_tokens),
            cost_minor=usage_1.estimated_cost_minor,
            currency=usage_1.currency,
            cost_kind="estimated",
        )

        validated_dna = enforce_dna_observation_rules(
            raw_dna,
            valid_example_ids={ex["id"] for ex in examples},
            min_examples_for_high_confidence=int(wf01.tunables.get("min_examples_for_high_confidence", 5)),
        )

        if not self.queue_repo.renew_lease(
            job_id=job_id, worker_id=self.worker_id, lease_seconds=self.lease_seconds, progress=60
        ):
            return []

        check_budget_preflight(
            estimated_cost_minor=1,
            spent_in_run_minor=usage_1.estimated_cost_minor,
            policy=budget_policy,
        )

        skill_rules, usage_2 = self.llm_adapter.synthesize_skill(
            channel_name=channel["name"],
            channel_profile=channel["profile"],
            dna=validated_dna,
            model_id=model_id,
            tunables=wf02.tunables,
        )
        self.queue_repo.record_provider_usage(
            provider_call_id=usage_2.provider_call_id,
            job_id=job_id,
            provider=usage_2.provider,
            model=usage_2.model,
            unit="tokens",
            quantity=str(usage_2.input_tokens + usage_2.output_tokens),
            cost_minor=usage_2.estimated_cost_minor,
            currency=usage_2.currency,
            cost_kind="estimated",
        )

        if not self.queue_repo.has_valid_lease(job_id=job_id, worker_id=self.worker_id):
            return []

        observation_ids = self.channels_repo.save_observations(
            channel_id=channel_id,
            run_id=run_id,
            observed_items=[item.model_dump() for item in validated_dna.observed_patterns],
            inferred_items=[hyp.model_dump() for hyp in validated_dna.inferred_hypotheses],
        )

        evidence = ChannelSkillEvidence(
            observation_ids=observation_ids,
            example_ids=[ex["id"] for ex in examples],
            operator_authored=False,
            notes=f"Generated via {wf01.workflow_id}@{wf01.version} + {wf02.workflow_id}@{wf02.version}",
        )
        draft_skill = self.channels_repo.create_skill_draft(
            channel_id=channel_id,
            rules=skill_rules.model_dump(),
            evidence=evidence.model_dump(),
            workflow_meta={
                "wf01_version": wf01.version,
                "wf01_sha256": wf01.sha256,
                "wf02_version": wf02.version,
                "wf02_sha256": wf02.sha256,
                "model_id": model_id,
            },
        )

        return [
            {"kind": "channel_observations_run", "run_id": run_id, "count": len(observation_ids)},
            {
                "kind": "channel_skill_draft",
                "skill_version_id": draft_skill["id"],
                "version": draft_skill["version"],
            },
        ]

    def _execute_script_generation(self, job: dict[str, Any]) -> list[dict[str, Any]]:
        if self.projects_repo is None:
            raise DomainError("missing_projects_repo", "Projects repository is not wired.", retryable=False)

        job_id = job["id"]
        payload = job["payload"]
        project_id = str(payload["project_id"])
        guidance_note = str(payload.get("guidance_note") or "")
        model_id = str(payload.get("model_id") or "muse-spark-1.3")

        project = self.projects_repo.get_project(project_id)
        bound_skill = self.channels_repo.get_skill_version(project["skill_version_id"])
        skill_rules = ChannelSkillRulesV1.model_validate(bound_skill["rules"])

        budget_policy, _ = self.settings_repo.get_budget_policy()
        spent_in_project = self.queue_repo.sum_project_spent_minor(project_id)
        check_budget_preflight(
            estimated_cost_minor=1,
            spent_in_run_minor=0,
            spent_in_project_minor=spent_in_project,
            policy=budget_policy,
        )

        if not self.queue_repo.renew_lease(
            job_id=job_id, worker_id=self.worker_id, lease_seconds=self.lease_seconds, progress=30
        ):
            return []

        wf03 = self.workflow_loader.load("wf-03-shorts-script-and-storyboard")
        bundle, usage = self.llm_adapter.generate_script_bundle(
            topic=project["topic"],
            reference_notes=project["reference_notes"],
            guidance_note=guidance_note,
            skill_rules=skill_rules,
            model_id=model_id,
            tunables=wf03.tunables,
        )
        self.queue_repo.record_provider_usage(
            provider_call_id=usage.provider_call_id,
            job_id=job_id,
            provider=usage.provider,
            model=usage.model,
            unit="tokens",
            quantity=str(usage.input_tokens + usage.output_tokens),
            cost_minor=usage.estimated_cost_minor,
            currency=usage.currency,
            cost_kind="estimated",
        )

        validate_script_bundle_against_skill(
            script=bundle.script,
            storyboard=bundle.storyboard,
            claims=bundle.claims,
            skill_rules=skill_rules,
        )

        if not self.queue_repo.has_valid_lease(job_id=job_id, worker_id=self.worker_id):
            return []

        created_rev = self.projects_repo.create_script_revision(
            project_id=project_id,
            script=bundle.script.model_dump(),
            storyboard=[sb.model_dump() for sb in bundle.storyboard],
            claims=[cl.model_dump() for cl in bundle.claims],
            rubric=bundle.rubric.model_dump(),
            workflow_meta={
                "workflow_id": wf03.workflow_id,
                "workflow_version": wf03.version,
                "workflow_sha256": wf03.sha256,
                "skill_version_id": bound_skill["id"],
                "skill_version": bound_skill["version"],
                "model_id": model_id,
            },
            expected_revision=None,
            actor_id="worker",
            correlation_id=job_id,
        )

        if int(project["metadata_revision"]) == 1:
            self.projects_repo.create_metadata_revision(
                project_id=project_id,
                metadata=bundle.metadata_draft,
                expected_revision=1,
                actor_id="worker",
                correlation_id=job_id,
            )

        return [
            {
                "kind": "script_revision",
                "script_revision_id": created_rev["id"],
                "revision": created_rev["revision"],
            }
        ]

    def _execute_manifest_preparation(self, job: dict[str, Any]) -> list[dict[str, Any]]:
        if self.projects_repo is None or self.production_repo is None:
            raise DomainError("missing_production_repo", "Production repositories are not wired.", retryable=False)

        job_id = job["id"]
        payload = job["payload"]
        project_id = str(payload["project_id"])
        script_revision_id = str(payload["script_revision_id"])
        template_id = str(payload.get("template_id") or "shorts_kenburns_clean_v1")
        regen_set = {int(x) for x in (payload.get("regenerate_sequences") or [])}

        project = self.projects_repo.get_project(project_id)
        validate_script_approved_before_production(
            current_script_revision_id=project["current_script_revision_id"],
            script_approval=project["script_approval"],
        )
        if project["current_script_revision_id"] != script_revision_id or not project["current_script_revision"]:
            raise DomainError("stale_script_revision", "Script revision changed before manifest preparation.", retryable=False)

        bound_skill = self.channels_repo.get_skill_version(project["skill_version_id"])
        skill_rules = ChannelSkillRulesV1.model_validate(bound_skill["rules"])
        wf04 = self.workflow_loader.load("wf-04-visual-and-voice-pack")

        style_prefix = str(wf04.tunables.get("default_visual_style_prefix") or "Clean vertical Shorts illustration")
        neg_constraints = str(wf04.tunables.get("negative_visual_constraints") or "no watermark, no text")
        max_sub_words = int(wf04.tunables.get("subtitle_max_words_per_cue", 6))
        max_sub_chars = int(wf04.tunables.get("subtitle_max_chars_per_cue", 28))

        scenes = project["current_script_revision"]["script"]["scenes"]
        storyboards = {int(sb["sequence"]): sb for sb in project["current_script_revision"]["storyboard"]}
        existing_bindings = self.production_repo.get_scene_bindings(project_id, script_revision_id)

        spent_in_run = 0
        budget_policy, _ = self.settings_repo.get_budget_policy()

        for idx, sc in enumerate(scenes, start=1):
            seq = int(sc["sequence"])
            if not self.queue_repo.renew_lease(
                job_id=job_id,
                worker_id=self.worker_id,
                lease_seconds=self.lease_seconds,
                progress=min(85, round((idx / max(len(scenes), 1)) * 80)),
            ):
                return []

            eb = existing_bindings.get(seq)
            v_asset_id = eb["visual_asset_id"] if eb else None
            a_asset_id = eb["audio_asset_id"] if eb else None
            dur_ms = eb["duration_ms"] if eb else None

            if not v_asset_id or (seq in regen_set):
                check_budget_preflight(
                    estimated_cost_minor=1,
                    spent_in_run_minor=spent_in_run,
                    spent_in_project_minor=self.queue_repo.sum_project_spent_minor(project_id),
                    policy=budget_policy,
                )
                sb_item = storyboards.get(seq, {})
                prompt = build_VisualPrompt_9_16(
                    style_prefix,
                    str(sb_item.get("visual_intent") or sc.get("visual_note") or project["topic"]),
                    neg_constraints,
                )
                img_bytes, img_mime, usage_v = self.media_adapter.generate_scene_image(
                    scene_sequence=seq,
                    prompt=prompt,
                )
                spent_in_run += usage_v.estimated_cost_minor
                self.queue_repo.record_provider_usage(
                    provider_call_id=usage_v.provider_call_id,
                    job_id=job_id,
                    provider=usage_v.provider,
                    model=usage_v.model,
                    unit="images",
                    quantity="1",
                    cost_minor=usage_v.estimated_cost_minor,
                    currency=usage_v.currency,
                    cost_kind="estimated",
                )
                img_sha = hashlib.sha256(img_bytes).hexdigest()
                stored_img = self.file_store.store_bytes_atomically(
                    kind="image",
                    target_relative_path=f"assets/{project_id}/scene_{seq:02d}_{new_id('v')[-8:]}_{img_sha[:8]}.png",
                    data=img_bytes,
                    declared_mime=img_mime,
                )
                v_asset = self.production_repo.create_media_asset(
                    project_id=project_id,
                    kind="image",
                    relative_path=stored_img.relative_path,
                    sha256=stored_img.sha256,
                    size_bytes=stored_img.size_bytes,
                    mime=stored_img.mime,
                    rights_basis="ai_generated_muse_image",
                    provenance={"scene_sequence": seq, "prompt": prompt[:300], "workflow": wf04.workflow_id},
                )
                v_asset_id = v_asset["id"]

            if not a_asset_id or dur_ms is None or (seq in regen_set):
                spoken = normalize_tts_vietnamese(str(sc["narration_text"]))
                wav_bytes, wav_mime, usage_a = self.media_adapter.synthesize_scene_tts(
                    scene_sequence=seq,
                    spoken_text=spoken,
                    language=skill_rules.language,
                )
                spent_in_run += usage_a.estimated_cost_minor
                self.queue_repo.record_provider_usage(
                    provider_call_id=usage_a.provider_call_id,
                    job_id=job_id,
                    provider=usage_a.provider,
                    model=usage_a.model,
                    unit="characters",
                    quantity=str(len(spoken)),
                    cost_minor=usage_a.estimated_cost_minor,
                    currency=usage_a.currency,
                    cost_kind="estimated",
                )
                wav_sha = hashlib.sha256(wav_bytes).hexdigest()
                stored_wav = self.file_store.store_bytes_atomically(
                    kind="audio",
                    target_relative_path=f"assets/{project_id}/tts_{seq:02d}_{new_id('a')[-8:]}_{wav_sha[:8]}.wav",
                    data=wav_bytes,
                    declared_mime=wav_mime,
                )
                probe = self.ffprobe.inspect(self.file_store.resolve_safe_relative(stored_wav.relative_path))
                dur_ms = int(probe["duration_ms"])
                a_asset = self.production_repo.create_media_asset(
                    project_id=project_id,
                    kind="audio",
                    relative_path=stored_wav.relative_path,
                    sha256=stored_wav.sha256,
                    size_bytes=stored_wav.size_bytes,
                    mime=stored_wav.mime,
                    rights_basis="ai_generated_tts",
                    provenance={"scene_sequence": seq, "duration_ms": dur_ms, "workflow": wf04.workflow_id},
                )
                a_asset_id = a_asset["id"]

            self.production_repo.upsert_scene_binding(
                project_id=project_id,
                script_revision_id=script_revision_id,
                sequence=seq,
                visual_asset_id=v_asset_id,
                audio_asset_id=a_asset_id,
                duration_ms=dur_ms,
                invalidate_final_approval=False,
                actor_id="worker",
                correlation_id=job_id,
            )

        if not self.queue_repo.has_valid_lease(job_id=job_id, worker_id=self.worker_id):
            return []

        final_bindings = self.production_repo.get_scene_bindings(project_id, script_revision_id)
        all_asset_ids: list[str] = []
        for b in final_bindings.values():
            if b["visual_asset_id"]:
                all_asset_ids.append(b["visual_asset_id"])
            if b["audio_asset_id"]:
                all_asset_ids.append(b["audio_asset_id"])
        bgm_asset_id = project.get("bgm_asset_id")
        if bgm_asset_id:
            all_asset_ids.append(str(bgm_asset_id))
        assets_map = self.production_repo.get_assets_map(all_asset_ids)

        bgm_cue: ManifestBgmCue | None = None
        if bgm_asset_id and str(bgm_asset_id) in assets_map:
            bgm_ast = assets_map[str(bgm_asset_id)]
            bgm_cue = ManifestBgmCue(
                audio_asset_id=bgm_ast["id"],
                audio_sha256=bgm_ast["sha256"],
                volume_ratio=0.14,
            )

        scene_cues: list[ManifestSceneCue] = []
        audio_cues: list[ManifestAudioCue] = []
        subtitle_cues: list[ManifestSubtitleCue] = []
        cursor_ms = 0
        next_sub_idx = 1

        for idx, sc in enumerate(scenes, start=1):
            seq = int(sc["sequence"])
            b = final_bindings[seq]
            v_ast = assets_map[b["visual_asset_id"]]
            a_ast = assets_map[b["audio_asset_id"]]
            d_ms = int(b["duration_ms"])
            motion = "static_center_crop" if template_id == "shorts_static_clean_v1" else (
                "slow_zoom_in" if idx % 2 == 1 else "slow_zoom_out"
            )
            scene_cues.append(
                ManifestSceneCue(
                    sequence=seq,
                    start_ms=cursor_ms,
                    duration_ms=d_ms,
                    visual_asset_id=v_ast["id"],
                    visual_sha256=v_ast["sha256"],
                    motion_preset=motion,  # type: ignore[arg-type]
                )
            )
            audio_cues.append(
                ManifestAudioCue(
                    sequence=seq,
                    start_ms=cursor_ms,
                    duration_ms=d_ms,
                    audio_asset_id=a_ast["id"],
                    audio_sha256=a_ast["sha256"],
                )
            )
            subs = chunk_subtitles_for_scene(
                str(sc["narration_text"]),
                scene_start_ms=cursor_ms,
                scene_duration_ms=d_ms,
                starting_index=next_sub_idx,
                max_words=max_sub_words,
                max_chars=max_sub_chars,
            )
            subtitle_cues.extend(subs)
            next_sub_idx += len(subs)
            cursor_ms += d_ms

        manifest = VideoManifestV1(
            project_id=project_id,
            skill_version_id=project["skill_version_id"],
            script_revision_id=script_revision_id,
            template_id=template_id,  # type: ignore[arg-type]
            output_spec=ManifestOutputSpec(max_duration_ms=self.max_video_duration_ms),
            scenes=scene_cues,
            audio_cues=audio_cues,
            subtitle_cues=subtitle_cues,
            bgm_cue=bgm_cue,
        )
        validate_manifest_integrity(
            manifest,
            assets_by_id=assets_map,
            max_video_duration_ms=self.max_video_duration_ms,
        )

        created_mf = self.production_repo.create_manifest(
            manifest=manifest,
            actor_id="worker",
            correlation_id=job_id,
        )
        return [{"kind": "video_manifest", "manifest_id": created_mf["id"], "revision": created_mf["revision"]}]

    def _execute_video_render(self, job: dict[str, Any]) -> list[dict[str, Any]]:
        if self.projects_repo is None or self.production_repo is None:
            raise DomainError("missing_production_repo", "Production repositories are not wired.", retryable=False)

        job_id = job["id"]
        payload = job["payload"]
        project_id = str(payload["project_id"])
        manifest_id = str(payload["manifest_id"])

        project = self.projects_repo.get_project(project_id)
        validate_script_approved_before_production(
            current_script_revision_id=project["current_script_revision_id"],
            script_approval=project["script_approval"],
        )

        mf_record = self.production_repo.get_manifest(manifest_id)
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

        visual_paths = [self.file_store.resolve_safe_relative(assets_map[s.visual_asset_id]["relative_path"]) for s in manifest.scenes]
        audio_paths = [self.file_store.resolve_safe_relative(assets_map[a.audio_asset_id]["relative_path"]) for a in manifest.audio_cues]
        bgm_path = (
            self.file_store.resolve_safe_relative(assets_map[manifest.bgm_cue.audio_asset_id]["relative_path"])
            if manifest.bgm_cue is not None
            else None
        )

        wf05 = self.workflow_loader.load("wf-05-render-and-qa-gate")
        karaoke = bool(wf05.tunables.get("karaoke_highlight", True))

        mp4_bytes = self.ffmpeg_renderer.render_manifest(
            manifest=manifest,
            visual_paths=visual_paths,
            audio_paths=audio_paths,
            bgm_path=bgm_path,
            karaoke_highlight=karaoke,
            job_tmp_dir=self.file_store.tmp_dir / job_id,
            should_cancel=lambda: not self.queue_repo.has_valid_lease(job_id=job_id, worker_id=self.worker_id),
        )

        if not self.queue_repo.has_valid_lease(job_id=job_id, worker_id=self.worker_id):
            return []

        artifact_id = new_id("art")
        stored_mp4 = self.file_store.store_bytes_atomically(
            kind="video",
            target_relative_path=f"renders/{project_id}/{artifact_id}.mp4",
            data=mp4_bytes,
            declared_mime="video/mp4",
        )
        abs_mp4 = self.file_store.resolve_safe_relative(stored_mp4.relative_path)
        probe = self.ffprobe.inspect(abs_mp4)

        thumb_bytes = self.ffmpeg_renderer.extract_thumbnail_png(
            mp4_path=abs_mp4,
            work_dir=self.file_store.tmp_dir,
        )
        stored_thumb = self.file_store.store_bytes_atomically(
            kind="image",
            target_relative_path=f"renders/{project_id}/{artifact_id}_thumb.png",
            data=thumb_bytes,
            declared_mime="image/png",
        )

        tech_ok, tech_report = evaluate_technical_qa(
            probe,
            expected_duration_ms=manifest.total_duration_ms(),
            max_drift_ms=int(wf05.tunables.get("max_audio_video_drift_ms", 600)),
        )

        rights_list = [
            {"asset_id": aid, "rights_basis": ast["rights_basis"]}
            for aid, ast in assets_map.items()
        ]
        all_rights_ok = all(bool(str(r["rights_basis"]).strip()) for r in rights_list)
        rights_report = {"all_rights_verified": all_rights_ok, "assets": rights_list}

        claims = project["current_script_revision"]["claims"] if project["current_script_revision"] else []
        unverified_claims = [
            c
            for c in claims
            if c.get("requires_source")
            and not (str(c.get("source_ref") or "").strip() or bool(c.get("operator_verified")))
        ]
        content_report = {
            "script_approved": True,
            "verified_claims_count": len(claims) - len(unverified_claims),
            "unverified_claims_count": len(unverified_claims),
            "spent_minor": project["spent_minor"],
        }

        qa_passed = tech_ok and all_rights_ok and len(unverified_claims) == 0
        committed = self.production_repo.commit_render_artifact_and_qa(
            artifact_id=artifact_id,
            project_id=project_id,
            manifest_id=manifest_id,
            mp4_relative_path=stored_mp4.relative_path,
            render_hash=stored_mp4.sha256,
            size_bytes=stored_mp4.size_bytes,
            thumbnail_relative_path=stored_thumb.relative_path,
            thumbnail_sha256=stored_thumb.sha256,
            thumbnail_size_bytes=stored_thumb.size_bytes,
            provenance={"manifest_id": manifest_id, "manifest_sha256": mf_record["sha256"], "workflow": wf05.workflow_id},
            qa_passed=qa_passed,
            technical_report=tech_report,
            rights_report=rights_report,
            content_report=content_report,
        )
        return [{"kind": "render_artifact", "artifact_id": committed["id"], "qa_status": committed["qa_status"]}]

    def _execute_youtube_publish(self, job: dict[str, Any]) -> list[dict[str, Any]]:
        if self.publishing_repo is None or self.publishing_uc is None:
            raise DomainError("missing_publishing_repo", "Publishing services are not wired.", retryable=False)

        job_id = job["id"]
        payload = job["payload"]
        project_id = str(payload["project_id"])
        attempt_id = str(payload["attempt_id"])
        approval_id = str(payload["approval_id"])
        privacy_status = str(payload.get("privacy_status") or "private")
        publish_at = payload.get("publish_at")

        try:
            project, mp4_bytes, yt_tok = self.publishing_uc.check_preflight_for_project(
                project_id=project_id,
                approval_id=approval_id,
                exclude_attempt_id=attempt_id,
            )
            meta = project["current_metadata"]["metadata"]
            session_uri = self.youtube_adapter.start_resumable_upload(
                access_token=yt_tok["access_token"],
                title=str(meta["title"]),
                description=str(meta.get("description") or ""),
                tags=[str(t) for t in (meta.get("tags") or [])],
                privacy_status=privacy_status,
                total_bytes=len(mp4_bytes),
                publish_at=str(publish_at) if publish_at else None,
            )
        except ProviderCallError as exc:
            self.publishing_repo.mark_failed_before_upload(
                attempt_id=attempt_id,
                error_code=exc.error_code,
                error_message=exc.message,
                actor_id="worker",
                correlation_id=job_id,
            )
            raise DomainError(exc.error_code, exc.message, retryable=False) from exc
        except DomainError as exc:
            self.publishing_repo.mark_failed_before_upload(
                attempt_id=attempt_id,
                error_code=exc.code,
                error_message=exc.message,
                actor_id="worker",
                correlation_id=job_id,
            )
            raise DomainError(exc.code, exc.message, retryable=False) from exc

        # Persist resumable session_ref BEFORE streaming bytes so crash/timeout can reconcile without duplicate insert!
        self.publishing_repo.mark_uploading_session(attempt_id=attempt_id, session_ref=session_uri)

        try:
            external_id = self.youtube_adapter.transfer_resumable_bytes(
                session_uri=session_uri,
                access_token=yt_tok["access_token"],
                mp4_bytes=mp4_bytes,
                start_offset=0,
            )
        except Exception as exc:
            code = exc.error_code if isinstance(exc, ProviderCallError) else "upload_interrupted"
            msg = exc.message if isinstance(exc, ProviderCallError) else str(exc)
            self.publishing_repo.mark_unknown(
                attempt_id=attempt_id,
                error_code=code,
                error_message=msg,
            )
            raise DomainError(
                "publish_unknown",
                "Resumable upload interrupted; attempt moved to 'unknown'. Reconcile before retrying.",
                retryable=False,
            ) from exc

        pub = self.publishing_repo.mark_published(
            attempt_id=attempt_id,
            external_id=external_id,
            actor_id="worker",
            correlation_id=job_id,
        )
        thumb_uploaded = self._try_attach_youtube_thumbnail(
            project_id=project_id,
            access_token=yt_tok["access_token"],
            external_id=external_id,
        )
        return [
            {
                "kind": "publish_attempt",
                "attempt_id": attempt_id,
                "status": pub["status"],
                "external_id": external_id,
                "thumbnail_uploaded": thumb_uploaded,
            }
        ]

    def _try_attach_youtube_thumbnail(
        self,
        *,
        project_id: str,
        access_token: str,
        external_id: str,
    ) -> bool:
        """Non-fatally uploads the approved render's 1080x1920 PNG thumbnail to YouTube (SPEC_12 / AC-S12-02)."""
        try:
            if self.projects_repo is None or self.production_repo is None:
                return False
            proj = self.projects_repo.get_project(project_id)
            latest_art = proj.get("latest_render_artifact")
            if not latest_art:
                return False
            art = self.production_repo.get_render_artifact(str(latest_art["id"]))
            thumb_rel = art.get("thumbnail_relative_path")
            if not thumb_rel:
                return False
            thumb_abs = self.file_store.resolve_safe_relative(str(thumb_rel))
            if not thumb_abs.exists():
                return False
            return self.youtube_adapter.upload_custom_thumbnail(
                access_token=access_token,
                external_video_id=external_id,
                png_bytes=thumb_abs.read_bytes(),
            )
        except Exception:
            return False

    def _execute_youtube_reconcile(self, job: dict[str, Any]) -> list[dict[str, Any]]:
        if self.publishing_repo is None or self.publishing_uc is None:
            raise DomainError("missing_publishing_repo", "Publishing services are not wired.", retryable=False)

        job_id = job["id"]
        payload = job["payload"]
        attempt_id = str(payload["attempt_id"])
        att = self.publishing_repo.get_attempt_internal(attempt_id)
        if att["status"] != "unknown":
            return [{"kind": "publish_attempt", "attempt_id": attempt_id, "status": att["status"]}]

        session_uri = att.get("session_ref")
        if not session_uri:
            cleared = self.publishing_repo.mark_failed_before_upload(
                attempt_id=attempt_id,
                error_code="no_session_created",
                error_message="No resumable session existed; safe to retry.",
                actor_id="worker",
                correlation_id=job_id,
            )
            return [{"kind": "publish_attempt", "attempt_id": attempt_id, "status": cleared["status"]}]

        yt_tok = self.publishing_uc.read_stored_youtube_token()
        if not yt_tok:
            raise DomainError("auth", "YouTube OAuth token missing during reconciliation.", retryable=False)

        project = self.projects_repo.get_project(att["project_id"])  # type: ignore[union-attr]
        latest_art = project.get("latest_render_artifact")
        if not latest_art:
            raise DomainError("no_render_artifact", "Missing render artifact during reconciliation.", retryable=False)

        full_art = self.production_repo.get_render_artifact(latest_art["id"])  # type: ignore[union-attr]
        mp4_bytes = self.file_store.resolve_safe_relative(str(full_art["relative_path"])).read_bytes()

        probe = self.youtube_adapter.probe_resumable_session(
            session_uri=str(session_uri),
            access_token=yt_tok["access_token"],
            total_bytes=len(mp4_bytes),
        )
        if probe.outcome == "completed" and probe.external_id:
            pub = self.publishing_repo.mark_published(
                attempt_id=attempt_id,
                external_id=probe.external_id,
                actor_id="worker",
                correlation_id=job_id,
            )
            return [{"kind": "publish_attempt", "attempt_id": attempt_id, "status": pub["status"], "external_id": probe.external_id}]

        if probe.outcome == "absent":
            cleared = self.publishing_repo.mark_failed_before_upload(
                attempt_id=attempt_id,
                error_code="session_expired_absent",
                error_message="Resumable session expired without remote video; retry unlocked.",
                actor_id="worker",
                correlation_id=job_id,
            )
            return [{"kind": "publish_attempt", "attempt_id": attempt_id, "status": cleared["status"]}]

        if probe.outcome == "incomplete":
            # Re-verify approval & hash before resuming remaining bytes on the SAME session_uri!
            self.publishing_uc.check_preflight_for_project(
                project_id=att["project_id"],
                approval_id=att["approval_id"],
                exclude_attempt_id=attempt_id,
            )
            ext_id = self.youtube_adapter.transfer_resumable_bytes(
                session_uri=str(session_uri),
                access_token=yt_tok["access_token"],
                mp4_bytes=mp4_bytes,
                start_offset=probe.bytes_received,
            )
            pub = self.publishing_repo.mark_published(
                attempt_id=attempt_id,
                external_id=ext_id,
                actor_id="worker",
                correlation_id=job_id,
            )
            return [{"kind": "publish_attempt", "attempt_id": attempt_id, "status": pub["status"], "external_id": ext_id}]

        return [{"kind": "publish_attempt", "attempt_id": attempt_id, "status": "unknown"}]

    def run_forever(self, stop_event: threading.Event | None = None) -> None:
        self.startup_recovery()
        stopper = stop_event or threading.Event()
        poll_sec = max(self.poll_interval_ms / 1000.0, 0.05)
        while not stopper.is_set():
            executed = self.run_once()
            if executed is None:
                stopper.wait(timeout=poll_sec)
