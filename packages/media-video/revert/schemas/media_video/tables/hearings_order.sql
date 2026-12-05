-- Revert schemas/media_video/tables/hearings_order from pg

DROP INDEX IF EXISTS media_video.sightings_seen_at_idx;
DROP INDEX IF EXISTS media_video.hearings_heard_at_idx;
