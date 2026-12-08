-- 0009_ideation_and_notifications.sql
-- SPEC_11 (AI Topic & Hook Ideation) & SPEC_13 (Operator Notification Deliveries)

CREATE TABLE IF NOT EXISTS topic_idea_proposals (
    id TEXT PRIMARY KEY,
    channel_id TEXT NOT NULL REFERENCES channels(id) ON DELETE CASCADE,
    skill_version_id TEXT NOT NULL REFERENCES channel_skill_versions(id),
    strategy_version_id TEXT REFERENCES strategy_versions(id) ON DELETE SET NULL,
    title TEXT NOT NULL,
    hook_opening TEXT NOT NULL,
    content_pillar TEXT NOT NULL,
    rationale TEXT NOT NULL DEFAULT '',
    estimated_fit_score REAL NOT NULL DEFAULT 80.0,
    created_project_id TEXT REFERENCES video_projects(id) ON DELETE SET NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_topic_ideas_channel
    ON topic_idea_proposals(channel_id, created_at DESC);

CREATE TABLE IF NOT EXISTS notification_deliveries (
    id TEXT PRIMARY KEY,
    event_kind TEXT NOT NULL,
    channel_type TEXT NOT NULL CHECK (channel_type IN ('webhook', 'telegram')),
    status TEXT NOT NULL CHECK (status IN ('sent', 'failed', 'skipped')),
    entity_id TEXT NOT NULL,
    summary TEXT NOT NULL,
    error_message TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_notification_deliveries_created
    ON notification_deliveries(created_at DESC);
