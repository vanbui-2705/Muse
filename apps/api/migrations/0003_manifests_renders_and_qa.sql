-- 0003_manifests_renders_and_qa.sql
-- SPEC_03 Per-scene media bindings, immutable VideoManifests, Render Artifacts, and 3-pillar QA Reports.

CREATE TABLE IF NOT EXISTS scene_media_bindings (
    project_id TEXT NOT NULL REFERENCES video_projects(id) ON DELETE CASCADE,
    script_revision_id TEXT NOT NULL REFERENCES script_revisions(id) ON DELETE CASCADE,
    sequence INTEGER NOT NULL CHECK (sequence >= 1),
    visual_asset_id TEXT REFERENCES media_assets(id) ON DELETE SET NULL,
    audio_asset_id TEXT REFERENCES media_assets(id) ON DELETE SET NULL,
    duration_ms INTEGER CHECK (duration_ms IS NULL OR duration_ms > 0),
    updated_at TEXT NOT NULL,
    PRIMARY KEY (project_id, script_revision_id, sequence)
);

CREATE TABLE IF NOT EXISTS video_manifests (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES video_projects(id) ON DELETE CASCADE,
    schema_version INTEGER NOT NULL DEFAULT 1 CHECK (schema_version = 1),
    revision INTEGER NOT NULL CHECK (revision >= 1),
    script_revision_id TEXT NOT NULL REFERENCES script_revisions(id) ON DELETE CASCADE,
    manifest_json TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (project_id, revision)
);
CREATE INDEX IF NOT EXISTS idx_video_manifests_project_rev
    ON video_manifests (project_id, revision DESC);

CREATE TRIGGER IF NOT EXISTS trg_video_manifests_append_only
BEFORE UPDATE ON video_manifests
BEGIN
    SELECT RAISE(ABORT, 'video_manifests rows are immutable snapshots');
END;

CREATE TABLE IF NOT EXISTS video_scenes (
    id TEXT PRIMARY KEY,
    manifest_id TEXT NOT NULL REFERENCES video_manifests(id) ON DELETE CASCADE,
    sequence INTEGER NOT NULL CHECK (sequence >= 1),
    scene_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (manifest_id, sequence)
);

CREATE TABLE IF NOT EXISTS render_artifacts (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES video_projects(id) ON DELETE CASCADE,
    manifest_id TEXT NOT NULL REFERENCES video_manifests(id) ON DELETE CASCADE,
    asset_id TEXT NOT NULL REFERENCES media_assets(id),
    render_hash TEXT NOT NULL,
    qa_status TEXT NOT NULL CHECK (qa_status IN ('pending', 'passed', 'failed')),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_render_artifacts_project_created
    ON render_artifacts (project_id, created_at DESC);

CREATE TABLE IF NOT EXISTS qa_reports (
    id TEXT PRIMARY KEY,
    render_artifact_id TEXT NOT NULL UNIQUE REFERENCES render_artifacts(id) ON DELETE CASCADE,
    technical_json TEXT NOT NULL,
    content_json TEXT NOT NULL,
    rights_json TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'passed', 'failed')),
    created_at TEXT NOT NULL
);
