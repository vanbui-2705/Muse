export type ProviderKey = "meta" | "tts" | "youtube" | "notify" | "pexels";
export type SecretSource = "secret_store" | "env" | "none";
export type VerificationStatus = "unverified" | "ok" | "failed";
export type RightsBasis = "owned_channel_manual" | "owned_channel_api" | "user_created";
export type ExampleSourceType = "manual_url" | "manual_text" | "owned_api_video" | "uploaded_file";
export type ObservationKind = "observed" | "inferred";
export type ConfidenceLevel = "high" | "medium" | "low" | "unknown";
export type SkillStatus = "draft" | "approved" | "retired";
export type JobStatus = "queued" | "leased" | "retry_wait" | "succeeded" | "failed" | "cancelled";

export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    correlation_id: string;
    retryable: boolean;
  };
}

export interface HealthStatus {
  db_ok: boolean;
  media_root_ok: boolean;
  worker_recent_heartbeat: boolean;
  disk_free_bytes?: number;
  storage_used_bytes?: number;
  llm_backend: string;
  image_backend?: string;
  tts_backend?: string;
  youtube_backend?: string;
}

export interface ProviderConfigStatus {
  provider: ProviderKey;
  configured: boolean;
  source: SecretSource;
  writable: boolean;
  models: string[];
  verification_status: VerificationStatus;
  last_verified_at: string | null;
}

export interface BudgetSettings {
  per_project_minor: number;
  per_run_minor: number;
  currency: string;
  version: number;
  etag: string;
}

export interface RuntimeBackendsSettings {
  llm_backend: "fake" | "gemini" | "openai" | "meta";
  llm_model: string;
  image_backend: "fake" | "gemini" | "openai" | "meta";
  tts_backend: "fake" | "windows_sapi" | "google_cloud_tts" | "openai_tts";
  tts_voice_name: string;
  youtube_backend: "fake" | "official";
  youtube_client_id: string;
  oauth_redirect_uri?: string;
  version?: number;
}

export interface ChannelProfile {
  niche: string;
  language: string;
  goals: string;
  target_audience_hint: string;
}

export interface ChannelSkillSummary {
  id: string;
  version: number;
  status: SkillStatus;
  approved_at?: string | null;
  updated_at?: string;
}

export interface Channel {
  id: string;
  name: string;
  platform: "youtube";
  external_channel_id: string | null;
  status: "local" | "connected" | "disabled";
  profile: ChannelProfile;
  examples_count: number;
  latest_approved_skill: ChannelSkillSummary | null;
  latest_skill: ChannelSkillSummary | null;
  created_at: string;
}

export interface ChannelExample {
  id: string;
  channel_id: string;
  source_type: ExampleSourceType;
  source_ref: string;
  observed_at: string;
  rights_basis: RightsBasis;
  metadata: {
    title: string;
    description?: string | null;
    transcript_or_script?: string | null;
    duration_seconds?: number | null;
  };
  created_at: string;
}

export interface ChannelObservation {
  id: string;
  channel_id: string;
  run_id: string | null;
  example_id: string;
  field: string;
  kind: ObservationKind;
  confidence: ConfidenceLevel | null;
  value: {
    field: string;
    summary: string;
    supporting_example_ids: string[];
    uncertainty_note?: string;
  };
  created_at: string;
}

export interface ChannelSkillRulesV1 {
  schema_version: 1;
  language: string;
  target_format: {
    aspect_ratio: "9:16";
    duration_seconds_min: number;
    duration_seconds_max: number;
  };
  audience_persona: {
    summary: string;
    basis: ObservationKind;
  };
  topic_boundaries: {
    allowed_pillars: string[];
    forbidden_topics: string[];
  };
  hook_rules: {
    max_opening_seconds: number;
    preferred_patterns: string[];
  };
  script_structure: string[];
  voice_and_tone: {
    style: string;
    forbidden_phrases: string[];
  };
  visual_rules: {
    style_prompt_prefix: string;
    subtitle_placement: "safe_center_lower_third" | "center_middle";
  };
  claim_and_qa_policy: {
    require_source_for_numeric_claims: boolean;
    require_human_fact_check: boolean;
  };
}

export interface ChannelSkillEvidence {
  observation_ids: string[];
  example_ids: string[];
  operator_authored: boolean;
  notes: string;
}

export interface ChannelSkillVersion {
  id: string;
  channel_id: string;
  version: number;
  status: SkillStatus;
  rules: ChannelSkillRulesV1;
  evidence: ChannelSkillEvidence;
  workflow_meta: Record<string, unknown>;
  approved_by: string | null;
  approved_at: string | null;
  created_at: string;
  updated_at: string;
  etag: string;
}

export interface JobRecord {
  id: string;
  run_id: string;
  step_id: string;
  step: string;
  kind: string;
  status: JobStatus;
  progress: number;
  attempt: number;
  max_attempts: number;
  available_at: string;
  error_code: string | null;
  error_message: string | null;
  output_refs: Array<Record<string, unknown>>;
  workflow_id: string | null;
  workflow_version: string | null;
  channel_id: string | null;
  created_at: string;
  updated_at: string;
}

export type ProjectStatus =
  | "draft"
  | "script_review"
  | "production"
  | "final_review"
  | "approved"
  | "publishing"
  | "published"
  | "publish_unknown"
  | "failed"
  | "cancelled";

export type AssetMode = "generate_image" | "manual_upload";
export type ApprovalStatus = "approved" | "rejected" | "invalidated";
export type TemplateId = "shorts_kenburns_clean_v1" | "shorts_static_clean_v1";
export type PrivacyStatus = "private" | "unlisted" | "public";
export type OperatorResolution = "confirmed_absent" | "confirmed_present";

export interface ScriptSceneItem {
  sequence: number;
  section: string;
  narration_text: string;
  on_screen_caption_hint: string;
  estimated_seconds: number;
}

export interface ScriptPayloadV1 {
  schema_version: 1;
  hook_text: string;
  estimated_total_duration_seconds: number;
  scenes: ScriptSceneItem[];
}

export interface StoryboardSceneItem {
  sequence: number;
  visual_intent: string;
  asset_mode: AssetMode;
}

export interface ClaimItem {
  claim_id: string;
  scene_sequence: number;
  statement: string;
  requires_source: boolean;
  source_ref: string | null;
  operator_verified: boolean;
  verification_note: string;
}

export interface ScriptRubricScore {
  hook_retention?: number;
  spoken_naturalness_vi?: number;
  visual_voice_sync?: number;
  claim_honesty?: number;
  weighted_score?: number;
  passed?: boolean;
  feedback?: string;
  operator_edited?: boolean;
}

export interface ScriptRevision {
  id: string;
  project_id: string;
  revision: number;
  etag: string;
  script: ScriptPayloadV1;
  storyboard: StoryboardSceneItem[];
  claims: ClaimItem[];
  rubric: ScriptRubricScore;
  workflow_meta: Record<string, unknown>;
  created_at: string;
}

export interface MetadataRevision {
  id: string;
  revision: number;
  metadata: {
    title: string;
    description: string;
    tags: string[];
  };
  sha256: string;
  etag: string;
  created_at: string;
}

export interface ScriptApprovalInfo {
  approval_id: string;
  script_revision_id: string;
  status: ApprovalStatus;
  note: string;
  actor_id: string;
  decided_at: string;
}

export interface SceneMediaBinding {
  sequence: number;
  visual_asset_id: string | null;
  audio_asset_id: string | null;
  duration_ms: number | null;
  updated_at: string;
}

export interface MediaAssetRecord {
  id: string;
  project_id: string | null;
  kind: string;
  relative_path: string;
  sha256: string;
  size_bytes: number;
  mime: string;
  rights_basis: string;
  provenance: Record<string, unknown>;
  duration_ms?: number | null;
  created_at: string;
}

export interface VideoManifestRecord {
  id: string;
  project_id?: string;
  revision: number;
  script_revision_id: string;
  sha256: string;
  manifest: {
    schema_version: 1;
    template_id: TemplateId;
    scenes: Array<{
      sequence: number;
      start_ms: number;
      duration_ms: number;
      visual_asset_id: string;
      motion_preset: string;
    }>;
    subtitle_cues: Array<{
      index: number;
      start_ms: number;
      end_ms: number;
      text: string;
    }>;
  };
  created_at: string;
}

export interface QaReportRecord {
  id: string;
  status: "passed" | "failed";
  technical: {
    passed: boolean;
    width: number;
    height: number;
    video_codec: string;
    audio_codec: string;
    expected_duration_ms: number;
    actual_duration_ms: number;
    drift_ms: number;
    checks: Record<string, boolean>;
  };
  rights: {
    all_rights_verified: boolean;
    assets: Array<{ asset_id: string; rights_basis: string }>;
  };
  content: {
    script_approved: boolean;
    verified_claims_count: number;
    unverified_claims_count: number;
    spent_minor: number;
  };
  created_at: string;
}

export interface RenderArtifactRecord {
  id: string;
  project_id?: string;
  manifest_id: string;
  asset_id: string;
  thumbnail_asset_id?: string | null;
  thumbnail_url?: string | null;
  size_bytes?: number;
  render_hash: string;
  qa_status: "pending" | "passed" | "failed";
  qa_report: QaReportRecord | null;
  stream_url: string;
  created_at: string;
}

export interface FinalApprovalInfo {
  approval_id: string;
  render_artifact_id: string;
  render_hash: string;
  metadata_revision: number | null;
  status: ApprovalStatus;
  note: string;
  actor_id: string;
  decided_at: string;
}

export interface PublishAttemptRecord {
  id: string;
  project_id?: string;
  approval_id: string;
  operation_key?: string;
  privacy_status: PrivacyStatus;
  publish_at?: string | null;
  status: "pending" | "uploading" | "unknown" | "published" | "failed" | "cancelled";
  reconciliation_required: boolean;
  has_resumable_session?: boolean;
  external_id: string | null;
  remote_url: string | null;
  error_code: string | null;
  error_message: string | null;
  created_at?: string;
  updated_at: string;
}

export interface VideoProject {
  id: string;
  channel_id: string;
  channel_name: string;
  skill_version_id: string;
  skill_version: number | null;
  skill_rules: ChannelSkillRulesV1 | null;
  topic: string;
  reference_notes: string;
  bgm_asset_id?: string | null;
  status: ProjectStatus;
  current_script_revision_id: string | null;
  current_script_revision: ScriptRevision | null;
  metadata_revision: number;
  current_metadata: MetadataRevision | null;
  script_approval: ScriptApprovalInfo | null;
  scene_bindings?: SceneMediaBinding[];
  latest_manifest?: VideoManifestRecord | null;
  latest_render_artifact?: RenderArtifactRecord | null;
  final_approval?: FinalApprovalInfo | null;
  latest_publish_attempt?: PublishAttemptRecord | null;
  spent_minor: number;
  created_at: string;
  updated_at: string;
}

// --- SPEC_05: P1 Intelligence, Strategy, Analytics & Learning ---
export interface OpportunityScoreResult {
  weights_version: string;
  total_score: number;
  confidence: "low" | "medium" | "high";
  missing_components: string[];
  available_weight_ratio: number;
  explanation: string;
  breakdown: Record<
    string,
    {
      status: "available" | "missing";
      raw_score: number | null;
      weight: number;
      weighted_contribution: number | null;
    }
  >;
}

export interface ResearchFindingRecord {
  id: string;
  run_id: string;
  dedup_key: string;
  source_ref: string;
  rights_basis: string;
  observed_at: string;
  normalized: {
    title: string;
    topic_summary: string;
    platform: string;
  };
  score: OpportunityScoreResult | null;
  availability: "available" | "partial" | "error";
}

export interface StrategyVersionRecord {
  id: string;
  channel_id: string;
  version: number;
  status: "draft" | "approved" | "retired";
  rules: {
    content_pillars: string[];
    target_cadence_per_week: number;
    pillar_mix_pct: Record<string, number>;
    kpi_targets: string[];
    notes: string;
  };
  approved_by: string | null;
  approved_at: string | null;
  created_at: string;
}

export interface CalendarEntryRecord {
  id: string;
  strategy_version_id: string;
  channel_id: string;
  topic: string;
  planned_at: string;
  status: "draft" | "approved" | "cancelled";
  project_id: string | null;
  created_at: string;
}

export interface AnalyticsSnapshotRecord {
  id: string;
  project_id: string | null;
  platform: string;
  external_post_id: string;
  age_hours: number;
  metric_name: string;
  value: number | null;
  unit: string;
  collected_at: string;
  source: string;
  availability: "available" | "missing" | "error";
  error_code: string | null;
}

export interface CohortMetricAggregate {
  sample_size_n: number;
  mean: number | null;
  missing_count: number;
  error_count: number;
  unit: string;
}

export interface LearningRecommendationRecord {
  id: string;
  channel_id: string;
  confidence: "low" | "medium" | "high";
  status: "draft" | "reviewed" | "accepted" | "rejected";
  evidence: {
    cohort_window: string;
    sample_size_n: number;
    excluded_immature_posts_under_24h: number;
    framing: string;
    metrics_snapshot: Record<string, CohortMetricAggregate>;
  };
  proposed_change: {
    target: string;
    summary: string;
    proposed_skill_rules: Record<string, unknown>;
  };
  created_skill_draft_id: string | null;
  created_at: string;
}

// --- SPEC_06: Operations Center (OP-01) ---
export interface UsageLedgerSummary {
  total_estimated_minor: number;
  total_billed_minor: number;
  by_provider: Array<{
    provider: string;
    model: string;
    unit: string;
    calls_count: number;
    total_minor: number;
  }>;
  by_project: Array<{
    project_id: string;
    total_minor: number;
    calls_count: number;
  }>;
  recent_calls: Array<Record<string, unknown>>;
}

export interface AuditEventRecord {
  id: string;
  entity_type: string;
  entity_id: string;
  action: string;
  actor_id: string;
  correlation_id: string;
  details: Record<string, unknown>;
  created_at: string;
}

export interface BackupRecord {
  backup_id: string;
  label: string;
  created_at: string;
  db_bytes: number;
  media_files_count: number;
  manifest_sha256: string;
}

export interface BackupVerifyResult {
  backup_id: string;
  verified: boolean;
  sqlite_integrity_ok: boolean;
  restored_table_counts: Record<string, number>;
  verified_files_count: number;
  mismatches: string[];
}

// --- SPEC_08..10: Workflow Pack Studio, A/B Eval & Global Asset Library ---
export interface WorkflowPackInfo {
  workflow_id: string;
  version: string;
  sha256: string;
  source: string;
  override_version: number | null;
  default_tunables: Record<string, unknown>;
  active_tunables: Record<string, unknown>;
}

export interface WorkflowEvalTopicResult {
  topic: string;
  baseline: {
    estimated_seconds: number;
    within_skill_duration: boolean;
    rubric_score: number;
    rubric_passed: boolean;
    cost_minor: number;
  };
  candidate: {
    estimated_seconds: number;
    within_skill_duration: boolean;
    rubric_score: number;
    rubric_passed: boolean;
    cost_minor: number;
  };
}

export interface WorkflowEvalRunRecord {
  eval_id: string;
  workflow_id: string;
  channel_id: string;
  recommendation: "adopt_candidate" | "keep_baseline";
  baseline_tunables?: Record<string, unknown>;
  candidate_tunables?: Record<string, unknown>;
  summary: {
    baseline_pass_rate: string;
    candidate_pass_rate: string;
    topics: WorkflowEvalTopicResult[];
  };
  created_at: string;
}

export interface GlobalAssetRecord extends MediaAssetRecord {
  channel_id: string | null;
  project_topic: string | null;
  ref_count: number;
  deletable: boolean;
}

// --- SPEC_11 & SPEC_13: Topic Ideation & Operator Notifications ---
export interface TopicIdeaProposal {
  id: string;
  channel_id: string;
  skill_version_id: string;
  strategy_version_id: string | null;
  title: string;
  hook_opening: string;
  content_pillar: string;
  rationale: string;
  estimated_fit_score: number;
  created_project_id: string | null;
  created_at: string;
}

export interface NotificationSettingsPublic {
  enabled: boolean;
  channel_type: "webhook" | "telegram";
  telegram_chat_id: string;
  events: string[];
  secret_configured: boolean;
  secret_source: SecretSource;
  secret_writable: boolean;
}

export interface NotificationDeliveryRecord {
  id: string;
  event_kind: string;
  channel_type: "webhook" | "telegram";
  status: "sent" | "failed" | "skipped";
  entity_id: string;
  summary: string;
  error_message: string | null;
  created_at: string;
}

// --- SPEC_14: Zero-Token Smart Video Editor, Long-to-Shorts Clipper & Stock B-Roll ---
export type ReframeLayoutMode = "blur_canvas_16x9" | "split_top_bottom" | "center_crop";

export interface HighlightCandidate {
  start_ms: number;
  end_ms: number;
  duration_seconds: number;
  hook_preview: string;
  transcript_excerpt: string;
  score: number;
  reasons: string[];
}

export interface HighlightScanResult {
  ai_tokens_used: number;
  total_cues_parsed: number;
  highlights: HighlightCandidate[];
  cues: Array<{ index: number; start_ms: number; end_ms: number; text: string }>;
}

export interface SmartEditRenderResult {
  artifact: RenderArtifactRecord;
  stats: {
    input_duration_ms: number;
    output_duration_ms: number;
    silences_removed_count: number;
  };
  ai_tokens_used: number;
}
