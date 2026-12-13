-- Revert schemas/media_watch/indexes/queried from pg

DROP INDEX IF EXISTS media_watch.objects_deleted_at_idx;
DROP INDEX IF EXISTS media_watch.inbox_decided_at_idx;
DROP INDEX IF EXISTS media_watch.sightings_persona_id_idx;
CREATE INDEX sightings_persona_id_idx ON media_watch.sightings (persona_id) WHERE persona_id IS NOT NULL;
