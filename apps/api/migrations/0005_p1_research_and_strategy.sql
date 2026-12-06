-- SPEC_05 (Part A / Gate G4): Market Research, Opportunity Scoring, Strategy Versions & Calendar
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS research_runs (
    id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    status TEXT NOT NULL CHECK (status IN ('running', 'completed', 'failed')),
    started_at TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE IF NOT EXISTS research_findings (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES research_runs(id) ON DELETE CASCADE,
    dedup_key TEXT NOT NULL,
    source_ref TEXT NOT NULL,
    rights_basis TEXT NOT NULL,
    observed_at TEXT NOT NULL,
    raw_json TEXT NOT NULL,
    normalized_json TEXT NOT NULL,
    score_json TEXT,
    availability TEXT NOT NULL DEFAULT 'available' CHECK (availability IN ('available', 'partial', 'error')),
    UNIQUE (run_id, dedup_key)
);

CREATE INDEX IF NOT EXISTS idx_research_findings_run ON research_findings(run_id, observed_at DESC);

CREATE TABLE IF NOT EXISTS strategy_versions (
    id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('draft', 'approved', 'retired')),
    rules_json TEXT NOT NULL,
    approved_by TEXT,
    approved_at TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (channel_id, version)
);

CREATE TRIGGER IF NOT EXISTS trg_strategy_versions_immutable_approved
BEFORE UPDATE ON strategy_versions
WHEN OLD.status != 'draft' AND NEW.rules_json != OLD.rules_json
BEGIN
    SELECT RAISE(ABORT, 'approved or retired strategy_versions rules_json cannot be mutated');
END;

CREATE TABLE IF NOT EXISTS calendar_entries (
    id TEXT PRIMARY KEY,
    strategy_version_id TEXT NOT NULL REFERENCES strategy_versions(id) ON DELETE CASCADE,
    channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    topic TEXT NOT NULL,
    planned_at TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('draft', 'approved', 'cancelled')),
    project_id TEXT REFERENCES video_projects(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_calendar_entries_channel ON calendar_entries(channel_id, planned_at ASC);
