-- SPEC_06 & SPEC_07: Scheduled YouTube Publishing (publish_at) & Project Licensed BGM Binding
PRAGMA foreign_keys = ON;

ALTER TABLE publish_attempts ADD COLUMN publish_at TEXT;

ALTER TABLE video_projects ADD COLUMN bgm_asset_id TEXT REFERENCES media_assets(id) ON DELETE SET NULL;
