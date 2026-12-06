-- 0004_publishing_attempts.sql
-- SPEC_04 Server-side OAuth CSRF state and Official YouTube Publish Attempts with Reconciliation.

CREATE TABLE IF NOT EXISTS oauth_states (
    state TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    code_verifier TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS publish_attempts (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES video_projects(id) ON DELETE CASCADE,
    approval_id TEXT NOT NULL REFERENCES approvals(id),
    operation_key TEXT NOT NULL UNIQUE,
    privacy_status TEXT NOT NULL DEFAULT 'private' CHECK (privacy_status IN ('private', 'unlisted', 'public')),
    status TEXT NOT NULL CHECK (status IN ('pending', 'uploading', 'unknown', 'published', 'failed', 'cancelled')),
    external_id TEXT UNIQUE,
    remote_url TEXT,
    session_ref TEXT,
    error_code TEXT,
    error_message TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_publish_attempts_project_created
    ON publish_attempts (project_id, created_at DESC);
