-- SPEC_08, SPEC_09 & SPEC_10: Workflow Tunable Overrides, Offline A/B Eval Runs & Render Thumbnail Binding
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS workflow_tunable_versions (
    id TEXT PRIMARY KEY,
    workflow_id TEXT NOT NULL,
    version INTEGER NOT NULL CHECK (version >= 1),
    status TEXT NOT NULL CHECK (status IN ('active', 'retired')),
    tunables_json TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (workflow_id, version)
);

CREATE INDEX IF NOT EXISTS idx_wf_tunables_active ON workflow_tunable_versions(workflow_id, status);

CREATE TABLE IF NOT EXISTS workflow_eval_runs (
    id TEXT PRIMARY KEY,
    workflow_id TEXT NOT NULL,
    channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    baseline_tunables_json TEXT NOT NULL,
    candidate_tunables_json TEXT NOT NULL,
    topics_json TEXT NOT NULL,
    results_json TEXT NOT NULL,
    recommendation TEXT NOT NULL,
    created_at TEXT NOT NULL
);

ALTER TABLE render_artifacts ADD COLUMN thumbnail_asset_id TEXT REFERENCES media_assets(id) ON DELETE SET NULL;
