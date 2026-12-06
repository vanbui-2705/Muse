-- 0002_projects_scripts_and_approvals.sql
-- SPEC_02 VideoProjects, Append-only Script/Metadata Revisions, and Script/Final Approvals.

CREATE TABLE IF NOT EXISTS video_projects (
    id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    skill_version_id TEXT NOT NULL REFERENCES channel_skill_versions(id),
    topic TEXT NOT NULL CHECK (length(trim(topic)) > 0),
    reference_notes TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL CHECK (
        status IN (
            'draft',
            'script_review',
            'production',
            'final_review',
            'approved',
            'publishing',
            'published',
            'publish_unknown',
            'failed',
            'cancelled'
        )
    ),
    current_script_revision_id TEXT,
    metadata_revision INTEGER NOT NULL DEFAULT 1 CHECK (metadata_revision >= 1),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_video_projects_channel_created
    ON video_projects (channel_id, created_at DESC);

-- Enforce immutable channel_id and skill_version_id binding on video_projects
CREATE TRIGGER IF NOT EXISTS trg_video_projects_immutable_binding
BEFORE UPDATE OF channel_id, skill_version_id ON video_projects
WHEN OLD.channel_id != NEW.channel_id OR OLD.skill_version_id != NEW.skill_version_id
BEGIN
    SELECT RAISE(ABORT, 'video_projects.channel_id and skill_version_id are immutable');
END;

CREATE TABLE IF NOT EXISTS script_revisions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES video_projects(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL CHECK (revision >= 1),
    script_json TEXT NOT NULL,
    storyboard_json TEXT NOT NULL,
    claims_json TEXT NOT NULL,
    rubric_json TEXT NOT NULL DEFAULT '{}',
    workflow_meta_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    UNIQUE (project_id, revision)
);
CREATE INDEX IF NOT EXISTS idx_script_revisions_project_rev
    ON script_revisions (project_id, revision DESC);

-- Enforce append-only immutability on script_revisions
CREATE TRIGGER IF NOT EXISTS trg_script_revisions_append_only
BEFORE UPDATE ON script_revisions
BEGIN
    SELECT RAISE(ABORT, 'script_revisions rows are append-only immutable');
END;

CREATE TABLE IF NOT EXISTS metadata_revisions (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES video_projects(id) ON DELETE CASCADE,
    revision INTEGER NOT NULL CHECK (revision >= 1),
    metadata_json TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (project_id, revision)
);
CREATE INDEX IF NOT EXISTS idx_metadata_revisions_project_rev
    ON metadata_revisions (project_id, revision DESC);

-- Enforce append-only immutability on metadata_revisions
CREATE TRIGGER IF NOT EXISTS trg_metadata_revisions_append_only
BEFORE UPDATE ON metadata_revisions
BEGIN
    SELECT RAISE(ABORT, 'metadata_revisions rows are append-only immutable');
END;

CREATE TABLE IF NOT EXISTS approvals (
    id TEXT PRIMARY KEY,
    project_id TEXT NOT NULL REFERENCES video_projects(id) ON DELETE CASCADE,
    kind TEXT NOT NULL CHECK (kind IN ('script', 'final')),
    script_revision_id TEXT REFERENCES script_revisions(id) ON DELETE CASCADE,
    render_artifact_id TEXT,
    metadata_revision INTEGER,
    render_hash TEXT,
    status TEXT NOT NULL CHECK (status IN ('approved', 'rejected', 'invalidated')),
    note TEXT NOT NULL DEFAULT '',
    actor_id TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    CHECK (
        (kind = 'script' AND script_revision_id IS NOT NULL)
        OR (
            kind = 'final'
            AND render_artifact_id IS NOT NULL
            AND metadata_revision IS NOT NULL
            AND render_hash IS NOT NULL
        )
    )
);
CREATE INDEX IF NOT EXISTS idx_approvals_project_kind_status
    ON approvals (project_id, kind, status);

CREATE INDEX IF NOT EXISTS idx_workflow_runs_project_status
    ON workflow_runs (project_id, status);
