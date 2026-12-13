-- Revert schemas/media_watch/tables/inbox_kind from pg

DROP INDEX IF EXISTS media_watch.inbox_kind_status_idx;
ALTER TABLE media_watch.inbox DROP COLUMN IF EXISTS kind;
