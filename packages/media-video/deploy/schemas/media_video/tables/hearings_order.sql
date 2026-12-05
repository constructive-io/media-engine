-- Deploy schemas/media_video/tables/hearings_order to pg

-- requires: schemas/media_video/tables/hearings

-- `media heard` lists hearings newest first, and where a recording was seen
-- most recently first: both read in that order, so both are kept in it.
CREATE INDEX hearings_heard_at_idx ON media_video.hearings(heard_at DESC);
CREATE INDEX sightings_seen_at_idx ON media_video.sightings(seen_at DESC);
