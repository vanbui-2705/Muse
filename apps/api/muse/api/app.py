from __future__ import annotations

import threading
from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import APIRouter, FastAPI, File, Form, Header, Query, Request, Response, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse

from muse.api.schemas import (
    ApproveSkillVersionRequest,
    BudgetUpdateRequest,
    CreateBackupRequest,
    CreateCalendarEntryRequest,
    CreateChannelRequest,
    CreateExampleRequest,
    CreateMetadataRevisionRequest,
    CreateProjectRequest,
    CreateResearchRunRequest,
    CreateScriptRevisionRequest,
    CreateSkillVersionRequest,
    CreateStrategyVersionRequest,
    CredentialUpdateRequest,
    EvaluateOpportunityScoreRequest,
    ExportPackageRequest,
    FetchStockBrollRequest,
    FinalApprovalRequest,
    GenerateIdeaProposalsRequest,
    HighlightScanRequest,
    PatchSkillVersionRequest,
    PublishVideoRequest,
    RecommendationDecisionRequest,
    ReconcilePublishRequest,
    RunWorkflowAbEvalRequest,
    ScriptApprovalRequest,
    SetProjectBgmRequest,
    SmartEditRenderRequest,
    SyncAnalyticsSnapshotsRequest,
    SyncYouTubeMetricsRequest,
    TriggerAnalysisRequest,
    TriggerManifestRequest,
    TriggerRenderRequest,
    TriggerScriptRunRequest,
    UpdateNotificationSettingsRequest,
    UpdateRuntimeBackendsRequest,
    UpdateWorkflowTunablesRequest,
    VerifyProviderRequest,
)
from muse.container import AppContainer, build_container
from muse.domains.common import ConflictDomainError, DomainError, new_id
from muse.domains.content import MetadataDraftPayload
from muse.infrastructure.secrets.secret_store import ProviderKey
from muse.logging_utils import GLOBAL_REDACTOR, configure_logging, correlation_id_ctx

LOCAL_OPERATOR_ACTOR_ID = "local_operator"


def _parse_if_match_version(if_match: str | None) -> int | None:
    if not if_match:
        return None
    cleaned = if_match.strip().strip('"')
    for prefix in ("budgets-v", "srev-", "mrev-"):
        if cleaned.startswith(prefix) and cleaned[len(prefix) :].isdigit():
            return int(cleaned[len(prefix) :])
    if cleaned.isdigit():
        return int(cleaned)
    return None


def create_app(
    container: AppContainer | None = None,
    *,
    start_embedded_worker: bool = False,
) -> FastAPI:
    """Builds the FastAPI Muse Core application."""

    app_container = container or build_container()
    configure_logging(app_container.config.log_level)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        stop_event = threading.Event()
        worker_thread: threading.Thread | None = None
        if start_embedded_worker:
            worker_thread = threading.Thread(
                target=app_container.worker.run_forever,
                kwargs={"stop_event": stop_event},
                daemon=True,
                name="muse-local-worker",
            )
            worker_thread.start()
        try:
            yield
        finally:
            stop_event.set()
            if worker_thread is not None:
                worker_thread.join(timeout=3.0)

    app = FastAPI(
        title="Muse AI Core API",
        version="0.1.0",
        lifespan=lifespan,
    )
    app.state.container = app_container

    app.add_middleware(
        CORSMiddleware,
        allow_origins=app_container.config.parsed_cors_origins(),
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
        expose_headers=["ETag", "X-Correlation-Id", "Content-Disposition"],
    )

    @app.middleware("http")
    async def correlation_middleware(request: Request, call_next: Any) -> Response:
        cid = request.headers.get("X-Correlation-Id") or new_id("corr")
        token = correlation_id_ctx.set(cid)
        try:
            response: Response = await call_next(request)
            response.headers["X-Correlation-Id"] = cid
            return response
        finally:
            correlation_id_ctx.reset(token)

    @app.exception_handler(DomainError)
    async def handle_domain_error(_: Request, exc: DomainError) -> JSONResponse:
        cid = correlation_id_ctx.get()
        return JSONResponse(
            status_code=exc.http_status,
            content={
                "error": {
                    "code": exc.code,
                    "message": GLOBAL_REDACTOR.scrub_text(exc.message),
                    "correlation_id": cid,
                    "retryable": exc.retryable,
                }
            },
            headers={"X-Correlation-Id": cid},
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        cid = correlation_id_ctx.get()
        summary = "; ".join(
            f"{'.'.join(str(p) for p in err.get('loc', []))}: {err.get('msg', 'invalid')}"
            for err in exc.errors()
        )
        return JSONResponse(
            status_code=422,
            content={
                "error": {
                    "code": "validation_error",
                    "message": GLOBAL_REDACTOR.scrub_text(summary or "Invalid request payload."),
                    "correlation_id": cid,
                    "retryable": False,
                }
            },
            headers={"X-Correlation-Id": cid},
        )

    router = APIRouter(prefix="/api/v1")

    @router.get("/health")
    def get_health() -> dict[str, Any]:
        c: AppContainer = app.state.container
        disk = c.ops_uc.get_storage_telemetry()
        rt = c.settings_uc.get_runtime_backends()
        return {
            "db_ok": c.db.check_health(),
            "media_root_ok": c.file_store.check_health(),
            "worker_recent_heartbeat": c.queue_repo.has_recent_worker_heartbeat(),
            "disk_free_bytes": disk["disk_free_bytes"],
            "storage_used_bytes": disk["storage_used_bytes"],
            "llm_backend": rt["llm_backend"],
            "image_backend": rt["image_backend"],
            "tts_backend": rt["tts_backend"],
            "youtube_backend": rt["youtube_backend"],
        }

    # --- Settings, Runtime Backends & Write-only Provider Credentials ---
    @router.get("/settings/runtime-backends")
    def get_runtime_backends() -> dict[str, Any]:
        c: AppContainer = app.state.container
        rt = c.settings_uc.get_runtime_backends()
        rt["oauth_redirect_uri"] = c.config.youtube_redirect_uri
        return rt

    @router.put("/settings/runtime-backends")
    def put_runtime_backends(body: UpdateRuntimeBackendsRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        rt = c.settings_uc.update_runtime_backends(
            llm_backend=body.llm_backend,
            llm_model=body.llm_model,
            image_backend=body.image_backend,
            tts_backend=body.tts_backend,
            tts_voice_name=body.tts_voice_name,
            youtube_backend=body.youtube_backend,
            youtube_client_id=body.youtube_client_id,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )
        rt["oauth_redirect_uri"] = c.config.youtube_redirect_uri
        return rt
    @router.get("/settings/providers")
    def list_providers() -> dict[str, Any]:
        c: AppContainer = app.state.container
        return {"providers": c.settings_uc.list_providers()}

    @router.put("/settings/providers/{provider}/credentials")
    def put_provider_credential(provider: ProviderKey, body: CredentialUpdateRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.settings_uc.update_credential(
            provider=provider,
            secret=body.secret,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.delete("/settings/providers/{provider}/credentials")
    def delete_provider_credential(provider: ProviderKey) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.settings_uc.delete_credential(
            provider=provider,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.post("/settings/providers/{provider}/verify")
    def verify_provider(provider: ProviderKey, body: VerifyProviderRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.settings_uc.verify_provider(
            provider=provider,
            confirm_minimal_call=body.confirm_minimal_call,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.get("/settings/budgets")
    def get_budgets(response: Response) -> dict[str, Any]:
        c: AppContainer = app.state.container
        data = c.settings_uc.get_budgets()
        response.headers["ETag"] = f'"{data["etag"]}"'
        return data

    @router.put("/settings/budgets")
    def put_budgets(
        body: BudgetUpdateRequest,
        response: Response,
        if_match: str | None = Header(default=None, alias="If-Match"),
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        expected = body.expected_version if body.expected_version is not None else _parse_if_match_version(if_match)
        data = c.settings_uc.update_budgets(
            per_project_minor=body.per_project_minor,
            per_run_minor=body.per_run_minor,
            currency=body.currency,
            expected_version=expected,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )
        response.headers["ETag"] = f'"{data["etag"]}"'
        return data

    # --- Channels & Examples (CH-01) ---
    @router.post("/channels", status_code=201)
    def create_channel(body: CreateChannelRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.channels_uc.create_channel(
            name=body.name,
            platform=body.platform,
            external_channel_id=body.external_channel_id,
            profile=body.profile,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.get("/channels")
    def list_channels() -> dict[str, Any]:
        c: AppContainer = app.state.container
        return {"channels": c.channels_repo.list_channels()}

    @router.get("/channels/{channel_id}")
    def get_channel(channel_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.channels_repo.get_channel(channel_id)

    @router.post("/channels/{channel_id}/examples", status_code=201)
    def add_channel_example(channel_id: str, body: CreateExampleRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.channels_uc.import_example(
            channel_id=channel_id,
            source_type=body.source_type,
            source_ref=body.source_ref,
            observed_at=body.observed_at,
            rights_basis=body.rights_basis,
            metadata=body.metadata,
        )

    @router.get("/channels/{channel_id}/examples")
    def list_channel_examples(channel_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return {"examples": c.channels_repo.list_examples(channel_id)}

    # --- Channel DNA Analysis & ChannelSkill Versions (CH-02) ---
    @router.post("/channels/{channel_id}/analysis-runs", status_code=202)
    def trigger_channel_analysis(
        channel_id: str,
        body: TriggerAnalysisRequest | None = None,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        req = body or TriggerAnalysisRequest()
        return c.channels_uc.enqueue_channel_analysis(
            channel_id=channel_id,
            idempotency_key=idempotency_key or "",
            model_id=req.model_id,
        )

    @router.get("/channels/{channel_id}/observations")
    def list_channel_observations(
        channel_id: str,
        run_id: str | None = Query(default=None),
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        items = c.channels_repo.list_observations(channel_id, run_id=run_id)
        return {
            "observations": items,
            "observed": [x for x in items if x["kind"] == "observed"],
            "inferred": [x for x in items if x["kind"] == "inferred"],
        }

    @router.get("/channels/{channel_id}/jobs")
    def list_channel_jobs(channel_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        c.channels_repo.get_channel(channel_id)
        return {"jobs": c.queue_repo.list_channel_jobs(channel_id)}

    @router.get("/channels/{channel_id}/skill-versions")
    def list_skill_versions(channel_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return {"skill_versions": c.channels_repo.list_skill_versions(channel_id)}

    @router.post("/channels/{channel_id}/skill-versions", status_code=201)
    def create_skill_version(
        channel_id: str,
        body: CreateSkillVersionRequest,
        response: Response,
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        sk = c.channels_uc.create_skill_version(
            channel_id=channel_id,
            base_version_id=body.base_version_id,
            rules=body.rules,
            evidence=body.evidence,
        )
        response.headers["ETag"] = f'"{sk["etag"]}"'
        return sk

    @router.get("/skill-versions/{skill_version_id}")
    def get_skill_version(skill_version_id: str, response: Response) -> dict[str, Any]:
        c: AppContainer = app.state.container
        sk = c.channels_repo.get_skill_version(skill_version_id)
        response.headers["ETag"] = f'"{sk["etag"]}"'
        return sk

    @router.patch("/skill-versions/{skill_version_id}")
    def patch_skill_version(
        skill_version_id: str,
        body: PatchSkillVersionRequest,
        response: Response,
        if_match: str | None = Header(default=None, alias="If-Match"),
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        etag = body.expected_etag or (if_match.strip().strip('"') if if_match else None)
        sk = c.channels_uc.update_skill_draft(
            skill_version_id=skill_version_id,
            rules=body.rules,
            evidence=body.evidence,
            expected_etag=etag,
        )
        response.headers["ETag"] = f'"{sk["etag"]}"'
        return sk

    @router.post("/skill-versions/{skill_version_id}/approve")
    def approve_skill_version(
        skill_version_id: str,
        body: ApproveSkillVersionRequest,
        response: Response,
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        sk = c.channels_uc.approve_skill_version(
            skill_version_id=skill_version_id,
            expected_version=body.expected_version,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )
        response.headers["ETag"] = f'"{sk["etag"]}"'
        return sk

    # --- Video Projects, Script Revisions & Script Approval (SPEC_02) ---
    @router.post("/projects", status_code=201)
    def create_project(body: CreateProjectRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.projects_uc.create_project(
            channel_id=body.channel_id,
            skill_version_id=body.skill_version_id,
            topic=body.topic,
            reference_notes=body.reference_notes,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.get("/projects")
    def list_projects(channel_id: str | None = Query(default=None)) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return {"projects": c.projects_repo.list_projects(channel_id=channel_id)}

    @router.get("/projects/{project_id}")
    def get_project(project_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.projects_repo.get_project(project_id)

    @router.get("/projects/{project_id}/jobs")
    def list_project_jobs(project_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        c.projects_repo.get_project(project_id)
        return {"jobs": c.queue_repo.list_project_jobs(project_id)}

    @router.get("/projects/{project_id}/script-revisions")
    def list_script_revisions(project_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return {"script_revisions": c.projects_repo.list_script_revisions(project_id)}

    @router.post("/projects/{project_id}/script-runs", status_code=202)
    def trigger_script_run(
        project_id: str,
        body: TriggerScriptRunRequest | None = None,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        req = body or TriggerScriptRunRequest()
        return c.projects_uc.enqueue_script_generation(
            project_id=project_id,
            idempotency_key=idempotency_key or "",
            guidance_note=req.guidance_note,
            model_id=req.model_id,
        )

    @router.post("/projects/{project_id}/script-revisions", status_code=201)
    def create_script_revision(
        project_id: str,
        body: CreateScriptRevisionRequest,
        response: Response,
        if_match: str | None = Header(default=None, alias="If-Match"),
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        expected = body.expected_revision if body.expected_revision is not None else _parse_if_match_version(if_match)
        created = c.projects_uc.save_manual_script_revision(
            project_id=project_id,
            script=body.script,
            storyboard=body.storyboard,
            claims=body.claims,
            expected_revision=expected,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )
        response.headers["ETag"] = f'"{created["etag"]}"'
        return created

    @router.post("/projects/{project_id}/metadata-revisions", status_code=201)
    def create_metadata_revision(
        project_id: str,
        body: CreateMetadataRevisionRequest,
        response: Response,
        if_match: str | None = Header(default=None, alias="If-Match"),
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        expected = body.expected_revision if body.expected_revision is not None else _parse_if_match_version(if_match)
        created = c.projects_uc.save_metadata_revision(
            project_id=project_id,
            metadata=MetadataDraftPayload(
                title=body.title,
                description=body.description,
                tags=body.tags,
            ),
            expected_revision=expected,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )
        response.headers["ETag"] = f'"{created["etag"]}"'
        return created

    @router.post("/projects/{project_id}/script-approval")
    def post_script_approval(
        project_id: str,
        body: ScriptApprovalRequest,
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.projects_uc.decide_script_approval(
            project_id=project_id,
            script_revision_id=body.script_revision_id,
            decision=body.decision,
            note=body.note,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    # --- SPEC_03: Production, FFmpeg Render, Technical/Rights QA, Final Approval & Export ---
    @router.post("/projects/{project_id}/assets", status_code=201)
    async def upload_project_asset(
        project_id: str,
        file: UploadFile = File(...),
        kind: str = Form(...),
        rights_basis: str = Form(...),
        source_note: str = Form(default=""),
        bind_scene_sequence: int | None = Form(default=None),
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        data = await file.read()
        return c.production_uc.upload_project_asset(
            project_id=project_id,
            filename=file.filename or "upload.bin",
            content_type=file.content_type or "application/octet-stream",
            data=data,
            kind=kind,
            rights_basis=rights_basis,
            source_note=source_note,
            bind_scene_sequence=bind_scene_sequence,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.get("/projects/{project_id}/assets")
    def list_project_assets(project_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        c.projects_repo.get_project(project_id)
        return {"assets": c.production_repo.list_project_assets(project_id)}

    @router.post("/projects/{project_id}/manifests", status_code=202)
    def trigger_manifest_preparation(
        project_id: str,
        body: TriggerManifestRequest | None = None,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        req = body or TriggerManifestRequest()
        return c.production_uc.enqueue_manifest_preparation(
            project_id=project_id,
            idempotency_key=idempotency_key or "",
            template_id=req.template_id,
            regenerate_sequences=req.regenerate_sequences,
        )

    @router.get("/projects/{project_id}/manifests")
    def list_project_manifests(project_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        c.projects_repo.get_project(project_id)
        return {"manifests": c.production_repo.list_manifests(project_id)}

    @router.post("/projects/{project_id}/renders", status_code=202)
    def trigger_render(
        project_id: str,
        body: TriggerRenderRequest,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.production_uc.enqueue_render(
            project_id=project_id,
            manifest_id=body.manifest_id,
            idempotency_key=idempotency_key or "",
        )

    @router.get("/projects/{project_id}/artifacts")
    def list_project_artifacts(project_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        c.projects_repo.get_project(project_id)
        return {"artifacts": c.production_repo.list_render_artifacts(project_id)}

    @router.get("/projects/{project_id}/artifacts/{artifact_id}/stream")
    def stream_project_artifact(project_id: str, artifact_id: str) -> FileResponse:
        c: AppContainer = app.state.container
        artifact = c.production_repo.get_render_artifact(artifact_id)
        if artifact["project_id"] != project_id:
            raise ConflictDomainError("artifact_project_mismatch", "Artifact belongs to another project.")
        mp4_path = c.file_store.resolve_safe_relative(str(artifact["relative_path"]))
        return FileResponse(mp4_path, media_type="video/mp4", filename=f"{artifact_id}.mp4")

    @router.get("/projects/{project_id}/artifacts/{artifact_id}/thumbnail")
    def stream_project_artifact_thumbnail(project_id: str, artifact_id: str) -> FileResponse:
        c: AppContainer = app.state.container
        artifact = c.production_repo.get_render_artifact(artifact_id)
        if artifact["project_id"] != project_id:
            raise ConflictDomainError("artifact_project_mismatch", "Artifact belongs to another project.")
        if not artifact.get("thumbnail_relative_path"):
            raise ConflictDomainError("thumbnail_missing", "Artifact has no extracted thumbnail.")
        thumb_path = c.file_store.resolve_safe_relative(str(artifact["thumbnail_relative_path"]))
        return FileResponse(thumb_path, media_type="image/png", filename=f"{artifact_id}_thumb.png")

    @router.post("/projects/{project_id}/final-approval")
    def post_final_approval(project_id: str, body: FinalApprovalRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.production_uc.decide_final_approval(
            project_id=project_id,
            render_artifact_id=body.render_artifact_id,
            render_hash=body.render_hash,
            metadata_revision=body.metadata_revision,
            decision=body.decision,
            qa_confirmed=body.qa_confirmed,
            note=body.note,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.post("/projects/{project_id}/export")
    def export_project_package(project_id: str, body: ExportPackageRequest) -> Response:
        c: AppContainer = app.state.container
        zip_bytes, _ = c.production_uc.build_export_package(
            project_id=project_id,
            render_artifact_id=body.render_artifact_id,
        )
        return Response(
            content=zip_bytes,
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="muse_export_{project_id}.zip"'},
        )

    # --- SPEC_04: YouTube OAuth 2.0, Resumable Publish & Reconciliation ---
    @router.post("/channels/{channel_id}/oauth/start")
    def start_channel_oauth(channel_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.publishing_uc.start_channel_oauth(channel_id=channel_id)

    @router.get("/channels/oauth/callback", response_model=None)
    def complete_channel_oauth_fixed_redirect(
        request: Request,
        code: str = Query(...),
        state: str = Query(...),
    ) -> Response | dict[str, Any]:
        c: AppContainer = app.state.container
        connected = c.publishing_uc.complete_channel_oauth_by_state(
            code=code,
            state=state,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )
        accept = (request.headers.get("accept") or "").lower()
        if "text/html" in accept:
            origins = c.config.parsed_cors_origins()
            studio_base = origins[0].rstrip("/") if origins else "http://127.0.0.1:5173"
            return RedirectResponse(url=f"{studio_base}/channels/{connected['id']}", status_code=302)
        return connected

    @router.get("/channels/{channel_id}/oauth/callback")
    def complete_channel_oauth(
        channel_id: str,
        code: str = Query(...),
        state: str = Query(...),
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.publishing_uc.complete_channel_oauth(
            channel_id=channel_id,
            code=code,
            state=state,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.post("/projects/{project_id}/publish", status_code=202)
    def post_project_publish(
        project_id: str,
        body: PublishVideoRequest,
        idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.publishing_uc.enqueue_publish(
            project_id=project_id,
            approval_id=body.approval_id,
            privacy_status=body.privacy_status,
            publish_at=body.publish_at,
            idempotency_key=idempotency_key or "",
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.put("/projects/{project_id}/bgm")
    def put_project_bgm(project_id: str, body: SetProjectBgmRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.production_uc.set_project_bgm(
            project_id=project_id,
            bgm_asset_id=body.bgm_asset_id,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.post("/channels/{channel_id}/sync-owned-videos")
    def post_sync_owned_videos(channel_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.publishing_uc.sync_owned_channel_videos(channel_id=channel_id)

    @router.post("/projects/{project_id}/sync-youtube-analytics")
    def post_sync_youtube_analytics(project_id: str, body: SyncYouTubeMetricsRequest | None = None) -> dict[str, Any]:
        c: AppContainer = app.state.container
        req = body or SyncYouTubeMetricsRequest()
        return c.p1_uc.sync_youtube_metrics_for_project(project_id=project_id, age_hours=req.age_hours)

    @router.get("/projects/{project_id}/publish-attempts")
    def list_publish_attempts(project_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        c.projects_repo.get_project(project_id)
        return {"attempts": c.publishing_repo.list_project_attempts_public(project_id)}

    @router.post("/publish-attempts/{attempt_id}/reconcile", status_code=202)
    def post_reconcile_attempt(attempt_id: str, body: ReconcilePublishRequest | None = None) -> dict[str, Any]:
        c: AppContainer = app.state.container
        req = body or ReconcilePublishRequest()
        return c.publishing_uc.reconcile_attempt(
            attempt_id=attempt_id,
            operator_resolution=req.operator_resolution,
            external_id=req.external_id,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    # --- SPEC_05: P1 Market Research, Opportunity Scoring, Strategy, Analytics & Learning ---
    @router.post("/channels/{channel_id}/research-runs", status_code=201)
    def post_research_run(channel_id: str, body: CreateResearchRunRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.p1_uc.run_research_ingestion(
            channel_id=channel_id,
            items=[item.model_dump() for item in body.items],
        )

    @router.get("/channels/{channel_id}/findings")
    def get_channel_findings(channel_id: str, run_id: str | None = Query(default=None)) -> dict[str, Any]:
        c: AppContainer = app.state.container
        c.channels_repo.get_channel(channel_id)
        return {"findings": c.p1_repo.list_channel_findings(channel_id, run_id=run_id)}

    @router.post("/channels/{channel_id}/opportunity-scores")
    def post_opportunity_score(channel_id: str, body: EvaluateOpportunityScoreRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.p1_uc.evaluate_opportunity_score(
            channel_id=channel_id,
            components=body.components,
        )

    @router.get("/channels/{channel_id}/strategy-versions")
    def get_strategy_versions(channel_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        c.channels_repo.get_channel(channel_id)
        return {"strategy_versions": c.p1_repo.list_strategy_versions(channel_id)}

    @router.post("/channels/{channel_id}/strategy-versions", status_code=201)
    def post_strategy_version(channel_id: str, body: CreateStrategyVersionRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.p1_uc.create_strategy_version(
            channel_id=channel_id,
            rules=body.rules.model_dump() if body.rules else None,
            clone_from_version_id=body.clone_from_version_id,
        )

    @router.post("/strategy-versions/{strategy_version_id}/approve")
    def post_approve_strategy_version(strategy_version_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.p1_repo.approve_strategy_version(
            strategy_version_id=strategy_version_id,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.post("/strategy-versions/{strategy_version_id}/calendar-entries", status_code=201)
    def post_calendar_entry(strategy_version_id: str, body: CreateCalendarEntryRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.p1_uc.add_calendar_entry(
            strategy_version_id=strategy_version_id,
            topic=body.topic,
            planned_at=body.planned_at,
        )

    @router.get("/strategy-versions/{strategy_version_id}/calendar-entries")
    def get_calendar_entries(strategy_version_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        c.p1_repo.get_strategy_version(strategy_version_id)
        return {"calendar_entries": c.p1_repo.list_calendar_entries(strategy_version_id)}

    @router.post("/calendar-entries/{entry_id}/create-project", status_code=201)
    def post_create_project_from_calendar(entry_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.p1_uc.create_project_from_calendar_entry(
            entry_id=entry_id,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.post("/projects/{project_id}/analytics-snapshots", status_code=201)
    def post_project_analytics_snapshots(project_id: str, body: SyncAnalyticsSnapshotsRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.p1_uc.sync_project_analytics(
            project_id=project_id,
            external_post_id=body.external_post_id,
            age_hours=body.age_hours,
            metrics=[m.model_dump() for m in body.metrics],
            source=body.source,
            collected_at=body.collected_at,
        )

    @router.get("/projects/{project_id}/analytics-snapshots")
    def get_project_analytics_snapshots(project_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.p1_uc.get_project_analytics(project_id)

    @router.post("/channels/{channel_id}/learning-runs", status_code=201)
    def post_channel_learning_run(channel_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.p1_uc.run_channel_learning(channel_id=channel_id)

    @router.get("/channels/{channel_id}/recommendations")
    def get_channel_recommendations(channel_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        c.channels_repo.get_channel(channel_id)
        return {"recommendations": c.p1_repo.list_recommendations(channel_id)}

    @router.post("/recommendations/{recommendation_id}/decision")
    def post_recommendation_decision(recommendation_id: str, body: RecommendationDecisionRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.p1_uc.decide_recommendation(
            recommendation_id=recommendation_id,
            decision=body.decision,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    # --- Durable Jobs & SPEC_06 Operations Center (OP-01) ---
    @router.get("/jobs/{job_id}")
    def get_job(job_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.queue_repo.get_job(job_id)

    @router.post("/jobs/{job_id}/cancel")
    def cancel_job(job_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.queue_repo.cancel_job(
            job_id=job_id,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.post("/jobs/{job_id}/retry")
    def retry_job(job_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.ops_uc.retry_job(
            job_id=job_id,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.get("/operations/jobs")
    def list_operations_jobs(
        status: str | None = Query(default=None),
        limit: int = Query(default=50, ge=1, le=200),
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return {"jobs": c.ops_uc.list_all_jobs(status=status, limit=limit)}

    @router.get("/operations/usage")
    def get_operations_usage(limit: int = Query(default=50, ge=1, le=200)) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.ops_uc.get_usage_ledger(limit=limit)

    @router.get("/operations/audit-events")
    def list_operations_audit_events(limit: int = Query(default=100, ge=1, le=300)) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return {"events": c.ops_uc.list_audit_events(limit=limit)}

    @router.post("/operations/backups", status_code=201)
    def post_operations_backup(body: CreateBackupRequest | None = None) -> dict[str, Any]:
        c: AppContainer = app.state.container
        req = body or CreateBackupRequest()
        return c.ops_uc.create_backup(
            label=req.label,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.get("/operations/backups")
    def get_operations_backups() -> dict[str, Any]:
        c: AppContainer = app.state.container
        return {"backups": c.ops_uc.list_backups()}

    @router.post("/operations/backups/{backup_id}/verify")
    def post_verify_backup(backup_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.ops_uc.verify_backup(backup_id=backup_id)

    @router.post("/operations/gc")
    def post_operations_gc() -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.ops_uc.run_lease_safe_gc()

    # --- SPEC_08: Workflow Pack Studio & Offline A/B Eval ---
    @router.get("/workflows")
    def list_workflows() -> dict[str, Any]:
        c: AppContainer = app.state.container
        return {"workflows": c.wf_tuning_uc.list_workflows()}

    @router.put("/workflows/{workflow_id}/tunables")
    def put_workflow_tunables(workflow_id: str, body: UpdateWorkflowTunablesRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.wf_tuning_uc.save_tunable_override(
            workflow_id=workflow_id,
            tunables=body.tunables,
            note=body.note,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.delete("/workflows/{workflow_id}/tunables")
    def delete_workflow_tunables(workflow_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.wf_tuning_uc.reset_tunables_to_default(
            workflow_id=workflow_id,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.post("/workflows/eval-runs", status_code=201)
    def post_workflow_eval_run(body: RunWorkflowAbEvalRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.wf_tuning_uc.run_ab_eval(
            channel_id=body.channel_id,
            workflow_id=body.workflow_id,
            candidate_tunables=body.candidate_tunables,
            topics=body.topics,
        )

    @router.get("/channels/{channel_id}/workflow-evals")
    def get_channel_workflow_evals(channel_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        c.channels_repo.get_channel(channel_id)
        return {"eval_runs": c.wf_tuning_uc.list_eval_runs(channel_id)}

    # --- SPEC_10: Global Asset Library & Reference-Safe Delete ---
    @router.get("/assets")
    def list_global_assets(
        channel_id: str | None = Query(default=None),
        project_id: str | None = Query(default=None),
        kind: str | None = Query(default=None),
        limit: int = Query(default=100, ge=1, le=300),
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return {
            "assets": c.production_repo.list_global_assets(
                channel_id=channel_id,
                project_id=project_id,
                kind=kind,
                limit=limit,
            )
        }

    @router.delete("/assets/{asset_id}")
    def delete_asset(asset_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.production_uc.delete_asset_safely(
            asset_id=asset_id,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    # --- SPEC_11: AI Topic & 3-Second Hook Ideation ---
    @router.post("/channels/{channel_id}/idea-proposals", status_code=201)
    def post_channel_idea_proposals(
        channel_id: str,
        body: GenerateIdeaProposalsRequest | None = None,
    ) -> dict[str, Any]:
        c: AppContainer = app.state.container
        req = body or GenerateIdeaProposalsRequest()
        proposals = c.ideation_uc.generate_idea_proposals(
            channel_id=channel_id,
            count=req.count,
            focus_note=req.focus_note,
            model_id=req.model_id,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )
        return {"proposals": proposals}

    @router.get("/channels/{channel_id}/idea-proposals")
    def get_channel_idea_proposals(channel_id: str, limit: int = Query(default=30, ge=1, le=100)) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return {"proposals": c.ideation_uc.list_idea_proposals(channel_id, limit=limit)}

    @router.post("/idea-proposals/{proposal_id}/create-project", status_code=201)
    def post_create_project_from_idea_proposal(proposal_id: str) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.ideation_uc.create_project_from_proposal(
            proposal_id=proposal_id,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    # --- SPEC_13: Operator Notification Webhooks & Telegram Alerts ---
    @router.get("/operations/notifications/settings")
    def get_notification_settings() -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.notification_service.get_settings_public()

    @router.put("/operations/notifications/settings")
    def put_notification_settings(body: UpdateNotificationSettingsRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.notification_service.update_settings(
            enabled=body.enabled,
            channel_type=body.channel_type,
            telegram_chat_id=body.telegram_chat_id,
            events=body.events,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.post("/operations/notifications/test")
    def post_test_notification() -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.notification_service.send_test_notification()

    @router.get("/operations/notifications/deliveries")
    def get_notification_deliveries(limit: int = Query(default=30, ge=1, le=100)) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return {"deliveries": c.notification_service.list_deliveries(limit=limit)}

    # --- SPEC_14: Zero-Token Smart Video Editor, Long-to-Shorts Clipper & Pexels Stock B-Roll ---
    @router.post("/smart-edit/highlight-scan")
    def post_smart_edit_highlight_scan(body: HighlightScanRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.smart_edit_uc.scan_highlights_zero_token(
            transcript_text=body.transcript_text,
            min_sec=body.min_sec,
            max_sec=body.max_sec,
            max_clips=body.max_clips,
        )

    @router.post("/projects/{project_id}/stock-broll/fetch", status_code=201)
    def post_fetch_project_stock_broll(project_id: str, body: FetchStockBrollRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.smart_edit_uc.fetch_stock_broll_to_project(
            project_id=project_id,
            query=body.query,
            kind=body.kind,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    @router.post("/projects/{project_id}/smart-edit/render", status_code=201)
    def post_smart_edit_render(project_id: str, body: SmartEditRenderRequest) -> dict[str, Any]:
        c: AppContainer = app.state.container
        return c.smart_edit_uc.render_zero_token_smart_edit(
            project_id=project_id,
            primary_asset_id=body.primary_asset_id,
            secondary_asset_id=body.secondary_asset_id,
            layout_mode=body.layout_mode,
            clip_start_ms=body.clip_start_ms,
            clip_end_ms=body.clip_end_ms,
            trim_silence=body.trim_silence,
            normalize_lufs=body.normalize_lufs,
            subtitle_text=body.subtitle_text,
            actor_id=LOCAL_OPERATOR_ACTOR_ID,
            correlation_id=correlation_id_ctx.get(),
        )

    app.include_router(router)
    return app


def create_default_dev_app() -> FastAPI:
    """Entrypoint factory (`uvicorn muse.api.app:create_default_dev_app --factory`)."""
    import os

    embed = os.environ.get("MUSE_EMBED_WORKER", "1") == "1"
    return create_app(start_embedded_worker=embed)
