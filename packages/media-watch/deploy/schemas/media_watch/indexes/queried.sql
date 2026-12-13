-- Deploy schemas/media_watch/indexes/queried to pg

-- requires: schemas/media_watch/tables/sightings
-- requires: schemas/media_watch/tables/inbox

-- A partial index on persona_id does not cover the foreign key: deleting or
-- updating a persona still scans every sighting. The full index does, and it
-- serves the same lookups the partial one did.
DROP INDEX media_watch.sightings_persona_id_idx;
CREATE INDEX sightings_persona_id_idx ON media_watch.sightings (persona_id);

-- Retention keeps or drops stills by when an inbox item was decided, and it
-- only touches objects that are still kept. Escalation runs are written as
-- they happen and never read back by started_at, so that column is not indexed.
CREATE INDEX inbox_decided_at_idx ON media_watch.inbox (decided_at);
CREATE INDEX objects_deleted_at_idx ON media_watch.objects (deleted_at);
