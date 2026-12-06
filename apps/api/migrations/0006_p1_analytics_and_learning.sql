-- SPEC_05 (Part B / Gate G5): Analytics Snapshots (missing != 0) & Learning Recommendations
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS analytics_snapshots (
    id TEXT PRIMARY KEY,
    project_id TEXT REFERENCES video_projects(id) ON DELETE SET NULL,
    platform TEXT NOT NULL,
    external_post_id TEXT NOT NULL,
    age_hours INTEGER NOT NULL CHECK (age_hours >= 0),
    metric_name TEXT NOT NULL CHECK (
        metric_name IN (
            'views',
            'likes',
            'comments',
            'average_view_duration_sec',
            'average_view_percentage',
            'impressions_ctr'
        )
    ),
    value TEXT,
    unit TEXT NOT NULL,
    collected_at TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('youtube_data_api', 'youtube_analytics_api', 'manual_import')),
    raw_json TEXT NOT NULL,
    availability TEXT NOT NULL CHECK (availability IN ('available', 'missing', 'error')),
    error_code TEXT,
    UNIQUE (platform, external_post_id, metric_name, collected_at, source),
    CHECK (
        (availability = 'available' AND value IS NOT NULL)
        OR (availability IN ('missing', 'error') AND value IS NULL)
    )
);

CREATE INDEX IF NOT EXISTS idx_analytics_snapshots_project ON analytics_snapshots(project_id, age_hours ASC);

CREATE TABLE IF NOT EXISTS learning_recommendations (
    id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    evidence_json TEXT NOT NULL,
    confidence TEXT NOT NULL CHECK (confidence IN ('low', 'medium', 'high')),
    status TEXT NOT NULL CHECK (status IN ('draft', 'reviewed', 'accepted', 'rejected')),
    proposed_change_json TEXT NOT NULL,
    created_skill_draft_id TEXT REFERENCES channel_skill_versions(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_learning_recommendations_channel ON learning_recommendations(channel_id, created_at DESC);
