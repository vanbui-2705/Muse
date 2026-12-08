import type {
  AnalyticsSnapshotRecord,
  ApiErrorEnvelope,
  AuditEventRecord,
  BackupRecord,
  BackupVerifyResult,
  BudgetSettings,
  CalendarEntryRecord,
  Channel,
  ChannelExample,
  ChannelObservation,
  ChannelProfile,
  ChannelSkillEvidence,
  ChannelSkillRulesV1,
  ChannelSkillVersion,
  ClaimItem,
  CohortMetricAggregate,
  ExampleSourceType,
  FinalApprovalInfo,
  HealthStatus,
  JobRecord,
  LearningRecommendationRecord,
  MediaAssetRecord,
  MetadataRevision,
  OperatorResolution,
  OpportunityScoreResult,
  PrivacyStatus,
  ProviderConfigStatus,
  ProviderKey,
  PublishAttemptRecord,
  RenderArtifactRecord,
  ResearchFindingRecord,
  RightsBasis,
  ScriptApprovalInfo,
  ScriptPayloadV1,
  ScriptRevision,
  StoryboardSceneItem,
  StrategyVersionRecord,
  TemplateId,
  UsageLedgerSummary,
  VideoManifestRecord,
  VideoProject,
} from "./types";

const API_BASE = (import.meta.env.VITE_MUSE_API_BASE_URL as string | undefined) || "http://127.0.0.1:8000/api/v1";
const API_ORIGIN = API_BASE.replace(/\/api\/v1\/?$/, "");

export class MuseApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly correlationId: string;
  readonly retryable: boolean;

  constructor(opts: { code: string; message: string; status: number; correlationId: string; retryable: boolean }) {
    super(opts.message);
    this.name = "MuseApiError";
    this.code = opts.code;
    this.status = opts.status;
    this.correlationId = opts.correlationId;
    this.retryable = opts.retryable;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers || {});
  if (init?.body && !(init.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, { ...init, headers });
  } catch {
    throw new MuseApiError({
      code: "network_unreachable",
      message: "Không kết nối được Muse Core API (127.0.0.1:8000). Hãy kiểm tra tiến trình backend.",
      status: 0,
      correlationId: "client_offline",
      retryable: true,
    });
  }

  if (!response.ok) {
    let parsed: ApiErrorEnvelope | null = null;
    try {
      parsed = (await response.json()) as ApiErrorEnvelope;
    } catch {
      parsed = null;
    }
    throw new MuseApiError({
      code: parsed?.error?.code || `http_${response.status}`,
      message: parsed?.error?.message || `Yêu cầu thất bại với mã HTTP ${response.status}.`,
      status: response.status,
      correlationId: parsed?.error?.correlation_id || response.headers.get("X-Correlation-Id") || "unknown",
      retryable: Boolean(parsed?.error?.retryable),
    });
  }

  return (await response.json()) as T;
}

export const museApi = {
  resolveStreamUrl: (streamPath: string) =>
    streamPath.startsWith("http") ? streamPath : `${API_ORIGIN}${streamPath}`,

  getHealth: () => requestJson<HealthStatus>("/health"),

  listProviders: () => requestJson<{ providers: ProviderConfigStatus[] }>("/settings/providers"),

  saveProviderCredential: (provider: ProviderKey, secret: string) =>
    requestJson<ProviderConfigStatus>(`/settings/providers/${provider}/credentials`, {
      method: "PUT",
      body: JSON.stringify({ secret }),
    }),

  deleteProviderCredential: (provider: ProviderKey) =>
    requestJson<ProviderConfigStatus>(`/settings/providers/${provider}/credentials`, {
      method: "DELETE",
    }),

  verifyProvider: (provider: ProviderKey) =>
    requestJson<ProviderConfigStatus>(`/settings/providers/${provider}/verify`, {
      method: "POST",
      body: JSON.stringify({ confirm_minimal_call: true }),
    }),

  getBudgets: () => requestJson<BudgetSettings>("/settings/budgets"),

  getRuntimeBackends: () =>
    requestJson<import("./types").RuntimeBackendsSettings>("/settings/runtime-backends"),

  saveRuntimeBackends: (payload: Omit<import("./types").RuntimeBackendsSettings, "oauth_redirect_uri" | "version">) =>
    requestJson<import("./types").RuntimeBackendsSettings>("/settings/runtime-backends", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  saveBudgets: (payload: {
    per_project_minor: number;
    per_run_minor: number;
    currency: string;
    expected_version?: number;
  }) =>
    requestJson<BudgetSettings>("/settings/budgets", {
      method: "PUT",
      headers: payload.expected_version !== undefined ? { "If-Match": `"budgets-v${payload.expected_version}"` } : {},
      body: JSON.stringify(payload),
    }),

  listChannels: () => requestJson<{ channels: Channel[] }>("/channels"),

  createChannel: (payload: {
    name: string;
    platform: "youtube";
    external_channel_id?: string | null;
    profile: ChannelProfile;
  }) =>
    requestJson<Channel>("/channels", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getChannel: (channelId: string) => requestJson<Channel>(`/channels/${channelId}`),

  listExamples: (channelId: string) => requestJson<{ examples: ChannelExample[] }>(`/channels/${channelId}/examples`),

  addExample: (
    channelId: string,
    payload: {
      source_type: ExampleSourceType;
      source_ref: string;
      observed_at: string;
      rights_basis: RightsBasis;
      metadata: {
        title: string;
        description?: string;
        transcript_or_script?: string;
        duration_seconds?: number | null;
      };
    }
  ) =>
    requestJson<ChannelExample>(`/channels/${channelId}/examples`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  triggerChannelAnalysis: (channelId: string, idempotencyKey: string, modelId?: string) =>
    requestJson<{ job_id: string; run_id: string; status: string; status_url: string }>(
      `/channels/${channelId}/analysis-runs`,
      {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: JSON.stringify(modelId ? { model_id: modelId } : {}),
      }
    ),

  listObservations: (channelId: string, runId?: string) =>
    requestJson<{
      observations: ChannelObservation[];
      observed: ChannelObservation[];
      inferred: ChannelObservation[];
    }>(`/channels/${channelId}/observations${runId ? `?run_id=${encodeURIComponent(runId)}` : ""}`),

  listChannelJobs: (channelId: string) => requestJson<{ jobs: JobRecord[] }>(`/channels/${channelId}/jobs`),

  listSkillVersions: (channelId: string) =>
    requestJson<{ skill_versions: ChannelSkillVersion[] }>(`/channels/${channelId}/skill-versions`),

  getSkillVersion: (skillVersionId: string) => requestJson<ChannelSkillVersion>(`/skill-versions/${skillVersionId}`),

  createSkillDraft: (
    channelId: string,
    payload: { base_version_id?: string; rules?: ChannelSkillRulesV1; evidence?: ChannelSkillEvidence }
  ) =>
    requestJson<ChannelSkillVersion>(`/channels/${channelId}/skill-versions`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  patchSkillDraft: (
    skillVersionId: string,
    payload: { rules: ChannelSkillRulesV1; evidence: ChannelSkillEvidence; expected_etag: string }
  ) =>
    requestJson<ChannelSkillVersion>(`/skill-versions/${skillVersionId}`, {
      method: "PATCH",
      headers: { "If-Match": `"${payload.expected_etag}"` },
      body: JSON.stringify(payload),
    }),

  approveSkillVersion: (skillVersionId: string, expectedVersion: number) =>
    requestJson<ChannelSkillVersion>(`/skill-versions/${skillVersionId}/approve`, {
      method: "POST",
      body: JSON.stringify({ expected_version: expectedVersion }),
    }),

  getJob: (jobId: string) => requestJson<JobRecord>(`/jobs/${jobId}`),

  cancelJob: (jobId: string) =>
    requestJson<JobRecord>(`/jobs/${jobId}/cancel`, {
      method: "POST",
    }),

  listProjects: (channelId?: string) =>
    requestJson<{ projects: VideoProject[] }>(
      `/projects${channelId ? `?channel_id=${encodeURIComponent(channelId)}` : ""}`
    ),

  createProject: (payload: {
    channel_id: string;
    skill_version_id: string;
    topic: string;
    reference_notes?: string;
  }) =>
    requestJson<VideoProject>("/projects", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getProject: (projectId: string) => requestJson<VideoProject>(`/projects/${projectId}`),

  listProjectJobs: (projectId: string) => requestJson<{ jobs: JobRecord[] }>(`/projects/${projectId}/jobs`),

  listScriptRevisions: (projectId: string) =>
    requestJson<{ script_revisions: ScriptRevision[] }>(`/projects/${projectId}/script-revisions`),

  triggerScriptRun: (projectId: string, idempotencyKey: string, guidanceNote?: string) =>
    requestJson<{ job_id: string; run_id: string; status: string; status_url: string }>(
      `/projects/${projectId}/script-runs`,
      {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: JSON.stringify({ guidance_note: guidanceNote || "" }),
      }
    ),

  saveScriptRevision: (
    projectId: string,
    payload: {
      script: ScriptPayloadV1;
      storyboard: StoryboardSceneItem[];
      claims: ClaimItem[];
      expected_revision: number;
    }
  ) =>
    requestJson<ScriptRevision>(`/projects/${projectId}/script-revisions`, {
      method: "POST",
      headers: { "If-Match": `"srev-${payload.expected_revision}"` },
      body: JSON.stringify(payload),
    }),

  saveMetadataRevision: (
    projectId: string,
    payload: {
      title: string;
      description: string;
      tags: string[];
      expected_revision: number;
    }
  ) =>
    requestJson<MetadataRevision>(`/projects/${projectId}/metadata-revisions`, {
      method: "POST",
      headers: { "If-Match": `"mrev-${payload.expected_revision}"` },
      body: JSON.stringify(payload),
    }),

  decideScriptApproval: (
    projectId: string,
    payload: { script_revision_id: string; decision: "approve" | "reject"; note?: string }
  ) =>
    requestJson<ScriptApprovalInfo>(`/projects/${projectId}/script-approval`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  // --- SPEC_03: Production, FFmpeg Render, QA, Final Approval & Export ---
  listProjectAssets: (projectId: string) =>
    requestJson<{ assets: MediaAssetRecord[] }>(`/projects/${projectId}/assets`),

  uploadProjectAsset: (projectId: string, formData: FormData) =>
    requestJson<MediaAssetRecord>(`/projects/${projectId}/assets`, {
      method: "POST",
      body: formData,
    }),

  triggerManifestPreparation: (
    projectId: string,
    idempotencyKey: string,
    payload?: { template_id?: TemplateId; regenerate_sequences?: number[] }
  ) =>
    requestJson<{ job_id: string; run_id: string; status: string; status_url: string }>(
      `/projects/${projectId}/manifests`,
      {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: JSON.stringify(payload || {}),
      }
    ),

  listManifests: (projectId: string) =>
    requestJson<{ manifests: VideoManifestRecord[] }>(`/projects/${projectId}/manifests`),

  triggerRender: (projectId: string, manifestId: string, idempotencyKey: string) =>
    requestJson<{ job_id: string; run_id: string; status: string; status_url: string }>(
      `/projects/${projectId}/renders`,
      {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: JSON.stringify({ manifest_id: manifestId }),
      }
    ),

  listArtifacts: (projectId: string) =>
    requestJson<{ artifacts: RenderArtifactRecord[] }>(`/projects/${projectId}/artifacts`),

  decideFinalApproval: (
    projectId: string,
    payload: {
      render_artifact_id: string;
      render_hash: string;
      metadata_revision: number;
      decision: "approve" | "reject";
      qa_confirmed: boolean;
      note?: string;
    }
  ) =>
    requestJson<FinalApprovalInfo>(`/projects/${projectId}/final-approval`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  exportPackageBlob: async (projectId: string, renderArtifactId: string): Promise<Blob> => {
    const resp = await fetch(`${API_BASE}/projects/${projectId}/export`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ render_artifact_id: renderArtifactId }),
    });
    if (!resp.ok) {
      throw new MuseApiError({
        code: `export_http_${resp.status}`,
        message: "Không thể đóng gói bản xuất MP4.",
        status: resp.status,
        correlationId: resp.headers.get("X-Correlation-Id") || "unknown",
        retryable: false,
      });
    }
    return resp.blob();
  },

  // --- SPEC_04: YouTube OAuth, Publish & Reconciliation ---
  startChannelOAuth: (channelId: string) =>
    requestJson<{ authorization_url: string; state: string; mode?: "fake" | "official" }>(`/channels/${channelId}/oauth/start`, {
      method: "POST",
    }),

  completeChannelOAuth: (channelId: string, code: string, state: string) =>
    requestJson<Channel>(
      `/channels/${channelId}/oauth/callback?code=${encodeURIComponent(code)}&state=${encodeURIComponent(state)}`
    ),

  publishProject: (
    projectId: string,
    idempotencyKey: string,
    payload: { approval_id: string; privacy_status: PrivacyStatus; publish_at?: string | null }
  ) =>
    requestJson<{
      attempt_id: string;
      job_id?: string;
      status: string;
      publish_at?: string | null;
      reconciliation_required: boolean;
    }>(
      `/projects/${projectId}/publish`,
      {
        method: "POST",
        headers: { "Idempotency-Key": idempotencyKey },
        body: JSON.stringify(payload),
      }
    ),

  setProjectBgm: (projectId: string, bgmAssetId: string | null) =>
    requestJson<VideoProject>(`/projects/${projectId}/bgm`, {
      method: "PUT",
      body: JSON.stringify({ bgm_asset_id: bgmAssetId }),
    }),

  syncOwnedChannelVideos: (channelId: string) =>
    requestJson<{ imported_count: number; skipped_duplicate_count: number }>(`/channels/${channelId}/sync-owned-videos`, {
      method: "POST",
    }),

  syncYouTubeAnalytics: (projectId: string, ageHours = 48) =>
    requestJson<{
      snapshots: AnalyticsSnapshotRecord[];
      cohort_summary: Record<string, Record<string, CohortMetricAggregate>>;
    }>(`/projects/${projectId}/sync-youtube-analytics`, {
      method: "POST",
      body: JSON.stringify({ age_hours: ageHours }),
    }),

  listPublishAttempts: (projectId: string) =>
    requestJson<{ attempts: PublishAttemptRecord[] }>(`/projects/${projectId}/publish-attempts`),

  reconcilePublishAttempt: (
    attemptId: string,
    payload?: { operator_resolution?: OperatorResolution; external_id?: string }
  ) =>
    requestJson<Record<string, unknown>>(`/publish-attempts/${attemptId}/reconcile`, {
      method: "POST",
      body: JSON.stringify(payload || {}),
    }),

  // --- SPEC_05: P1 Research, Scoring, Strategy, Analytics & Learning ---
  runResearchIngestion: (
    channelId: string,
    items: Array<{
      source_ref: string;
      rights_basis: string;
      observed_at?: string;
      title?: string;
      topic_summary?: string;
      external_item_id?: string;
      components?: Record<string, number | null>;
    }>
  ) =>
    requestJson<{
      inserted_count: number;
      deduplicated_count: number;
      findings: ResearchFindingRecord[];
    }>(`/channels/${channelId}/research-runs`, {
      method: "POST",
      body: JSON.stringify({ items }),
    }),

  listChannelFindings: (channelId: string) =>
    requestJson<{ findings: ResearchFindingRecord[] }>(`/channels/${channelId}/findings`),

  evaluateOpportunityScore: (channelId: string, components: Record<string, number | null>) =>
    requestJson<OpportunityScoreResult>(`/channels/${channelId}/opportunity-scores`, {
      method: "POST",
      body: JSON.stringify({ components }),
    }),

  listStrategyVersions: (channelId: string) =>
    requestJson<{ strategy_versions: StrategyVersionRecord[] }>(`/channels/${channelId}/strategy-versions`),

  createStrategyVersion: (
    channelId: string,
    payload: {
      rules?: {
        content_pillars: string[];
        target_cadence_per_week: number;
        notes?: string;
      };
      clone_from_version_id?: string;
    }
  ) =>
    requestJson<StrategyVersionRecord>(`/channels/${channelId}/strategy-versions`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  approveStrategyVersion: (strategyVersionId: string) =>
    requestJson<StrategyVersionRecord>(`/strategy-versions/${strategyVersionId}/approve`, {
      method: "POST",
    }),

  listCalendarEntries: (strategyVersionId: string) =>
    requestJson<{ calendar_entries: CalendarEntryRecord[] }>(
      `/strategy-versions/${strategyVersionId}/calendar-entries`
    ),

  createCalendarEntry: (strategyVersionId: string, payload: { topic: string; planned_at: string }) =>
    requestJson<CalendarEntryRecord>(`/strategy-versions/${strategyVersionId}/calendar-entries`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  createProjectFromCalendarEntry: (entryId: string) =>
    requestJson<VideoProject>(`/calendar-entries/${entryId}/create-project`, {
      method: "POST",
    }),

  syncAnalyticsSnapshots: (
    projectId: string,
    payload: {
      external_post_id: string;
      age_hours: number;
      metrics: Array<{
        metric_name: string;
        availability: "available" | "missing" | "error";
        value?: number | null;
      }>;
    }
  ) =>
    requestJson<{
      snapshots: AnalyticsSnapshotRecord[];
      cohort_summary: Record<string, Record<string, CohortMetricAggregate>>;
    }>(`/projects/${projectId}/analytics-snapshots`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getProjectAnalytics: (projectId: string) =>
    requestJson<{
      snapshots: AnalyticsSnapshotRecord[];
      cohort_summary: Record<string, Record<string, CohortMetricAggregate>>;
    }>(`/projects/${projectId}/analytics-snapshots`),

  runChannelLearning: (channelId: string) =>
    requestJson<{
      cohort_summary: Record<string, Record<string, CohortMetricAggregate>>;
      recommendations: LearningRecommendationRecord[];
    }>(`/channels/${channelId}/learning-runs`, {
      method: "POST",
    }),

  listRecommendations: (channelId: string) =>
    requestJson<{ recommendations: LearningRecommendationRecord[] }>(`/channels/${channelId}/recommendations`),

  decideRecommendation: (recommendationId: string, decision: "accept_as_draft" | "reject") =>
    requestJson<{
      recommendation: LearningRecommendationRecord;
      created_skill_draft: ChannelSkillVersion | null;
    }>(`/recommendations/${recommendationId}/decision`, {
      method: "POST",
      body: JSON.stringify({ decision }),
    }),

  // --- SPEC_06: Operations Center (OP-01) ---
  retryJob: (jobId: string) =>
    requestJson<JobRecord>(`/jobs/${jobId}/retry`, {
      method: "POST",
    }),

  listOperationsJobs: (status?: string) =>
    requestJson<{ jobs: JobRecord[] }>(
      `/operations/jobs${status ? `?status=${encodeURIComponent(status)}` : ""}`
    ),

  getOperationsUsage: () => requestJson<UsageLedgerSummary>("/operations/usage"),

  listAuditEvents: (limit = 80) =>
    requestJson<{ events: AuditEventRecord[] }>(`/operations/audit-events?limit=${limit}`),

  listBackups: () => requestJson<{ backups: BackupRecord[] }>("/operations/backups"),

  createBackup: (label = "") =>
    requestJson<BackupRecord>("/operations/backups", {
      method: "POST",
      body: JSON.stringify({ label }),
    }),

  verifyBackup: (backupId: string) =>
    requestJson<BackupVerifyResult>(`/operations/backups/${backupId}/verify`, {
      method: "POST",
    }),

  runOperationsGc: () =>
    requestJson<{ removed_temp_items: number; active_leased_jobs_count: number }>("/operations/gc", {
      method: "POST",
    }),

  // --- SPEC_08: Workflow Pack Studio & Offline A/B Eval ---
  listWorkflows: () => requestJson<{ workflows: import("./types").WorkflowPackInfo[] }>("/workflows"),

  saveWorkflowTunables: (workflowId: string, payload: { tunables: Record<string, unknown>; note?: string }) =>
    requestJson<{
      workflow_id: string;
      override_version: number;
      active_tunables: Record<string, unknown>;
      sha256: string;
    }>(`/workflows/${encodeURIComponent(workflowId)}/tunables`, {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  resetWorkflowTunables: (workflowId: string) =>
    requestJson<{
      workflow_id: string;
      override_version: number | null;
      active_tunables: Record<string, unknown>;
      sha256: string;
    }>(`/workflows/${encodeURIComponent(workflowId)}/tunables`, {
      method: "DELETE",
    }),

  runWorkflowAbEval: (payload: {
    channel_id: string;
    workflow_id?: string;
    candidate_tunables: Record<string, unknown>;
    topics: string[];
  }) =>
    requestJson<import("./types").WorkflowEvalRunRecord>("/workflows/eval-runs", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listChannelWorkflowEvals: (channelId: string) =>
    requestJson<{ eval_runs: import("./types").WorkflowEvalRunRecord[] }>(
      `/channels/${encodeURIComponent(channelId)}/workflow-evals`
    ),

  // --- SPEC_10: Global Asset Library & Reference-Safe Delete ---
  listGlobalAssets: (filters?: { channel_id?: string; project_id?: string; kind?: string; limit?: number }) => {
    const params = new URLSearchParams();
    if (filters?.channel_id) params.set("channel_id", filters.channel_id);
    if (filters?.project_id) params.set("project_id", filters.project_id);
    if (filters?.kind) params.set("kind", filters.kind);
    if (filters?.limit) params.set("limit", String(filters.limit));
    const qs = params.toString();
    return requestJson<{ assets: import("./types").GlobalAssetRecord[] }>(`/assets${qs ? `?${qs}` : ""}`);
  },

  deleteGlobalAsset: (assetId: string) =>
    requestJson<{ deleted_asset_id: string; freed_bytes: number }>(`/assets/${encodeURIComponent(assetId)}`, {
      method: "DELETE",
    }),

  // --- SPEC_11: AI Topic & Hook Ideation ---
  generateIdeaProposals: (channelId: string, payload?: { count?: number; focus_note?: string }) =>
    requestJson<{ proposals: import("./types").TopicIdeaProposal[] }>(
      `/channels/${encodeURIComponent(channelId)}/idea-proposals`,
      {
        method: "POST",
        body: JSON.stringify(payload || { count: 3 }),
      }
    ),

  listIdeaProposals: (channelId: string) =>
    requestJson<{ proposals: import("./types").TopicIdeaProposal[] }>(
      `/channels/${encodeURIComponent(channelId)}/idea-proposals`
    ),

  createProjectFromIdeaProposal: (proposalId: string) =>
    requestJson<VideoProject>(`/idea-proposals/${encodeURIComponent(proposalId)}/create-project`, {
      method: "POST",
    }),

  // --- SPEC_13: Operator Notification Webhooks & Telegram Alerts ---
  getNotificationSettings: () =>
    requestJson<import("./types").NotificationSettingsPublic>("/operations/notifications/settings"),

  updateNotificationSettings: (payload: {
    enabled: boolean;
    channel_type: "webhook" | "telegram";
    telegram_chat_id?: string;
    events?: string[];
  }) =>
    requestJson<import("./types").NotificationSettingsPublic>("/operations/notifications/settings", {
      method: "PUT",
      body: JSON.stringify(payload),
    }),

  sendTestNotification: () =>
    requestJson<import("./types").NotificationDeliveryRecord>("/operations/notifications/test", {
      method: "POST",
    }),

  listNotificationDeliveries: (limit = 20) =>
    requestJson<{ deliveries: import("./types").NotificationDeliveryRecord[] }>(
      `/operations/notifications/deliveries?limit=${limit}`
    ),

  // --- SPEC_14: Zero-Token Smart Video Editor, Long-to-Shorts Clipper & Stock B-Roll ---
  scanSmartEditHighlights: (payload: {
    transcript_text: string;
    min_sec?: number;
    max_sec?: number;
    max_clips?: number;
  }) =>
    requestJson<import("./types").HighlightScanResult>("/smart-edit/highlight-scan", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  fetchProjectStockBroll: (projectId: string, payload: { query: string; kind: "video" | "image" }) =>
    requestJson<MediaAssetRecord>(`/projects/${encodeURIComponent(projectId)}/stock-broll/fetch`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  renderProjectSmartEdit: (
    projectId: string,
    payload: {
      primary_asset_id: string;
      secondary_asset_id?: string | null;
      layout_mode: import("./types").ReframeLayoutMode;
      clip_start_ms?: number | null;
      clip_end_ms?: number | null;
      trim_silence: boolean;
      normalize_lufs: boolean;
      subtitle_text?: string;
    }
  ) =>
    requestJson<import("./types").SmartEditRenderResult>(
      `/projects/${encodeURIComponent(projectId)}/smart-edit/render`,
      {
        method: "POST",
        body: JSON.stringify(payload),
      }
    ),
};
