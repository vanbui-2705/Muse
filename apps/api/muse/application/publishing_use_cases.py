from __future__ import annotations

import base64
import hashlib
import json
import secrets
from typing import Any

from muse.application.workflow_loader import WorkflowPackLoader
from muse.domains.common import ConflictDomainError, ProviderCallError, ValidationDomainError, new_id, utc_now_iso
from muse.domains.publishing import (
    OperatorResolution,
    PrivacyStatus,
    validate_publish_preflight,
    validate_scheduled_publish_at,
)
from muse.infrastructure.db.production_repositories import ProductionRepository
from muse.infrastructure.db.project_repositories import ProjectsAndApprovalsRepository
from muse.infrastructure.db.publishing_repositories import PublishingRepository
from muse.infrastructure.db.repositories import ChannelsRepository, JobQueueRepository
from muse.infrastructure.providers.youtube_adapters import YouTubePublishPort
from muse.infrastructure.secrets.secret_store import SecretStoreService
from muse.infrastructure.storage.managed_fs import ManagedFileStore


class PublishingUseCases:
    def __init__(
        self,
        *,
        publishing_repo: PublishingRepository,
        production_repo: ProductionRepository,
        projects_repo: ProjectsAndApprovalsRepository,
        channels_repo: ChannelsRepository,
        queue_repo: JobQueueRepository,
        secret_store: SecretStoreService,
        youtube_adapter: YouTubePublishPort,
        file_store: ManagedFileStore,
        workflow_loader: WorkflowPackLoader,
        redirect_uri: str = "http://127.0.0.1:8000/api/v1/channels/oauth/callback",
    ) -> None:
        self.publishing_repo = publishing_repo
        self.production_repo = production_repo
        self.projects_repo = projects_repo
        self.channels_repo = channels_repo
        self.queue_repo = queue_repo
        self.secret_store = secret_store
        self.youtube_adapter = youtube_adapter
        self.file_store = file_store
        self.workflow_loader = workflow_loader
        self.redirect_uri = redirect_uri

    def start_channel_oauth(self, *, channel_id: str) -> dict[str, str]:
        self.channels_repo.get_channel(channel_id)
        state = f"st_{secrets.token_urlsafe(18)}"
        verifier = secrets.token_urlsafe(32)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).decode("ascii").rstrip("=")
        self.publishing_repo.create_oauth_state(
            channel_id=channel_id,
            state=state,
            code_verifier=verifier,
        )
        auth_url = self.youtube_adapter.build_authorization_url(
            state=state,
            code_challenge=challenge,
            redirect_uri=self.redirect_uri,
        )
        is_official = getattr(self.youtube_adapter, "is_official", "client_id=" in auth_url)
        return {
            "authorization_url": auth_url,
            "state": state,
            "mode": "official" if is_official else "fake",
        }

    def complete_channel_oauth(
        self,
        *,
        channel_id: str,
        code: str,
        state: str,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        consumed = self.publishing_repo.consume_oauth_state(state)
        if consumed["channel_id"] != channel_id:
            raise ConflictDomainError("oauth_channel_state_mismatch", "OAuth state belongs to a different channel.")
        return self._finish_oauth_exchange(
            channel_id=channel_id,
            code=code,
            code_verifier=consumed["code_verifier"],
            actor_id=actor_id,
            correlation_id=correlation_id,
        )

    def complete_channel_oauth_by_state(
        self,
        *,
        code: str,
        state: str,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        """Handles fixed Google Cloud Console Redirect URI `/api/v1/channels/oauth/callback?code=...&state=...`."""
        consumed = self.publishing_repo.consume_oauth_state(state)
        return self._finish_oauth_exchange(
            channel_id=consumed["channel_id"],
            code=code,
            code_verifier=consumed["code_verifier"],
            actor_id=actor_id,
            correlation_id=correlation_id,
        )

    def _finish_oauth_exchange(
        self,
        *,
        channel_id: str,
        code: str,
        code_verifier: str,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        bundle = self.youtube_adapter.exchange_code(
            code=code,
            code_verifier=code_verifier,
            redirect_uri=self.redirect_uri,
        )
        self.publishing_repo.mark_channel_connected(
            channel_id=channel_id,
            external_channel_id=bundle.external_channel_id,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )
        # Store OAuth token bundle in dedicated 'youtube_token' secret slot so 'youtube' (Client Secret) is NEVER overwritten!
        token_json = json.dumps(
            {
                "access_token": bundle.access_token,
                "refresh_token": bundle.refresh_token,
                "external_channel_id": bundle.external_channel_id,
                "channel_title": bundle.channel_title,
            }
        )
        self.secret_store.set_secret("youtube_token", token_json)
        return self.channels_repo.get_channel(channel_id)

    def read_stored_youtube_token(self) -> dict[str, str] | None:
        for slot in ("youtube_token", "youtube"):
            raw = self.secret_store.get_secret(slot)  # type: ignore[arg-type]
            if not raw:
                continue
            try:
                parsed = json.loads(raw)
                if isinstance(parsed, dict) and parsed.get("access_token"):
                    return {k: str(v) for k, v in parsed.items()}
            except ValueError:
                continue
        return None

    def refresh_stored_youtube_token_if_possible(self) -> dict[str, str] | None:
        current = self.read_stored_youtube_token()
        if not current or not current.get("refresh_token"):
            return None
        new_access = self.youtube_adapter.refresh_access_token(refresh_token=current["refresh_token"])
        updated = {**current, "access_token": new_access}
        self.secret_store.set_secret("youtube_token", json.dumps(updated))
        return updated

    def check_preflight_for_project(
        self,
        *,
        project_id: str,
        approval_id: str,
        exclude_attempt_id: str | None = None,
    ) -> tuple[dict[str, Any], bytes, dict[str, str]]:
        project = self.projects_repo.get_project(project_id)
        channel = self.channels_repo.get_channel(project["channel_id"])
        final_ap = self.production_repo.get_latest_final_approval(project_id)
        artifacts = self.production_repo.list_render_artifacts(project_id)
        latest_art = artifacts[0] if artifacts else None

        mp4_bytes = b""
        disk_sha = ""
        if latest_art and latest_art.get("relative_path"):
            mp4_path = self.file_store.resolve_safe_relative(str(latest_art["relative_path"]))
            if mp4_path.exists():
                mp4_bytes = mp4_path.read_bytes()
                disk_sha = hashlib.sha256(mp4_bytes).hexdigest()

        yt_tok = self.read_stored_youtube_token()
        existing_attempts = self.publishing_repo.list_project_attempts_public(project_id)
        meta_dict = project["current_metadata"]["metadata"] if project["current_metadata"] else {}

        validate_publish_preflight(
            requested_approval_id=approval_id,
            final_approval=final_ap,
            artifact=latest_art,
            disk_mp4_sha256=disk_sha,
            current_metadata_revision=project["metadata_revision"],
            metadata=meta_dict,
            channel_status=channel["status"],
            channel_external_id=channel["external_channel_id"],
            token_external_channel_id=yt_tok.get("external_channel_id") if yt_tok else None,
            existing_attempts=existing_attempts,
            exclude_attempt_id=exclude_attempt_id,
        )
        assert yt_tok is not None
        return project, mp4_bytes, yt_tok

    def enqueue_publish(
        self,
        *,
        project_id: str,
        approval_id: str,
        privacy_status: PrivacyStatus,
        publish_at: str | None = None,
        idempotency_key: str,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        idem = idempotency_key.strip()
        if not idem:
            raise ValidationDomainError("missing_idempotency_key", "Idempotency-Key header is required.")

        validated_publish_at = validate_scheduled_publish_at(
            publish_at=publish_at,
            privacy_status=privacy_status,
        )

        operation_key = f"pub:{project_id}:{idem}"
        # Check idempotent repeat BEFORE blocking preflight check on our own attempt!
        for att in self.publishing_repo.list_project_attempts_public(project_id):
            if att["operation_key"] == operation_key:
                return {
                    "attempt_id": att["id"],
                    "status": att["status"],
                    "publish_at": att.get("publish_at"),
                    "reconciliation_required": att["reconciliation_required"],
                    "status_url": f"/api/v1/projects/{project_id}/publish-attempts",
                }

        project, _, _ = self.check_preflight_for_project(project_id=project_id, approval_id=approval_id)
        attempt, _ = self.publishing_repo.reserve_publish_attempt(
            project_id=project_id,
            approval_id=approval_id,
            operation_key=operation_key,
            privacy_status=privacy_status,
            publish_at=validated_publish_at,
            actor_id=actor_id,
            correlation_id=correlation_id,
        )

        wf06 = self.workflow_loader.load("wf-06-publish-preflight-and-reconcile")
        # max_attempts=1 on publish job so timeout NEVER auto-retries a second videos.insert! (SPEC_04 §4)
        job, _ = self.queue_repo.enqueue_workflow_job(
            channel_id=project["channel_id"],
            project_id=project_id,
            kind="youtube_publish",
            step_key="resumable_upload",
            workflow_id=wf06.workflow_id,
            workflow_version=wf06.version,
            workflow_sha256=wf06.sha256,
            input_hash=hashlib.sha256(operation_key.encode("utf-8")).hexdigest(),
            idempotency_key=operation_key,
            payload={
                "project_id": project_id,
                "attempt_id": attempt["id"],
                "approval_id": approval_id,
                "privacy_status": privacy_status,
                "publish_at": validated_publish_at,
            },
            max_attempts=1,
        )
        return {
            "attempt_id": attempt["id"],
            "job_id": job["id"],
            "status": attempt["status"],
            "publish_at": validated_publish_at,
            "reconciliation_required": False,
            "status_url": f"/api/v1/jobs/{job['id']}",
        }

    def sync_owned_channel_videos(self, *, channel_id: str) -> dict[str, Any]:
        ch = self.channels_repo.get_channel(channel_id)
        yt_tok = self.read_stored_youtube_token()
        if ch["status"] != "connected" or not yt_tok:
            raise ConflictDomainError(
                "channel_not_connected",
                "Connect owned YouTube channel OAuth before syncing videos.",
            )
        try:
            remote_videos = self.youtube_adapter.list_owned_channel_videos(access_token=yt_tok["access_token"])
        except ProviderCallError as exc:
            if exc.code == "auth":
                refreshed = self.refresh_stored_youtube_token_if_possible()
                if refreshed:
                    remote_videos = self.youtube_adapter.list_owned_channel_videos(access_token=refreshed["access_token"])
                else:
                    raise
            else:
                raise
        imported: list[dict[str, Any]] = []
        skipped = 0
        for v in remote_videos:
            source_ref = f"https://www.youtube.com/shorts/{v['video_id']}"
            try:
                ex = self.channels_repo.add_example(
                    channel_id=channel_id,
                    source_type="owned_api_video",
                    source_ref=source_ref,
                    observed_at=v.get("published_at") or utc_now_iso(),
                    rights_basis="owned_channel_api",
                    metadata={
                        "title": v["title"],
                        "description": v.get("description") or "",
                        "transcript_or_script": v.get("description") or "",
                        "duration_seconds": v.get("duration_seconds"),
                    },
                )
                imported.append(ex)
            except ConflictDomainError:
                skipped += 1
        return {"imported_count": len(imported), "skipped_duplicate_count": skipped, "imported": imported}

    def reconcile_attempt(
        self,
        *,
        attempt_id: str,
        operator_resolution: OperatorResolution | None,
        external_id: str | None,
        actor_id: str,
        correlation_id: str,
    ) -> dict[str, Any]:
        att = self.publishing_repo.get_attempt_internal(attempt_id)
        if att["status"] != "unknown":
            raise ConflictDomainError(
                "reconcile_not_applicable",
                f"Attempt '{attempt_id}' is in status '{att['status']}'; only 'unknown' attempts require reconciliation.",
            )

        # Manual audited operator resolution (Branch B of wf-06)
        if operator_resolution == "confirmed_present":
            if not external_id or not external_id.strip():
                raise ValidationDomainError("missing_external_id", "external_id is required when confirming remote presence.")
            return self.publishing_repo.mark_published(
                attempt_id=attempt_id,
                external_id=external_id.strip(),
                actor_id=actor_id,
                correlation_id=correlation_id,
            )
        if operator_resolution == "confirmed_absent":
            return self.publishing_repo.mark_failed_before_upload(
                attempt_id=attempt_id,
                error_code="reconciled_absent_by_operator",
                error_message="Operator verified post is absent on YouTube; retry unlocked.",
                actor_id=actor_id,
                correlation_id=correlation_id,
            )

        # Automated resumable session probe/resume job (Branch A of wf-06)
        project = self.projects_repo.get_project(att["project_id"])
        wf06 = self.workflow_loader.load("wf-06-publish-preflight-and-reconcile")
        reconcile_key = f"reconcile:{attempt_id}:{new_id('rk')[-8:]}"
        job, _ = self.queue_repo.enqueue_workflow_job(
            channel_id=project["channel_id"],
            project_id=project["id"],
            kind="youtube_reconcile",
            step_key="reconcile_resumable_session",
            workflow_id=wf06.workflow_id,
            workflow_version=wf06.version,
            workflow_sha256=wf06.sha256,
            input_hash=hashlib.sha256(attempt_id.encode("utf-8")).hexdigest(),
            idempotency_key=reconcile_key,
            payload={"attempt_id": attempt_id, "project_id": project["id"]},
            max_attempts=1,
        )
        return {
            "attempt_id": attempt_id,
            "job_id": job["id"],
            "status": "unknown",
            "status_url": f"/api/v1/jobs/{job['id']}",
        }
