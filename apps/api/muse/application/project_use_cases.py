from __future__ import annotations

import hashlib
import json
from typing import Any

from muse.application.workflow_loader import WorkflowPackLoader
from muse.domains.channels import ChannelSkillRulesV1
from muse.domains.common import ValidationDomainError
from muse.domains.content import (
    ApprovalDecision,
    ClaimItem,
    MetadataDraftPayload,
    ScriptPayloadV1,
    StoryboardSceneItem,
    validate_project_creation_inputs,
    validate_script_approval_guard,
    validate_script_bundle_against_skill,
)
from muse.domains.workflow import check_budget_preflight
from muse.infrastructure.db.project_repositories import ProjectsAndApprovalsRepository
from muse.infrastructure.db.repositories import ChannelsRepository, JobQueueRepository, SettingsRepository


class ProjectsAndScriptsUseCases:
    def __init__(
        self,
        *,
        projects_repo: ProjectsAndApprovalsRepository,
        channels_repo: ChannelsRepository,
        queue_repo: JobQueueRepository,
        settings_repo: SettingsRepository,
        workflow_loader: WorkflowPackLoader,
        default_max_attempts: int = 3,
    ) -> None:
        self.projects_repo = projects_repo
        self.channels_repo = channels_repo
        self.queue_repo = queue_repo
        self.settings_repo = settings_repo
        self.workflow_loader = workflow_loader
        self.default_max_attempts = default_max_attempts

    def create_project(
        self,
        *,
        channel_id: str,
        skill_version_id: str,
        topic: str,
        reference_notes: str,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        self.channels_repo.get_channel(channel_id)
        skill = self.channels_repo.get_skill_version(skill_version_id)
        skill_rules = ChannelSkillRulesV1.model_validate(skill["rules"])

        cleaned_topic = validate_project_creation_inputs(
            topic=topic,
            skill_status=skill["status"],
            skill_channel_id=skill["channel_id"],
            target_channel_id=channel_id,
            skill_rules=skill_rules,
        )

        initial_meta = MetadataDraftPayload(
            title=cleaned_topic[:100],
            description=f"Bản nháp cho chủ đề: {cleaned_topic}\n#Shorts",
            tags=["Shorts", skill_rules.language],
        )
        return self.projects_repo.create_project(
            channel_id=channel_id,
            skill_version_id=skill_version_id,
            topic=cleaned_topic,
            reference_notes=reference_notes.strip(),
            initial_metadata=initial_meta,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )

    def enqueue_script_generation(
        self,
        *,
        project_id: str,
        idempotency_key: str,
        guidance_note: str = "",
        model_id: str | None = None,
    ) -> dict[str, Any]:
        idem = idempotency_key.strip()
        if not idem:
            raise ValidationDomainError("missing_idempotency_key", "Idempotency-Key header is required.")

        project = self.projects_repo.get_project(project_id)
        budget_policy, _ = self.settings_repo.get_budget_policy()
        spent_in_project = self.queue_repo.sum_project_spent_minor(project_id)
        # Preflight check before enqueuing paid LLM job (AC-S2-05)
        check_budget_preflight(
            estimated_cost_minor=1,
            spent_in_run_minor=0,
            spent_in_project_minor=spent_in_project,
            policy=budget_policy,
        )

        wf03 = self.workflow_loader.load("wf-03-shorts-script-and-storyboard")
        chosen_model = (model_id or "muse-spark-1.3").strip()
        input_hash = hashlib.sha256(
            json.dumps(
                {
                    "project_id": project_id,
                    "skill_version_id": project["skill_version_id"],
                    "topic": project["topic"],
                    "guidance_note": guidance_note.strip(),
                    "model_id": chosen_model,
                    "wf03_sha256": wf03.sha256,
                },
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()

        job, _ = self.queue_repo.enqueue_workflow_job(
            channel_id=project["channel_id"],
            project_id=project_id,
            kind="script_generation",
            step_key="generate_script_and_storyboard",
            workflow_id=wf03.workflow_id,
            workflow_version=wf03.version,
            workflow_sha256=wf03.sha256,
            input_hash=input_hash,
            idempotency_key=f"script:{project_id}:{idem}",
            payload={
                "project_id": project_id,
                "guidance_note": guidance_note.strip(),
                "model_id": chosen_model,
            },
            max_attempts=self.default_max_attempts,
        )
        return {
            "job_id": job["id"],
            "run_id": job["run_id"],
            "status": job["status"],
            "status_url": f"/api/v1/jobs/{job['id']}",
        }

    def save_manual_script_revision(
        self,
        *,
        project_id: str,
        script: ScriptPayloadV1,
        storyboard: list[StoryboardSceneItem],
        claims: list[ClaimItem],
        expected_revision: int | None,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        project = self.projects_repo.get_project(project_id)
        bound_skill = self.channels_repo.get_skill_version(project["skill_version_id"])
        skill_rules = ChannelSkillRulesV1.model_validate(bound_skill["rules"])

        validate_script_bundle_against_skill(
            script=script,
            storyboard=storyboard,
            claims=claims,
            skill_rules=skill_rules,
        )

        created = self.projects_repo.create_script_revision(
            project_id=project_id,
            script=script.model_dump(),
            storyboard=[sb.model_dump() for sb in storyboard],
            claims=[cl.model_dump() for cl in claims],
            rubric={"operator_edited": True},
            workflow_meta={"source": "operator_edit", "skill_version_id": bound_skill["id"]},
            expected_revision=expected_revision,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )
        return {
            **created,
            "script_approval_status": "none",
        }

    def save_metadata_revision(
        self,
        *,
        project_id: str,
        metadata: MetadataDraftPayload,
        expected_revision: int | None,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        return self.projects_repo.create_metadata_revision(
            project_id=project_id,
            metadata=metadata,
            expected_revision=expected_revision,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )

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
        project = self.projects_repo.get_project(project_id)
        cur_rev_id = project["current_script_revision_id"]

        # Load claims from current revision if matching; validate_script_approval_guard handles stale mismatch first
        claims: list[ClaimItem] = []
        if cur_rev_id and cur_rev_id == script_revision_id and project["current_script_revision"]:
            claims = [ClaimItem.model_validate(c) for c in project["current_script_revision"]["claims"]]

        validate_script_approval_guard(
            requested_script_revision_id=script_revision_id,
            current_script_revision_id=cur_rev_id,
            decision=decision,
            claims=claims,
        )

        return self.projects_repo.decide_script_approval(
            project_id=project_id,
            script_revision_id=script_revision_id,
            decision=decision,
            note=note,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )
