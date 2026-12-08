from __future__ import annotations

import json
from typing import Any

from muse.application.workflow_loader import WorkflowPackLoader
from muse.domains.channels import ChannelSkillRulesV1
from muse.domains.common import ConflictDomainError, ValidationDomainError, new_id, utc_now_iso
from muse.infrastructure.db.repositories import AuditRepository, ChannelsRepository
from muse.infrastructure.db.sqlite_conn import SqliteDatabase
from muse.infrastructure.providers.llm_adapters import ChannelAnalysisLlmPort


class WorkflowTuningUseCases:
    """Implements SPEC_08: Safe declarative Workflow Pack tuning, rollback, and offline A/B Eval Runner."""

    def __init__(
        self,
        *,
        db: SqliteDatabase,
        audit_repo: AuditRepository,
        channels_repo: ChannelsRepository,
        workflow_loader: WorkflowPackLoader,
        llm_adapter: ChannelAnalysisLlmPort,
    ) -> None:
        self.db = db
        self.audit_repo = audit_repo
        self.channels_repo = channels_repo
        self.workflow_loader = workflow_loader
        self.llm_adapter = llm_adapter

    def list_workflows(self) -> list[dict[str, Any]]:
        """Returns public metadata & active tunables for wf-01..08 without exposing raw system prompt text (AC-S8-02)."""
        items: list[dict[str, Any]] = []
        for wf_id in sorted(WorkflowPackLoader.DEFAULTS.keys()):
            base = self.workflow_loader.load_base_without_db(wf_id)
            effective = self.workflow_loader.load(wf_id)
            items.append(
                {
                    "workflow_id": wf_id,
                    "version": effective.version,
                    "sha256": effective.sha256,
                    "source": effective.source,
                    "override_version": effective.override_version,
                    "default_tunables": base.tunables,
                    "active_tunables": effective.tunables,
                }
            )
        return items

    def save_tunable_override(
        self,
        *,
        workflow_id: str,
        tunables: dict[str, Any],
        note: str,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        validated = WorkflowPackLoader.validate_tunables(workflow_id, tunables)
        if not validated:
            raise ValidationDomainError("empty_tunables", "Provide at least one valid tunable key to override.")

        ov_id = new_id("wfov")
        now = utc_now_iso()
        with self.db.write_tx() as conn:
            max_row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) AS max_ver FROM workflow_tunable_versions WHERE workflow_id = ?",
                (workflow_id,),
            ).fetchone()
            next_ver = int(max_row["max_ver"]) + 1
            conn.execute(
                "UPDATE workflow_tunable_versions SET status = 'retired' WHERE workflow_id = ? AND status = 'active'",
                (workflow_id,),
            )
            conn.execute(
                """
                INSERT INTO workflow_tunable_versions
                    (id, workflow_id, version, status, tunables_json, note, created_by, created_at)
                VALUES (?, ?, ?, 'active', ?, ?, ?, ?)
                """,
                (ov_id, workflow_id, next_ver, json.dumps(validated, ensure_ascii=False), note.strip()[:300], actor_id, now),
            )
            self.audit_repo.append_in_tx(
                conn,
                entity_type="workflow_pack",
                entity_id=workflow_id,
                action="workflow_tunables_updated",
                actor_id=actor_id,
                correlation_id=correlation_id,
                details={"override_version": next_ver, "keys": sorted(validated.keys())},
            )

        effective = self.workflow_loader.load(workflow_id)
        return {
            "workflow_id": workflow_id,
            "override_version": next_ver,
            "active_tunables": effective.tunables,
            "sha256": effective.sha256,
        }

    def reset_tunables_to_default(
        self,
        *,
        workflow_id: str,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        if workflow_id not in WorkflowPackLoader.DEFAULTS:
            raise ValidationDomainError("unknown_workflow_id", f"Workflow '{workflow_id}' does not exist.")
        with self.db.write_tx() as conn:
            conn.execute(
                "UPDATE workflow_tunable_versions SET status = 'retired' WHERE workflow_id = ? AND status = 'active'",
                (workflow_id,),
            )
            self.audit_repo.append_in_tx(
                conn,
                entity_type="workflow_pack",
                entity_id=workflow_id,
                action="workflow_tunables_reset",
                actor_id=actor_id,
                correlation_id=correlation_id,
                details={},
            )
        effective = self.workflow_loader.load(workflow_id)
        return {
            "workflow_id": workflow_id,
            "override_version": effective.override_version,
            "active_tunables": effective.tunables,
            "sha256": effective.sha256,
        }

    def run_ab_eval(
        self,
        *,
        channel_id: str,
        workflow_id: str = "wf-03-shorts-script-and-storyboard",
        candidate_tunables: dict[str, Any],
        topics: list[str],
    ) -> dict[str, Any]:
        """Executes side-by-side A/B evaluation between current baseline tunables and candidate tunables (AC-S8-03)."""
        if workflow_id != "wf-03-shorts-script-and-storyboard":
            raise ValidationDomainError(
                "unsupported_eval_workflow",
                "Interactive topic A/B eval currently targets 'wf-03-shorts-script-and-storyboard'.",
            )
        cleaned_topics = [t.strip() for t in topics if t.strip()]
        if not cleaned_topics or len(cleaned_topics) > 5:
            raise ValidationDomainError("invalid_eval_topics", "Provide between 1 and 5 sample topics for A/B eval.")

        ch = self.channels_repo.get_channel(channel_id)
        latest_approved = ch.get("latest_approved_skill")
        if not latest_approved:
            raise ConflictDomainError("no_approved_skill", "Channel requires an approved ChannelSkill to run A/B eval.")
        skill = self.channels_repo.get_skill_version(str(latest_approved["id"]))
        skill_rules = ChannelSkillRulesV1.model_validate(skill["rules"])

        baseline_spec = self.workflow_loader.load(workflow_id)
        validated_cand = WorkflowPackLoader.validate_tunables(workflow_id, candidate_tunables)
        effective_cand = {**baseline_spec.tunables, **validated_cand}

        min_dur = skill_rules.target_format.duration_seconds_min
        max_dur = skill_rules.target_format.duration_seconds_max

        topic_comparisons: list[dict[str, Any]] = []
        base_pass_count = 0
        cand_pass_count = 0

        for topic in cleaned_topics:
            base_bundle, base_usage = self.llm_adapter.generate_script_bundle(
                topic=topic,
                reference_notes="",
                guidance_note="",
                skill_rules=skill_rules,
                model_id="muse-spark-1.3",
                tunables=baseline_spec.tunables,
            )
            cand_bundle, cand_usage = self.llm_adapter.generate_script_bundle(
                topic=topic,
                reference_notes="",
                guidance_note="",
                skill_rules=skill_rules,
                model_id="muse-spark-1.3",
                tunables=effective_cand,
            )

            b_dur = base_bundle.script.estimated_total_duration_seconds
            c_dur = cand_bundle.script.estimated_total_duration_seconds
            b_in_range = min_dur <= b_dur <= max_dur
            c_in_range = min_dur <= c_dur <= max_dur
            b_ok = bool(base_bundle.rubric.passed) and b_in_range
            c_ok = bool(cand_bundle.rubric.passed) and c_in_range
            if b_ok:
                base_pass_count += 1
            if c_ok:
                cand_pass_count += 1

            topic_comparisons.append(
                {
                    "topic": topic,
                    "baseline": {
                        "estimated_seconds": b_dur,
                        "within_skill_duration": b_in_range,
                        "rubric_score": base_bundle.rubric.weighted_score,
                        "rubric_passed": bool(base_bundle.rubric.passed),
                        "cost_minor": base_usage.estimated_cost_minor,
                    },
                    "candidate": {
                        "estimated_seconds": c_dur,
                        "within_skill_duration": c_in_range,
                        "rubric_score": cand_bundle.rubric.weighted_score,
                        "rubric_passed": bool(cand_bundle.rubric.passed),
                        "cost_minor": cand_usage.estimated_cost_minor,
                    },
                }
            )

        recommendation = (
            "adopt_candidate"
            if cand_pass_count >= base_pass_count
            else "keep_baseline"
        )
        eval_id = new_id("wev")
        now = utc_now_iso()
        summary = {
            "baseline_pass_rate": f"{base_pass_count}/{len(cleaned_topics)}",
            "candidate_pass_rate": f"{cand_pass_count}/{len(cleaned_topics)}",
            "topics": topic_comparisons,
        }

        with self.db.write_tx() as conn:
            conn.execute(
                """
                INSERT INTO workflow_eval_runs
                    (id, workflow_id, channel_id, baseline_tunables_json, candidate_tunables_json,
                     topics_json, results_json, recommendation, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    eval_id,
                    workflow_id,
                    channel_id,
                    json.dumps(baseline_spec.tunables, ensure_ascii=False),
                    json.dumps(effective_cand, ensure_ascii=False),
                    json.dumps(cleaned_topics, ensure_ascii=False),
                    json.dumps(summary, ensure_ascii=False),
                    recommendation,
                    now,
                ),
            )

        return {
            "eval_id": eval_id,
            "workflow_id": workflow_id,
            "channel_id": channel_id,
            "recommendation": recommendation,
            "baseline_tunables": baseline_spec.tunables,
            "candidate_tunables": effective_cand,
            "summary": summary,
            "created_at": now,
        }

    def list_eval_runs(self, channel_id: str) -> list[dict[str, Any]]:
        with self.db.read_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM workflow_eval_runs WHERE channel_id = ? ORDER BY created_at DESC LIMIT 20",
                (channel_id,),
            ).fetchall()
            return [
                {
                    "eval_id": r["id"],
                    "workflow_id": r["workflow_id"],
                    "channel_id": r["channel_id"],
                    "recommendation": r["recommendation"],
                    "summary": json.loads(r["results_json"]),
                    "created_at": r["created_at"],
                }
                for r in rows
            ]
