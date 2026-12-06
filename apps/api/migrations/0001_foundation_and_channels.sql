-- 0001_foundation_and_channels.sql
-- SPEC_01 Foundation, Durable Queue, Settings, Audit, and Channels/ChannelSkill schema.

CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value_json TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1 CHECK (version >= 1),
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS audit_events (
    id TEXT PRIMARY KEY,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    action TEXT NOT NULL,
    actor_id TEXT NOT NULL,
    correlation_id TEXT NOT NULL,
    occurred_at TEXT NOT NULL,
    details_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_events_entity
    ON audit_events (entity_type, entity_id, occurred_at);

CREATE TABLE IF NOT EXISTS media_assets (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    kind TEXT NOT NULL CHECK (kind IN ('image', 'video', 'audio', 'subtitle', 'document')),
    relative_path TEXT NOT NULL UNIQUE,
    sha256 TEXT NOT NULL,
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    mime TEXT NOT NULL,
    provenance_json TEXT NOT NULL,
    rights_basis TEXT NOT NULL CHECK (length(trim(rights_basis)) > 0),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_media_assets_project_kind
    ON media_assets (project_id, kind);

CREATE TABLE IF NOT EXISTS channels (
    id TEXT PRIMARY KEY,
    platform TEXT NOT NULL CHECK (platform IN ('youtube')),
    external_channel_id TEXT,
    name TEXT NOT NULL CHECK (length(trim(name)) > 0),
    status TEXT NOT NULL CHECK (status IN ('local', 'connected', 'disabled')),
    profile_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (platform, external_channel_id)
);

CREATE TABLE IF NOT EXISTS channel_profile_versions (
    id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    version INTEGER NOT NULL CHECK (version >= 1),
    profile_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (channel_id, version)
);

CREATE TABLE IF NOT EXISTS channel_examples (
    id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    source_type TEXT NOT NULL CHECK (source_type IN ('manual_url', 'manual_text', 'owned_api_video', 'uploaded_file')),
    source_ref TEXT NOT NULL CHECK (length(trim(source_ref)) > 0),
    observed_at TEXT NOT NULL,
    rights_basis TEXT NOT NULL CHECK (rights_basis IN ('owned_channel_manual', 'owned_channel_api', 'user_created')),
    metadata_json TEXT NOT NULL,
    asset_id TEXT REFERENCES media_assets(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL,
    UNIQUE (channel_id, source_type, source_ref)
);
CREATE INDEX IF NOT EXISTS idx_channel_examples_channel
    ON channel_examples (channel_id, created_at);

CREATE TABLE IF NOT EXISTS channel_observations (
    id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    run_id TEXT,
    example_id TEXT NOT NULL REFERENCES channel_examples(id) ON DELETE CASCADE,
    field TEXT NOT NULL,
    value_json TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('observed', 'inferred')),
    confidence TEXT CHECK (confidence IS NULL OR confidence IN ('high', 'medium', 'low', 'unknown')),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_channel_observations_example_field
    ON channel_observations (example_id, field);
CREATE INDEX IF NOT EXISTS idx_channel_observations_channel_run
    ON channel_observations (channel_id, run_id);

CREATE TABLE IF NOT EXISTS channel_skill_versions (
    id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    version INTEGER NOT NULL CHECK (version >= 1),
    status TEXT NOT NULL CHECK (status IN ('draft', 'approved', 'retired')),
    rules_json TEXT NOT NULL,
    evidence_json TEXT NOT NULL,
    workflow_meta_json TEXT NOT NULL DEFAULT '{}',
    approved_by TEXT,
    approved_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    UNIQUE (channel_id, version)
);
CREATE INDEX IF NOT EXISTS idx_channel_skill_versions_channel_status
    ON channel_skill_versions (channel_id, status, version DESC);

CREATE TABLE IF NOT EXISTS workflow_runs (
    id TEXT PRIMARY KEY,
    project_id TEXT,
    channel_id TEXT REFERENCES channels(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    workflow_id TEXT NOT NULL,
    workflow_version TEXT NOT NULL,
    workflow_sha256 TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_workflow_runs_channel_status
    ON workflow_runs (channel_id, status);

CREATE TABLE IF NOT EXISTS workflow_steps (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES workflow_runs(id) ON DELETE CASCADE,
    step_key TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'running', 'succeeded', 'failed', 'cancelled')),
    input_hash TEXT NOT NULL,
    output_refs_json TEXT NOT NULL DEFAULT '[]',
    attempt INTEGER NOT NULL DEFAULT 0 CHECK (attempt >= 0),
    updated_at TEXT NOT NULL,
    UNIQUE (run_id, step_key)
);

CREATE TABLE IF NOT EXISTS jobs (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES workflow_runs(id) ON DELETE CASCADE,
    step_id TEXT NOT NULL REFERENCES workflow_steps(id) ON DELETE CASCADE,
    kind TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('queued', 'leased', 'retry_wait', 'succeeded', 'failed', 'cancelled')),
    progress INTEGER NOT NULL DEFAULT 0 CHECK (progress >= 0 AND progress <= 100),
    lease_owner TEXT,
    lease_until TEXT,
    attempt INTEGER NOT NULL DEFAULT 0 CHECK (attempt >= 0),
    max_attempts INTEGER NOT NULL DEFAULT 3 CHECK (max_attempts >= 1),
    available_at TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    payload_json TEXT NOT NULL,
    output_refs_json TEXT NOT NULL DEFAULT '[]',
    last_error_code TEXT,
    last_error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_jobs_status_available
    ON jobs (status, available_at);
CREATE INDEX IF NOT EXISTS idx_jobs_lease_until
    ON jobs (lease_until);

CREATE TABLE IF NOT EXISTS provider_usage (
    id TEXT PRIMARY KEY,
    provider_call_id TEXT NOT NULL,
    job_id TEXT REFERENCES jobs(id) ON DELETE SET NULL,
    provider TEXT NOT NULL,
    model TEXT NOT NULL,
    unit TEXT NOT NULL,
    quantity TEXT NOT NULL,
    cost_minor INTEGER,
    currency TEXT,
    cost_kind TEXT NOT NULL CHECK (cost_kind IN ('estimated', 'billed')),
    observed_at TEXT NOT NULL,
    UNIQUE (provider_call_id, unit, cost_kind)
);

CREATE TABLE IF NOT EXISTS worker_heartbeats (
    worker_id TEXT PRIMARY KEY,
    updated_at TEXT NOT NULL,
    active_job_id TEXT
);
