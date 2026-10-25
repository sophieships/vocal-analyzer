-- jobs.db before any in-place ALTER: the 12-column table and its three indexes as
-- `sqlite3 jobs.db .schema` prints them for a database the job store created before
-- the first headline-column ALTER (2026-07-05). Taken from the schema of the owner's
-- data folder with the six later-added columns removed. Schema only, no rows.
CREATE TABLE jobs (
                id TEXT PRIMARY KEY,
                kind TEXT NOT NULL,
                status TEXT NOT NULL,
                phase TEXT NOT NULL,
                message TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                label TEXT,
                audio_path TEXT,
                filename TEXT,
                error_code TEXT,
                schema_version TEXT NOT NULL DEFAULT '2'
            );
CREATE INDEX idx_jobs_kind_status_created
                ON jobs (kind, status, created_at DESC, id DESC);
CREATE INDEX idx_jobs_kind_status_label_created
                ON jobs (kind, status, created_at DESC, id DESC)
                WHERE label IS NOT NULL;
CREATE INDEX idx_jobs_schema_version
                ON jobs (schema_version);
