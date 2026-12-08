from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from muse.domains.channels import (
    ChannelExampleMetadata,
    ChannelProfile,
    ChannelSkillEvidence,
    ChannelSkillRulesV1,
    ExampleSourceType,
    RightsBasis,
)
from muse.domains.content import (
    ApprovalDecision,
    ClaimItem,
    ScriptPayloadV1,
    StoryboardSceneItem,
)
from muse.domains.p1_growth import (
    MetricName,
    RecommendationDecision,
    SnapshotAvailability,
    SnapshotSource,
    StrategyRulesV1,
)
from muse.domains.production import TemplateId
from muse.domains.publishing import OperatorResolution, PrivacyStatus


class CredentialUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    secret: str = Field(min_length=1, max_length=4096)


class VerifyProviderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_minimal_call: bool = True


class BudgetUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    per_project_minor: int = Field(ge=0)
    per_run_minor: int = Field(ge=0)
    currency: str = Field(default="USD", min_length=3, max_length=3)
    expected_version: int | None = None


class CreateChannelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=200)
    platform: Literal["youtube"] = "youtube"
    external_channel_id: str | None = Field(default=None, max_length=120)
    profile: ChannelProfile = Field(default_factory=ChannelProfile)


class CreateExampleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_type: ExampleSourceType
    source_ref: str = Field(min_length=1, max_length=1000)
    observed_at: str = Field(min_length=4, max_length=64)
    rights_basis: RightsBasis
    metadata: ChannelExampleMetadata


class TriggerAnalysisRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    model_id: str | None = Field(default=None, max_length=120)


class CreateSkillVersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base_version_id: str | None = Field(default=None, max_length=80)
    rules: ChannelSkillRulesV1 | None = None
    evidence: ChannelSkillEvidence | None = None


class PatchSkillVersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rules: ChannelSkillRulesV1
    evidence: ChannelSkillEvidence
    expected_etag: str | None = None


class ApproveSkillVersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expected_version: int = Field(ge=1)


class CreateProjectRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel_id: str = Field(min_length=1, max_length=80)
    skill_version_id: str = Field(min_length=1, max_length=80)
    topic: str = Field(min_length=1, max_length=500)
    reference_notes: str = Field(default="", max_length=5000)


class TriggerScriptRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    guidance_note: str = Field(default="", max_length=2000)
    model_id: str | None = Field(default=None, max_length=120)


class CreateScriptRevisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    script: ScriptPayloadV1
    storyboard: list[StoryboardSceneItem] = Field(min_length=1, max_length=30)
    claims: list[ClaimItem] = Field(default_factory=list, max_length=50)
    expected_revision: int | None = Field(default=None, ge=0)


class CreateMetadataRevisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=100)
    description: str = Field(default="", max_length=5000)
    tags: list[str] = Field(default_factory=list, max_length=15)
    expected_revision: int | None = Field(default=None, ge=1)


class ScriptApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    script_revision_id: str = Field(min_length=1, max_length=80)
    decision: ApprovalDecision
    note: str = Field(default="", max_length=1000)


# --- SPEC_03: Production, Render, QA, Final Approval & Export ---
class TriggerManifestRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    template_id: TemplateId = "shorts_kenburns_clean_v1"
    regenerate_sequences: list[int] = Field(default_factory=list, max_length=30)


class TriggerRenderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    manifest_id: str = Field(min_length=1, max_length=80)


class FinalApprovalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    render_artifact_id: str = Field(min_length=1, max_length=80)
    render_hash: str = Field(min_length=64, max_length=64)
    metadata_revision: int = Field(ge=1)
    decision: ApprovalDecision
    qa_confirmed: bool = True
    note: str = Field(default="", max_length=1000)


class ExportPackageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    render_artifact_id: str = Field(min_length=1, max_length=80)


# --- SPEC_04: YouTube OAuth, Publish & Reconciliation ---
class PublishVideoRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    approval_id: str = Field(min_length=1, max_length=80)
    privacy_status: PrivacyStatus = "private"
    publish_at: str | None = Field(default=None, max_length=64)


class SetProjectBgmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    bgm_asset_id: str | None = Field(default=None, max_length=80)


class CreateBackupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    label: str = Field(default="", max_length=120)


class SyncYouTubeMetricsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    age_hours: int = Field(default=48, ge=0, le=87_600)


# --- SPEC_08: Workflow Pack Tunables & Offline A/B Eval ---
class UpdateWorkflowTunablesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tunables: dict[str, Any]
    note: str = Field(default="", max_length=300)


class RunWorkflowAbEvalRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    channel_id: str = Field(min_length=1, max_length=80)
    workflow_id: str = Field(default="wf-03-shorts-script-and-storyboard", max_length=120)
    candidate_tunables: dict[str, Any]
    topics: list[str] = Field(min_length=1, max_length=5)


class ReconcilePublishRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operator_resolution: OperatorResolution | None = None
    external_id: str | None = Field(default=None, max_length=120)


# --- SPEC_05: P1 Intelligence, Scoring, Strategy, Analytics & Learning ---
class ResearchFindingInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    source_ref: str = Field(min_length=1, max_length=1000)
    rights_basis: str = Field(min_length=1, max_length=120)
    observed_at: str | None = Field(default=None, max_length=64)
    platform: str = Field(default="youtube", max_length=40)
    external_item_id: str | None = Field(default=None, max_length=120)
    title: str = Field(default="", max_length=200)
    topic_summary: str = Field(default="", max_length=500)
    components: dict[str, float | None] | None = None


class CreateResearchRunRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ResearchFindingInput] = Field(min_length=1, max_length=100)


class EvaluateOpportunityScoreRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    components: dict[str, float | None]


class CreateStrategyVersionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rules: StrategyRulesV1 | None = None
    clone_from_version_id: str | None = Field(default=None, max_length=80)


class CreateCalendarEntryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    topic: str = Field(min_length=3, max_length=500)
    planned_at: str = Field(min_length=4, max_length=64)


class AnalyticsMetricInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    metric_name: MetricName
    availability: SnapshotAvailability
    value: float | None = None
    unit: str | None = Field(default=None, max_length=40)
    error_code: str | None = Field(default=None, max_length=120)


class SyncAnalyticsSnapshotsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    external_post_id: str = Field(min_length=1, max_length=120)
    age_hours: int = Field(ge=0, le=87_600)
    source: SnapshotSource = "manual_import"
    collected_at: str | None = Field(default=None, max_length=64)
    metrics: list[AnalyticsMetricInput] = Field(min_length=1, max_length=20)


class RecommendationDecisionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: RecommendationDecision


# --- SPEC_11 & SPEC_13: Topic Ideation & Operator Notifications ---
class GenerateIdeaProposalsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    count: int = Field(default=3, ge=1, le=5)
    focus_note: str = Field(default="", max_length=200)
    model_id: str = Field(default="muse-spark-1.3", max_length=80)


class UpdateNotificationSettingsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    channel_type: Literal["webhook", "telegram"] = "webhook"
    telegram_chat_id: str = Field(default="", max_length=120)
    events: list[str] | None = None


class UpdateRuntimeBackendsRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    llm_backend: Literal["fake", "meta", "openai", "gemini"] = "fake"
    llm_model: str = Field(default="", max_length=120)
    image_backend: Literal["fake", "meta", "openai", "gemini"] = "fake"
    tts_backend: Literal["fake", "windows_sapi", "google_cloud_tts", "openai_tts"] = "fake"
    tts_voice_name: str = Field(default="vi-VN-Neural2-D", max_length=120)
    youtube_backend: Literal["fake", "official"] = "fake"
    youtube_client_id: str = Field(default="", max_length=240)


# --- SPEC_14: Zero-Token Smart Video Editor, Highlight Clipper & Stock B-Roll ---
class HighlightScanRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    transcript_text: str = Field(min_length=5, max_length=250_000)
    min_sec: int | None = Field(default=None, ge=5, le=85)
    max_sec: int | None = Field(default=None, ge=10, le=90)
    max_clips: int | None = Field(default=None, ge=1, le=10)


class FetchStockBrollRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    query: str = Field(min_length=2, max_length=120)
    kind: Literal["video", "image"] = "image"


class SmartEditRenderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    primary_asset_id: str = Field(min_length=1, max_length=80)
    secondary_asset_id: str | None = Field(default=None, max_length=80)
    layout_mode: Literal["blur_canvas_16x9", "split_top_bottom", "center_crop"] = "blur_canvas_16x9"
    clip_start_ms: int | None = Field(default=None, ge=0)
    clip_end_ms: int | None = Field(default=None, ge=100)
    trim_silence: bool = True
    normalize_lufs: bool = True
    subtitle_text: str = Field(default="", max_length=100_000)
