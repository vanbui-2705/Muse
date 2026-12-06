from __future__ import annotations

from typing import Any

from muse.application.project_use_cases import ProjectsAndScriptsUseCases
from muse.application.publishing_use_cases import PublishingUseCases
from muse.application.workflow_loader import WorkflowPackLoader
from muse.domains.channels import ChannelSkillEvidence, ChannelSkillRulesV1
from muse.domains.common import ConflictDomainError, ValidationDomainError, utc_now_iso
from muse.domains.p1_growth import (
    MetricName,
    RecommendationDecision,
    SnapshotAvailability,
    SnapshotSource,
    StrategyRulesV1,
    aggregate_analytics_by_cohort,
    compute_opportunity_score,
    normalize_research_dedup_key,
    synthesize_cohort_recommendations,
    validate_research_finding_provenance,
)
from muse.infrastructure.db.p1_repositories import P1Repository
from muse.infrastructure.db.project_repositories import ProjectsAndApprovalsRepository
from muse.infrastructure.db.repositories import ChannelsRepository


class P1GrowthUseCases:
    def __init__(
        self,
        *,
        p1_repo: P1Repository,
        channels_repo: ChannelsRepository,
        projects_repo: ProjectsAndApprovalsRepository,
        projects_uc: ProjectsAndScriptsUseCases,
        publishing_uc: PublishingUseCases | None = None,
        workflow_loader: WorkflowPackLoader,
    ) -> None:
        self.p1_repo = p1_repo
        self.channels_repo = channels_repo
        self.projects_repo = projects_repo
        self.projects_uc = projects_uc
        self.publishing_uc = publishing_uc
        self.workflow_loader = workflow_loader

    def run_research_ingestion(
        self,
        *,
        channel_id: str,
        items: list[dict[str, Any]],
    ) -> dict[str, Any]:
        self.channels_repo.get_channel(channel_id)
        wf07 = self.workflow_loader.load("wf-07-opportunity-research-and-scoring")
        weights_version = str(wf07.tunables.get("weights_version", "scoring_weights_v1"))

        run = self.p1_repo.create_research_run(channel_id=channel_id)
        inserted = 0
        deduplicated = 0
        findings: list[dict[str, Any]] = []

        for item in items:
            source_ref = str(item.get("source_ref") or "")
            rights_basis = str(item.get("rights_basis") or "")
            observed_at = str(item.get("observed_at") or utc_now_iso())
            validate_research_finding_provenance(
                source_ref=source_ref,
                rights_basis=rights_basis,
                observed_at=observed_at,
            )
            dedup_key = normalize_research_dedup_key(
                platform=str(item.get("platform") or "youtube"),
                source_ref=source_ref,
                external_item_id=item.get("external_item_id"),
            )
            score = None
            if isinstance(item.get("components"), dict):
                score = compute_opportunity_score(
                    components=item["components"],
                    weights_version=weights_version,
                )
            normalized = {
                "title": str(item.get("title") or "").strip()[:200],
                "topic_summary": str(item.get("topic_summary") or "").strip()[:500],
                "platform": str(item.get("platform") or "youtube"),
            }
            finding, was_created = self.p1_repo.upsert_research_finding(
                run_id=run["id"],
                dedup_key=dedup_key,
                source_ref=source_ref,
                rights_basis=rights_basis,
                observed_at=observed_at,
                raw_payload=item,
                normalized_payload=normalized,
                score_payload=score,
            )
            if was_created:
                inserted += 1
                findings.append(finding)
            else:
                deduplicated += 1

        return {
            "run": run,
            "inserted_count": inserted,
            "deduplicated_count": deduplicated,
            "findings": findings,
        }

    def evaluate_opportunity_score(
        self,
        *,
        channel_id: str,
        components: dict[str, float | None],
    ) -> dict[str, Any]:
        self.channels_repo.get_channel(channel_id)
        wf07 = self.workflow_loader.load("wf-07-opportunity-research-and-scoring")
        weights_version = str(wf07.tunables.get("weights_version", "scoring_weights_v1"))
        return compute_opportunity_score(components=components, weights_version=weights_version)

    def create_strategy_version(
        self,
        *,
        channel_id: str,
        rules: dict[str, Any] | None = None,
        clone_from_version_id: str | None = None,
    ) -> dict[str, Any]:
        self.channels_repo.get_channel(channel_id)
        if clone_from_version_id:
            source_st = self.p1_repo.get_strategy_version(clone_from_version_id)
            if source_st["channel_id"] != channel_id:
                raise ConflictDomainError("strategy_channel_mismatch", "Source strategy belongs to another channel.")
            validated = StrategyRulesV1.model_validate(source_st["rules"])
        elif rules is not None:
            validated = StrategyRulesV1.model_validate(rules)
        else:
            raise ValidationDomainError("missing_strategy_rules", "Provide rules or clone_from_version_id.")

        return self.p1_repo.create_strategy_draft(channel_id=channel_id, rules=validated.model_dump())

    def add_calendar_entry(
        self,
        *,
        strategy_version_id: str,
        topic: str,
        planned_at: str,
    ) -> dict[str, Any]:
        st = self.p1_repo.get_strategy_version(strategy_version_id)
        if st["status"] != "approved":
            raise ConflictDomainError(
                "strategy_not_approved",
                "Approve StrategyVersion before scheduling active calendar entries.",
            )
        if len(topic.strip()) < 3:
            raise ValidationDomainError("invalid_topic", "Calendar topic must be at least 3 characters.")
        return self.p1_repo.create_calendar_entry(
            strategy_version_id=strategy_version_id,
            channel_id=st["channel_id"],
            topic=topic,
            planned_at=planned_at,
            status="approved",
        )

    def create_project_from_calendar_entry(
        self,
        *,
        entry_id: str,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        entry = self.p1_repo.get_calendar_entry(entry_id)
        if entry.get("project_id"):
            return self.projects_repo.get_project(entry["project_id"])
        ch = self.channels_repo.get_channel(entry["channel_id"])
        latest_approved = ch.get("latest_approved_skill")
        if not latest_approved:
            raise ConflictDomainError(
                "no_approved_skill",
                "Channel requires an approved ChannelSkill before creating a VideoProject from calendar.",
            )
        st = self.p1_repo.get_strategy_version(entry["strategy_version_id"])
        project = self.projects_uc.create_project(
            channel_id=entry["channel_id"],
            skill_version_id=str(latest_approved["id"]),
            topic=entry["topic"],
            reference_notes=f"Created from Strategy v{st['version']} calendar ({entry['planned_at']})",
            actor_id=actor_id,
            correlation_id=correlation_id,
        )
        self.p1_repo.bind_calendar_entry_project(entry_id=entry_id, project_id=project["id"])
        return project

    def sync_project_analytics(
        self,
        *,
        project_id: str,
        external_post_id: str,
        age_hours: int,
        metrics: list[dict[str, Any]],
        source: SnapshotSource = "manual_import",
        collected_at: str | None = None,
    ) -> dict[str, Any]:
        self.projects_repo.get_project(project_id)
        ts = collected_at or utc_now_iso()
        saved: list[dict[str, Any]] = []

        for m in metrics:
            metric_name: MetricName = m["metric_name"]
            availability: SnapshotAvailability = m["availability"]
            raw_val = m.get("value")
            if availability == "available" and raw_val is None:
                raise ValidationDomainError(
                    "available_metric_requires_value",
                    f"Metric '{metric_name}' marked available must include a numeric value.",
                )
            snap = self.p1_repo.record_analytics_snapshot(
                project_id=project_id,
                platform="youtube_shorts",
                external_post_id=external_post_id,
                age_hours=age_hours,
                metric_name=metric_name,
                value=str(raw_val) if (availability == "available" and raw_val is not None) else None,
                unit=str(m.get("unit") or ("percent" if "ctr" in metric_name or "percentage" in metric_name else "count")),
                collected_at=ts,
                source=source,
                raw_payload=m,
                availability=availability,
                error_code=m.get("error_code"),
            )
            saved.append(snap)

        all_snaps = self.p1_repo.list_project_snapshots(project_id)
        return {
            "saved": saved,
            "snapshots": all_snaps,
            "cohort_summary": aggregate_analytics_by_cohort(all_snaps),
        }

    def get_project_analytics(self, project_id: str) -> dict[str, Any]:
        self.projects_repo.get_project(project_id)
        snaps = self.p1_repo.list_project_snapshots(project_id)
        return {
            "snapshots": snaps,
            "cohort_summary": aggregate_analytics_by_cohort(snaps),
        }

    def sync_youtube_metrics_for_project(self, *, project_id: str, age_hours: int = 48) -> dict[str, Any]:
        if self.publishing_uc is None:
            raise ConflictDomainError("publishing_not_wired", "Publishing service is not wired.")
        project = self.projects_repo.get_project(project_id)
        latest_pub = project.get("latest_publish_attempt")
        if not latest_pub or latest_pub.get("status") != "published" or not latest_pub.get("external_id"):
            raise ConflictDomainError(
                "project_not_published",
                "Project must have a confirmed published YouTube external_id before syncing API metrics.",
            )
        yt_tok = self.publishing_uc.read_stored_youtube_token()
        if not yt_tok:
            raise ConflictDomainError("channel_not_connected", "YouTube OAuth token is required to sync metrics.")

        ext_id = str(latest_pub["external_id"])
        fetched_metrics = self.publishing_uc.youtube_adapter.fetch_owned_video_metrics(
            access_token=yt_tok["access_token"],
            external_video_id=ext_id,
        )
        return self.sync_project_analytics(
            project_id=project_id,
            external_post_id=ext_id,
            age_hours=age_hours,
            metrics=fetched_metrics,
            source="youtube_data_api",
        )

    def run_channel_learning(self, *, channel_id: str) -> dict[str, Any]:
        ch = self.channels_repo.get_channel(channel_id)
        latest_approved = ch.get("latest_approved_skill")
        if not latest_approved:
            raise ConflictDomainError("no_approved_skill", "Channel requires an approved ChannelSkill before running learning.")
        approved_skill = self.channels_repo.get_skill_version(str(latest_approved["id"]))

        wf08 = self.workflow_loader.load("wf-08-analytics-cohort-and-learning")
        min_samples = int(wf08.tunables.get("min_samples_for_medium_confidence", 5))
        snaps = self.p1_repo.list_channel_snapshots(channel_id)
        cohort_summary = aggregate_analytics_by_cohort(snaps)

        synthesized = synthesize_cohort_recommendations(
            cohort_summary=cohort_summary,
            current_skill_rules=approved_skill["rules"],
            min_samples_for_medium_confidence=min_samples,
        )
        created_recs = [
            self.p1_repo.create_recommendation(
                channel_id=channel_id,
                confidence=r["confidence"],
                evidence=r["evidence"],
                proposed_change=r["proposed_change"],
            )
            for r in synthesized
        ]
        return {"cohort_summary": cohort_summary, "recommendations": created_recs}

    def decide_recommendation(
        self,
        *,
        recommendation_id: str,
        decision: RecommendationDecision,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        rec = self.p1_repo.get_recommendation(recommendation_id)
        if rec["status"] in ("accepted", "rejected"):
            raise ConflictDomainError(
                "recommendation_already_decided",
                f"Recommendation '{recommendation_id}' is already '{rec['status']}'.",
            )

        if decision == "reject":
            updated = self.p1_repo.mark_recommendation_decision(
                recommendation_id=recommendation_id,
                status="rejected",
                created_skill_draft_id=None,
                actor_id=actor_id,
                correlation_id=correlation_id,
            )
            return {"recommendation": updated, "created_skill_draft": None}

        # accept_as_draft: ONLY create a NEW ChannelSkill in 'draft' status; NEVER auto-activate! (AC-S5-05)
        proposed_rules = ChannelSkillRulesV1.model_validate(rec["proposed_change"]["proposed_skill_rules"])
        evidence = ChannelSkillEvidence(
            observation_ids=[],
            example_ids=[],
            operator_authored=False,
            notes=f"Drafted from Learning Recommendation {recommendation_id} (confidence={rec['confidence']})",
        )
        draft_skill = self.channels_repo.create_skill_draft(
            channel_id=rec["channel_id"],
            rules=proposed_rules.model_dump(),
            evidence=evidence.model_dump(),
            workflow_meta={"source_recommendation_id": recommendation_id},
        )
        updated = self.p1_repo.mark_recommendation_decision(
            recommendation_id=recommendation_id,
            status="accepted",
            created_skill_draft_id=draft_skill["id"],
            actor_id=actor_id,
            correlation_id=correlation_id,
        )
        return {"recommendation": updated, "created_skill_draft": draft_skill}
