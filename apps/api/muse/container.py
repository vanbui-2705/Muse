from __future__ import annotations

from dataclasses import dataclass

from muse.application.operations_use_cases import OperationsUseCases
from muse.application.p1_use_cases import P1GrowthUseCases
from muse.application.production_use_cases import ProductionUseCases
from muse.application.project_use_cases import ProjectsAndScriptsUseCases
from muse.application.publishing_use_cases import PublishingUseCases
from muse.application.use_cases import ChannelsAndSkillsUseCases, SettingsUseCases
from muse.application.workflow_loader import WorkflowPackLoader
from muse.config import AppConfig
from muse.infrastructure.db.p1_repositories import P1Repository
from muse.infrastructure.db.production_repositories import ProductionRepository
from muse.infrastructure.db.project_repositories import ProjectsAndApprovalsRepository
from muse.infrastructure.db.publishing_repositories import PublishingRepository
from muse.infrastructure.db.repositories import (
    AuditRepository,
    ChannelsRepository,
    JobQueueRepository,
    SettingsRepository,
)
from muse.infrastructure.db.sqlite_conn import SqliteDatabase
from muse.infrastructure.media.ffmpeg_tools import FfprobeInspector, SafeFfmpegRenderer
from muse.infrastructure.providers.llm_adapters import (
    ChannelAnalysisLlmPort,
    FakeChannelAnalysisLlmAdapter,
    MetaChannelAnalysisLlmAdapter,
)
from muse.infrastructure.providers.media_adapters import (
    MediaSynthesisPort,
    MetaImageAndConfigurableTtsAdapter,
)
from muse.infrastructure.providers.youtube_adapters import (
    FakeYouTubePublishAdapter,
    OfficialYouTubeDataApiAdapter,
    YouTubePublishPort,
)
from muse.infrastructure.secrets.secret_store import (
    InMemorySecretBackend,
    SecretBackendPort,
    SecretStoreService,
    Win32CredManSecretBackend,
)
from muse.infrastructure.storage.managed_fs import ManagedFileStore
from muse.worker.engine import WorkerEngine


@dataclass
class AppContainer:
    config: AppConfig
    db: SqliteDatabase
    file_store: ManagedFileStore
    secret_store: SecretStoreService
    audit_repo: AuditRepository
    settings_repo: SettingsRepository
    channels_repo: ChannelsRepository
    projects_repo: ProjectsAndApprovalsRepository
    production_repo: ProductionRepository
    publishing_repo: PublishingRepository
    p1_repo: P1Repository
    queue_repo: JobQueueRepository
    workflow_loader: WorkflowPackLoader
    ffprobe: FfprobeInspector
    ffmpeg_renderer: SafeFfmpegRenderer
    llm_adapter: ChannelAnalysisLlmPort
    media_adapter: MediaSynthesisPort
    youtube_adapter: YouTubePublishPort
    settings_uc: SettingsUseCases
    channels_uc: ChannelsAndSkillsUseCases
    projects_uc: ProjectsAndScriptsUseCases
    production_uc: ProductionUseCases
    publishing_uc: PublishingUseCases
    p1_uc: P1GrowthUseCases
    ops_uc: OperationsUseCases
    worker: WorkerEngine


def build_container(
    config: AppConfig | None = None,
    *,
    secret_backend_override: SecretBackendPort | None = None,
    env_override: dict[str, str] | None = None,
    llm_adapter_override: ChannelAnalysisLlmPort | None = None,
    media_adapter_override: MediaSynthesisPort | None = None,
    youtube_adapter_override: YouTubePublishPort | None = None,
) -> AppContainer:
    cfg = config or AppConfig()
    db = SqliteDatabase(cfg.sqlite_path, busy_timeout_ms=cfg.sqlite_busy_timeout_ms)
    db.apply_migrations(cfg.migrations_dir)

    file_store = ManagedFileStore(cfg.storage_root, max_upload_bytes=cfg.max_upload_bytes)

    if secret_backend_override is not None:
        sec_backend = secret_backend_override
    elif cfg.secret_backend == "memory":
        sec_backend = InMemorySecretBackend()
    else:
        sec_backend = Win32CredManSecretBackend()

    secret_store = SecretStoreService(sec_backend, env_override=env_override)

    audit_repo = AuditRepository(db)
    settings_repo = SettingsRepository(db, audit_repo)
    channels_repo = ChannelsRepository(db, audit_repo)
    projects_repo = ProjectsAndApprovalsRepository(db, audit_repo)
    production_repo = ProductionRepository(db, audit_repo)
    publishing_repo = PublishingRepository(db, audit_repo)
    p1_repo = P1Repository(db, audit_repo)
    queue_repo = JobQueueRepository(db, audit_repo)
    workflow_loader = WorkflowPackLoader(cfg.workflows_dir)

    ffprobe = FfprobeInspector(cfg.ffprobe_bin)
    ffmpeg_renderer = SafeFfmpegRenderer(
        cfg.ffmpeg_bin,
        timeout_seconds=float(cfg.render_timeout_seconds),
    )

    if llm_adapter_override is not None:
        llm_adapter = llm_adapter_override
    elif cfg.llm_backend == "meta":
        llm_adapter = MetaChannelAnalysisLlmAdapter(secret_store, base_url=cfg.meta_base_url)
    else:
        llm_adapter = FakeChannelAnalysisLlmAdapter()

    if media_adapter_override is not None:
        media_adapter = media_adapter_override
    else:
        media_adapter = MetaImageAndConfigurableTtsAdapter(
            secret_store,
            image_backend=cfg.image_backend,
            tts_backend=cfg.tts_backend,
            meta_base_url=cfg.meta_base_url,
            tts_voice_name=cfg.tts_voice_name,
            openai_tts_base_url=cfg.openai_tts_base_url,
        )

    if youtube_adapter_override is not None:
        youtube_adapter = youtube_adapter_override
    elif cfg.youtube_backend == "official":
        youtube_adapter = OfficialYouTubeDataApiAdapter(
            client_id=cfg.youtube_client_id,
            client_secret=cfg.youtube_client_secret,
        )
    else:
        youtube_adapter = FakeYouTubePublishAdapter()

    settings_uc = SettingsUseCases(
        secret_store=secret_store,
        settings_repo=settings_repo,
        audit_repo=audit_repo,
        queue_repo=queue_repo,
        llm_adapter=llm_adapter,
    )
    channels_uc = ChannelsAndSkillsUseCases(
        channels_repo=channels_repo,
        queue_repo=queue_repo,
        settings_repo=settings_repo,
        workflow_loader=workflow_loader,
        default_max_attempts=cfg.job_default_max_attempts,
    )
    projects_uc = ProjectsAndScriptsUseCases(
        projects_repo=projects_repo,
        channels_repo=channels_repo,
        queue_repo=queue_repo,
        settings_repo=settings_repo,
        workflow_loader=workflow_loader,
        default_max_attempts=cfg.job_default_max_attempts,
    )
    production_uc = ProductionUseCases(
        production_repo=production_repo,
        projects_repo=projects_repo,
        channels_repo=channels_repo,
        queue_repo=queue_repo,
        settings_repo=settings_repo,
        workflow_loader=workflow_loader,
        file_store=file_store,
        ffprobe=ffprobe,
        max_video_duration_ms=cfg.max_video_duration_ms,
        default_max_attempts=cfg.job_default_max_attempts,
    )
    publishing_uc = PublishingUseCases(
        publishing_repo=publishing_repo,
        production_repo=production_repo,
        projects_repo=projects_repo,
        channels_repo=channels_repo,
        queue_repo=queue_repo,
        secret_store=secret_store,
        youtube_adapter=youtube_adapter,
        file_store=file_store,
        workflow_loader=workflow_loader,
        redirect_uri=cfg.youtube_redirect_uri,
    )
    p1_uc = P1GrowthUseCases(
        p1_repo=p1_repo,
        channels_repo=channels_repo,
        projects_repo=projects_repo,
        projects_uc=projects_uc,
        publishing_uc=publishing_uc,
        workflow_loader=workflow_loader,
    )
    ops_uc = OperationsUseCases(
        db=db,
        file_store=file_store,
        queue_repo=queue_repo,
        audit_repo=audit_repo,
        publishing_repo=publishing_repo,
    )
    worker = WorkerEngine(
        queue_repo=queue_repo,
        channels_repo=channels_repo,
        projects_repo=projects_repo,
        production_repo=production_repo,
        publishing_repo=publishing_repo,
        publishing_uc=publishing_uc,
        settings_repo=settings_repo,
        workflow_loader=workflow_loader,
        llm_adapter=llm_adapter,
        media_adapter=media_adapter,
        youtube_adapter=youtube_adapter,
        ffprobe=ffprobe,
        ffmpeg_renderer=ffmpeg_renderer,
        file_store=file_store,
        max_video_duration_ms=cfg.max_video_duration_ms,
        lease_seconds=cfg.job_lease_seconds,
        heartbeat_seconds=cfg.job_heartbeat_seconds,
        poll_interval_ms=cfg.worker_poll_interval_ms,
    )

    return AppContainer(
        config=cfg,
        db=db,
        file_store=file_store,
        secret_store=secret_store,
        audit_repo=audit_repo,
        settings_repo=settings_repo,
        channels_repo=channels_repo,
        projects_repo=projects_repo,
        production_repo=production_repo,
        publishing_repo=publishing_repo,
        p1_repo=p1_repo,
        queue_repo=queue_repo,
        workflow_loader=workflow_loader,
        ffprobe=ffprobe,
        ffmpeg_renderer=ffmpeg_renderer,
        llm_adapter=llm_adapter,
        media_adapter=media_adapter,
        youtube_adapter=youtube_adapter,
        settings_uc=settings_uc,
        channels_uc=channels_uc,
        projects_uc=projects_uc,
        production_uc=production_uc,
        publishing_uc=publishing_uc,
        p1_uc=p1_uc,
        ops_uc=ops_uc,
        worker=worker,
    )
