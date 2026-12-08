from __future__ import annotations

import hashlib
import json
from typing import Any

from muse.application.workflow_loader import WorkflowPackLoader
from muse.domains.channels import (
    ChannelExampleMetadata,
    ChannelProfile,
    ChannelSkillEvidence,
    ChannelSkillRulesV1,
    ExampleSourceType,
    RightsBasis,
    ensure_skill_mutable,
    validate_iso_timestamp,
    validate_skill_ready_for_approval,
)
from muse.domains.common import ConflictDomainError, DomainError, ValidationDomainError, utc_now_iso
from muse.domains.workflow import BudgetPolicy, check_budget_preflight
from muse.infrastructure.db.repositories import (
    AuditRepository,
    ChannelsRepository,
    JobQueueRepository,
    SettingsRepository,
)
from muse.infrastructure.providers.llm_adapters import ChannelAnalysisLlmPort
from muse.infrastructure.secrets.secret_store import ProviderKey, SecretStoreService

PROVIDER_CATALOG: dict[ProviderKey, list[str]] = {
    "meta": ["gemini-2.5-flash", "gpt-4o-mini", "muse-spark-1.3", "imagen-3.0-generate-002", "gpt-image-1"],
    "tts": ["vi-VN-Neural2-D", "vi-VN-Wavenet-C", "tts-1", "windows-sapi5"],
    "youtube": ["youtube-data-api-v3", "youtube-analytics-v2"],
    "youtube_token": ["oauth2-channel-token"],
    "notify": ["webhook", "telegram-bot-api"],
    "pexels": ["pexels-royalty-free-videos", "pexels-royalty-free-photos"],
}


class SettingsUseCases:
    def __init__(
        self,
        *,
        secret_store: SecretStoreService,
        settings_repo: SettingsRepository,
        audit_repo: AuditRepository,
        queue_repo: JobQueueRepository,
        llm_adapter: ChannelAnalysisLlmPort,
        default_runtime_backends: dict[str, str] | None = None,
    ) -> None:
        self.secret_store = secret_store
        self.settings_repo = settings_repo
        self.audit_repo = audit_repo
        self.queue_repo = queue_repo
        self.llm_adapter = llm_adapter
        self.default_runtime_backends = default_runtime_backends or {
            "llm_backend": "fake",
            "llm_model": "",
            "image_backend": "fake",
            "tts_backend": "fake",
            "tts_voice_name": "vi-VN-Neural2-D",
            "youtube_backend": "fake",
            "youtube_client_id": "",
        }

    def get_runtime_backends(self) -> dict[str, Any]:
        stored, ver = self.settings_repo.get_setting("runtime_backends")
        merged = {**self.default_runtime_backends, **(stored or {})}
        merged["version"] = ver
        return merged

    def update_runtime_backends(
        self,
        *,
        llm_backend: str,
        llm_model: str = "",
        image_backend: str,
        tts_backend: str,
        tts_voice_name: str = "vi-VN-Neural2-D",
        youtube_backend: str,
        youtube_client_id: str = "",
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        if llm_backend not in ("fake", "meta", "openai", "gemini"):
            raise ValidationDomainError("invalid_llm_backend", f"Unsupported llm_backend '{llm_backend}'.")
        if image_backend not in ("fake", "meta", "openai", "gemini"):
            raise ValidationDomainError("invalid_image_backend", f"Unsupported image_backend '{image_backend}'.")
        if tts_backend not in ("fake", "windows_sapi", "google_cloud_tts", "openai_tts"):
            raise ValidationDomainError("invalid_tts_backend", f"Unsupported tts_backend '{tts_backend}'.")
        if youtube_backend not in ("fake", "official"):
            raise ValidationDomainError("invalid_youtube_backend", f"Unsupported youtube_backend '{youtube_backend}'.")

        val = {
            "llm_backend": llm_backend,
            "llm_model": llm_model.strip()[:120],
            "image_backend": image_backend,
            "tts_backend": tts_backend,
            "tts_voice_name": (tts_voice_name.strip() or "vi-VN-Neural2-D")[:120],
            "youtube_backend": youtube_backend,
            "youtube_client_id": youtube_client_id.strip()[:240],
        }
        self.settings_repo.upsert_setting(
            key="runtime_backends",
            value=val,
            expected_version=None,
            actor_id=actor_id,
            correlation_id=correlation_id,
            audit_action="runtime_backends_updated",
        )
        return self.get_runtime_backends()

    def list_providers(self) -> list[dict[str, Any]]:
        verifications, _ = self.settings_repo.get_setting("provider_verifications")
        verif_map = verifications or {}
        items: list[dict[str, Any]] = []
        for prov in ("meta", "tts", "youtube"):
            st = self.secret_store.get_status(prov)  # type: ignore[arg-type]
            v_info = verif_map.get(prov, {})
            items.append(
                {
                    "provider": prov,
                    "configured": st.configured,
                    "source": st.source,
                    "writable": st.writable,
                    "models": PROVIDER_CATALOG[prov],  # type: ignore[index]
                    "verification_status": v_info.get("status", "unverified") if st.configured else "unverified",
                    "last_verified_at": v_info.get("verified_at") if st.configured else None,
                }
            )
        return items

    def update_credential(
        self,
        *,
        provider: ProviderKey,
        secret: str,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        st = self.secret_store.set_secret(provider, secret)
        # Reset verification status to unverified on rotation
        verif_raw, ver = self.settings_repo.get_setting("provider_verifications")
        verif_map = dict(verif_raw or {})
        verif_map[provider] = {"status": "unverified", "verified_at": None}
        self.settings_repo.upsert_setting(
            key="provider_verifications",
            value=verif_map,
            expected_version=ver if ver > 0 else None,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )
        self.audit_repo.append(
            entity_type="provider_credential",
            entity_id=provider,
            action="credential_updated",
            actor_id=actor_id,
            correlation_id=correlation_id,
            details={"provider": provider, "source": st.source},
        )
        return self._single_provider_view(provider)

    def delete_credential(
        self,
        *,
        provider: ProviderKey,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        st = self.secret_store.delete_secret(provider)
        verif_raw, ver = self.settings_repo.get_setting("provider_verifications")
        verif_map = dict(verif_raw or {})
        verif_map[provider] = {"status": "unverified", "verified_at": None}
        self.settings_repo.upsert_setting(
            key="provider_verifications",
            value=verif_map,
            expected_version=ver if ver > 0 else None,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )
        self.audit_repo.append(
            entity_type="provider_credential",
            entity_id=provider,
            action="credential_deleted",
            actor_id=actor_id,
            correlation_id=correlation_id,
            details={"provider": provider, "remaining_source": st.source},
        )
        return self._single_provider_view(provider)

    def verify_provider(
        self,
        *,
        provider: ProviderKey,
        confirm_minimal_call: bool,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        if not confirm_minimal_call:
            raise ValidationDomainError("confirmation_required", "confirm_minimal_call must be true.")
        verif_raw, ver = self.settings_repo.get_setting("provider_verifications")
        verif_map = dict(verif_raw or {})
        now = utc_now_iso()

        if provider != "meta":
            st = self.secret_store.get_status(provider)
            status_val = "ok" if st.configured else "failed"
            verif_map[provider] = {"status": status_val, "verified_at": now}
            self.settings_repo.upsert_setting(
                key="provider_verifications",
                value=verif_map,
                expected_version=ver if ver > 0 else None,
                actor_id=actor_id,
                correlation_id=correlation_id,
            )
            if not st.configured:
                raise ValidationDomainError("provider_not_configured", f"Provider '{provider}' has no configured secret.")
            return self._single_provider_view(provider)

        try:
            usage = self.llm_adapter.verify_minimal(model_id="muse-spark-1.3")
            if usage.input_tokens + usage.output_tokens > 0:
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
            verif_map[provider] = {"status": "ok", "verified_at": now}
            self.settings_repo.upsert_setting(
                key="provider_verifications",
                value=verif_map,
                expected_version=ver if ver > 0 else None,
                actor_id=actor_id,
                correlation_id=correlation_id,
            )
            return self._single_provider_view(provider)
        except DomainError:
            verif_map[provider] = {"status": "failed", "verified_at": now}
            self.settings_repo.upsert_setting(
                key="provider_verifications",
                value=verif_map,
                expected_version=ver if ver > 0 else None,
                actor_id=actor_id,
                correlation_id=correlation_id,
            )
            raise

    def get_budgets(self) -> dict[str, Any]:
        policy, version = self.settings_repo.get_budget_policy()
        return {
            "per_project_minor": policy.per_project_minor,
            "per_run_minor": policy.per_run_minor,
            "currency": policy.currency,
            "version": version,
            "etag": f"budgets-v{version}",
        }

    def update_budgets(
        self,
        *,
        per_project_minor: int,
        per_run_minor: int,
        currency: str,
        expected_version: int | None,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        if per_project_minor < 0 or per_run_minor < 0:
            raise ValidationDomainError("invalid_budget", "Budget amounts must be non-negative integer minor units.")
        if per_run_minor > per_project_minor and per_project_minor > 0:
            raise ValidationDomainError("invalid_budget", "per_run_minor cannot exceed per_project_minor.")
        curr = currency.strip().upper()
        if len(curr) != 3 or not curr.isalpha():
            raise ValidationDomainError("invalid_currency", "currency must be a 3-letter ISO code (e.g. USD, VND).")

        new_ver = self.settings_repo.upsert_setting(
            key="budgets",
            value={
                "per_project_minor": int(per_project_minor),
                "per_run_minor": int(per_run_minor),
                "currency": curr,
            },
            expected_version=expected_version,
            actor_id=actor_id,
            correlation_id=correlation_id,
            audit_action="budget_updated",
        )
        return {
            "per_project_minor": int(per_project_minor),
            "per_run_minor": int(per_run_minor),
            "currency": curr,
            "version": new_ver,
            "etag": f"budgets-v{new_ver}",
        }

    def _single_provider_view(self, provider: ProviderKey) -> dict[str, Any]:
        verifications, _ = self.settings_repo.get_setting("provider_verifications")
        verif_map = verifications or {}
        st = self.secret_store.get_status(provider)
        v_info = verif_map.get(provider, {})
        return {
            "provider": provider,
            "configured": st.configured,
            "source": st.source,
            "writable": st.writable,
            "models": PROVIDER_CATALOG[provider],
            "verification_status": v_info.get("status", "unverified") if st.configured else "unverified",
            "last_verified_at": v_info.get("verified_at") if st.configured else None,
        }


class ChannelsAndSkillsUseCases:
    def __init__(
        self,
        *,
        channels_repo: ChannelsRepository,
        queue_repo: JobQueueRepository,
        settings_repo: SettingsRepository,
        workflow_loader: WorkflowPackLoader,
        default_max_attempts: int = 3,
    ) -> None:
        self.channels_repo = channels_repo
        self.queue_repo = queue_repo
        self.settings_repo = settings_repo
        self.workflow_loader = workflow_loader
        self.default_max_attempts = default_max_attempts

    def create_channel(
        self,
        *,
        name: str,
        platform: str,
        external_channel_id: str | None,
        profile: ChannelProfile,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        if platform != "youtube":
            raise ValidationDomainError("unsupported_platform", "Only platform='youtube' is supported in P0.")
        cleaned_name = name.strip()
        if not cleaned_name:
            raise ValidationDomainError("invalid_channel_name", "Channel name must not be empty.")
        ext_id = external_channel_id.strip() if external_channel_id else None
        return self.channels_repo.create_channel(
            name=cleaned_name,
            platform=platform,
            external_channel_id=ext_id,
            profile=profile.model_dump(),
            actor_id=actor_id,
            correlation_id=correlation_id,
        )

    def import_example(
        self,
        *,
        channel_id: str,
        source_type: ExampleSourceType,
        source_ref: str,
        observed_at: str,
        rights_basis: RightsBasis,
        metadata: ChannelExampleMetadata,
    ) -> dict[str, Any]:
        cleaned_ref = source_ref.strip()
        if not cleaned_ref:
            raise ValidationDomainError("missing_source_ref", "source_ref is required.")
        valid_ts = validate_iso_timestamp(observed_at, "observed_at")
        return self.channels_repo.add_example(
            channel_id=channel_id,
            source_type=source_type,
            source_ref=cleaned_ref,
            observed_at=valid_ts,
            rights_basis=rights_basis,
            metadata=metadata.model_dump(),
        )

    def enqueue_channel_analysis(
        self,
        *,
        channel_id: str,
        idempotency_key: str,
        model_id: str | None = None,
    ) -> dict[str, Any]:
        idem = idempotency_key.strip()
        if not idem:
            raise ValidationDomainError("missing_idempotency_key", "Idempotency-Key header is required.")
        self.channels_repo.get_channel(channel_id)
        examples = self.channels_repo.list_examples(channel_id)
        if not examples:
            raise ValidationDomainError(
                "channel_examples_required",
                "Import at least one authorized channel example before running Channel DNA analysis.",
            )

        budget_policy, _ = self.settings_repo.get_budget_policy()
        check_budget_preflight(estimated_cost_minor=2, spent_in_run_minor=0, policy=budget_policy)

        wf01 = self.workflow_loader.load("wf-01-channel-dna-extractor")
        chosen_model = (model_id or "muse-spark-1.3").strip()
        input_hash = hashlib.sha256(
            json.dumps(
                {
                    "channel_id": channel_id,
                    "example_ids": [e["id"] for e in examples],
                    "model_id": chosen_model,
                    "wf01_sha256": wf01.sha256,
                },
                sort_keys=True,
            ).encode("utf-8")
        ).hexdigest()

        job, _ = self.queue_repo.enqueue_workflow_job(
            channel_id=channel_id,
            project_id=None,
            kind="channel_analysis",
            step_key="analyze_dna_and_propose_skill",
            workflow_id=wf01.workflow_id,
            workflow_version=wf01.version,
            workflow_sha256=wf01.sha256,
            input_hash=input_hash,
            idempotency_key=f"analysis:{channel_id}:{idem}",
            payload={"channel_id": channel_id, "model_id": chosen_model},
            max_attempts=self.default_max_attempts,
        )
        return {
            "job_id": job["id"],
            "run_id": job["run_id"],
            "status": job["status"],
            "status_url": f"/api/v1/jobs/{job['id']}",
        }

    def create_skill_version(
        self,
        *,
        channel_id: str,
        base_version_id: str | None,
        rules: ChannelSkillRulesV1 | None,
        evidence: ChannelSkillEvidence | None,
    ) -> dict[str, Any]:
        self.channels_repo.get_channel(channel_id)
        if base_version_id:
            base = self.channels_repo.get_skill_version(base_version_id)
            if base["channel_id"] != channel_id:
                raise ConflictDomainError("channel_mismatch", "base_version_id belongs to another channel.")
            final_rules = rules.model_dump() if rules else base["rules"]
            final_evidence = (
                evidence.model_dump()
                if evidence
                else {**base["evidence"], "notes": f"Cloned from v{base['version']}"}
            )
            ChannelSkillRulesV1.model_validate(final_rules)
            ChannelSkillEvidence.model_validate(final_evidence)
        else:
            if rules is None:
                raise ValidationDomainError("missing_rules", "rules payload is required when base_version_id is omitted.")
            final_rules = rules.model_dump()
            ev = evidence or ChannelSkillEvidence(operator_authored=True, notes="Operator authored skill draft")
            final_evidence = ev.model_dump()

        return self.channels_repo.create_skill_draft(
            channel_id=channel_id,
            rules=final_rules,
            evidence=final_evidence,
            workflow_meta={"source": "cloned" if base_version_id else "operator_manual"},
        )

    def update_skill_draft(
        self,
        *,
        skill_version_id: str,
        rules: ChannelSkillRulesV1,
        evidence: ChannelSkillEvidence,
        expected_etag: str | None,
    ) -> dict[str, Any]:
        existing = self.channels_repo.get_skill_version(skill_version_id)
        ensure_skill_mutable(existing["status"])
        return self.channels_repo.update_skill_draft(
            skill_version_id=skill_version_id,
            rules=rules.model_dump(),
            evidence=evidence.model_dump(),
            expected_etag=expected_etag,
        )

    def approve_skill_version(
        self,
        *,
        skill_version_id: str,
        expected_version: int,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        existing = self.channels_repo.get_skill_version(skill_version_id)
        rules = ChannelSkillRulesV1.model_validate(existing["rules"])
        evidence = ChannelSkillEvidence.model_validate(existing["evidence"])
        validate_skill_ready_for_approval(rules, evidence)
        return self.channels_repo.approve_skill_version(
            skill_version_id=skill_version_id,
            expected_version=expected_version,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )
