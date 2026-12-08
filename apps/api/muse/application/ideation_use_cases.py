from __future__ import annotations

from typing import Any

from muse.application.project_use_cases import ProjectsAndScriptsUseCases
from muse.domains.channels import ChannelSkillRulesV1
from muse.domains.common import ConflictDomainError, NotFoundError, new_id, utc_now_iso
from muse.domains.workflow import check_budget_preflight
from muse.infrastructure.db.p1_repositories import P1Repository
from muse.infrastructure.db.project_repositories import ProjectsAndApprovalsRepository
from muse.infrastructure.db.repositories import (
    AuditRepository,
    ChannelsRepository,
    JobQueueRepository,
    SettingsRepository,
)
from muse.infrastructure.db.sqlite_conn import SqliteDatabase
from muse.infrastructure.providers.llm_adapters import ChannelAnalysisLlmPort


class TopicIdeationUseCases:
    """Implements SPEC_11 (CT-01): Skill-bound AI Topic & 3-Second Hook Ideation + 1-Click Project Creation."""

    def __init__(
        self,
        *,
        db: SqliteDatabase,
        channels_repo: ChannelsRepository,
        p1_repo: P1Repository,
        projects_repo: ProjectsAndApprovalsRepository,
        projects_uc: ProjectsAndScriptsUseCases,
        settings_repo: SettingsRepository,
        queue_repo: JobQueueRepository,
        audit_repo: AuditRepository,
        llm_adapter: ChannelAnalysisLlmPort,
    ) -> None:
        self.db = db
        self.channels_repo = channels_repo
        self.p1_repo = p1_repo
        self.projects_repo = projects_repo
        self.projects_uc = projects_uc
        self.settings_repo = settings_repo
        self.queue_repo = queue_repo
        self.audit_repo = audit_repo
        self.llm_adapter = llm_adapter

    def generate_idea_proposals(
        self,
        *,
        channel_id: str,
        count: int = 3,
        focus_note: str = "",
        model_id: str = "muse-spark-1.3",
        actor_id: str = "local_operator",
        correlation_id: str = "system",
    ) -> list[dict[str, Any]]:
        ch = self.channels_repo.get_channel(channel_id)
        latest_approved = ch.get("latest_approved_skill")
        if not latest_approved:
            raise ConflictDomainError(
                "no_approved_skill",
                "Channel requires an approved ChannelSkill before generating topic & hook ideas.",
            )
        skill_id = str(latest_approved["id"])
        skill = self.channels_repo.get_skill_version(skill_id)
        skill_rules = ChannelSkillRulesV1.model_validate(skill["rules"])

        budget_policy, _ = self.settings_repo.get_budget_policy()
        check_budget_preflight(
            estimated_cost_minor=1,
            spent_in_run_minor=0,
            spent_in_project_minor=0,
            policy=budget_policy,
        )

        # Gather approved strategy pillars & top opportunity findings if available
        strategies = self.p1_repo.list_strategy_versions(channel_id)
        approved_st = next((s for s in strategies if s["status"] == "approved"), None)
        pillars = (
            list(approved_st["rules"].get("content_pillars") or [])
            if approved_st
            else list(skill_rules.topic_boundaries.allowed_pillars)
        )
        strategy_id = str(approved_st["id"]) if approved_st else None

        findings = self.p1_repo.list_channel_findings(channel_id)
        opp_summaries = [
            str(f.get("normalized", {}).get("title") or f.get("source_ref") or "")
            for f in findings[:5]
            if f.get("normalized")
        ]

        batch, usage = self.llm_adapter.propose_topic_ideas(
            channel_name=ch["name"],
            skill_rules=skill_rules,
            pillars=pillars,
            opportunity_summaries=opp_summaries,
            focus_note=focus_note,
            count=count,
            model_id=model_id,
        )

        self.queue_repo.record_provider_usage(
            provider_call_id=usage.provider_call_id,
            job_id=None,
            provider=usage.provider,
            model=usage.model,
            unit="tokens",
            quantity=str(usage.input_tokens + usage.output_tokens),
            cost_minor=usage.estimated_cost_minor,
            currency=usage.currency,
            cost_kind="estimated",
        )

        now = utc_now_iso()
        saved: list[dict[str, Any]] = []
        with self.db.write_tx() as conn:
            for item in batch.proposals:
                pid = new_id("idea")
                conn.execute(
                    """
                    INSERT INTO topic_idea_proposals
                        (id, channel_id, skill_version_id, strategy_version_id, title, hook_opening,
                         content_pillar, rationale, estimated_fit_score, created_project_id, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, NULL, ?)
                    """,
                    (
                        pid,
                        channel_id,
                        skill_id,
                        strategy_id,
                        item.title,
                        item.hook_opening,
                        item.content_pillar,
                        item.rationale,
                        float(item.estimated_fit_score),
                        now,
                    ),
                )
                saved.append(
                    {
                        "id": pid,
                        "channel_id": channel_id,
                        "skill_version_id": skill_id,
                        "strategy_version_id": strategy_id,
                        "title": item.title,
                        "hook_opening": item.hook_opening,
                        "content_pillar": item.content_pillar,
                        "rationale": item.rationale,
                        "estimated_fit_score": float(item.estimated_fit_score),
                        "created_project_id": None,
                        "created_at": now,
                    }
                )
            self.audit_repo.append_in_tx(
                conn,
                entity_type="channel",
                entity_id=channel_id,
                action="topic_ideas_generated",
                actor_id=actor_id,
                correlation_id=correlation_id,
                details={"count": len(saved), "skill_version_id": skill_id},
            )
        return saved

    def list_idea_proposals(self, channel_id: str, *, limit: int = 30) -> list[dict[str, Any]]:
        self.channels_repo.get_channel(channel_id)
        with self.db.read_conn() as conn:
            rows = conn.execute(
                """
                SELECT * FROM topic_idea_proposals
                WHERE channel_id = ?
                ORDER BY created_at DESC
                LIMIT ?
                """,
                (channel_id, max(1, min(limit, 100))),
            ).fetchall()
            return [self._row_to_dict(r) for r in rows]

    def create_project_from_proposal(
        self,
        *,
        proposal_id: str,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        with self.db.read_conn() as conn:
            row = conn.execute("SELECT * FROM topic_idea_proposals WHERE id = ?", (proposal_id,)).fetchone()
            if not row:
                raise NotFoundError("idea_proposal_not_found", f"Idea proposal '{proposal_id}' not found.")
            proposal = self._row_to_dict(row)

        if proposal["created_project_id"]:
            return self.projects_repo.get_project(str(proposal["created_project_id"]))

        proj = self.projects_uc.create_project(
            channel_id=proposal["channel_id"],
            skill_version_id=proposal["skill_version_id"],
            topic=proposal["title"],
            reference_notes=f"Hook gợi ý: {proposal['hook_opening']} | Trụ cột: {proposal['content_pillar']}",
            actor_id=actor_id,
            correlation_id=correlation_id,
        )
        with self.db.write_tx() as conn:
            conn.execute(
                "UPDATE topic_idea_proposals SET created_project_id = ? WHERE id = ?",
                (proj["id"], proposal_id),
            )
        return proj

    @staticmethod
    def _row_to_dict(row: Any) -> dict[str, Any]:
        return {
            "id": row["id"],
            "channel_id": row["channel_id"],
            "skill_version_id": row["skill_version_id"],
            "strategy_version_id": row["strategy_version_id"],
            "title": row["title"],
            "hook_opening": row["hook_opening"],
            "content_pillar": row["content_pillar"],
            "rationale": row["rationale"],
            "estimated_fit_score": float(row["estimated_fit_score"]),
            "created_project_id": row["created_project_id"],
            "created_at": row["created_at"],
        }
