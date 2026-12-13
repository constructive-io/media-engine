-- Deploy schemas/media_watch/tables/sightings to pg

-- requires: schemas/media_watch/tables/frames

-- A person, a vehicle or a number plate seen in one still.
--
-- `appearance` is how the one seen looks, as numbers that sit close for the
-- same clothes and build, from a describer with no learning (colours). `reid`
-- is the same from a learned model, which tells people apart far better. Both
-- are for following someone over minutes or hours, from still to still on one
-- camera (`track_no`) and across cameras (`group_no`, and a trace): clothes
-- change, so neither ever says who someone is. A face does that, and only once
-- a person has named it: `persona_id` is set only when somebody says who it
-- is. A face in the same still is in media_image.faces, and is joined by its box.
--
-- A column's dimension is its model's. A model with other numbers needs a
-- column of its own, never the same one read differently.
CREATE TABLE media_watch.sightings (
  id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  asset_id         uuid NOT NULL REFERENCES media_watch.frames(asset_id) ON DELETE CASCADE,
  kind             text NOT NULL CHECK (kind IN ('person','vehicle','plate')),
  label            text NOT NULL,
  x                double precision NOT NULL CHECK (x >= 0 AND x <= 1),
  y                double precision NOT NULL CHECK (y >= 0 AND y <= 1),
  w                double precision NOT NULL CHECK (w > 0 AND w <= 1),
  h                double precision NOT NULL CHECK (h > 0 AND h <= 1),
  score            real,
  model            text NOT NULL,
  appearance       vector(256),
  appearance_model text,
  reid             vector(512),
  reid_model       text,
  track_no         integer,
  group_no         integer,
  persona_id       uuid REFERENCES media.personas(id) ON DELETE SET NULL,
  named_at         timestamptz,
  created_at       timestamptz NOT NULL DEFAULT now(),
  CHECK ((appearance IS NULL) = (appearance_model IS NULL)),
  CHECK ((reid IS NULL) = (reid_model IS NULL))
);
CREATE INDEX sightings_asset_id_idx ON media_watch.sightings (asset_id);
CREATE INDEX sightings_persona_id_idx ON media_watch.sightings (persona_id) WHERE persona_id IS NOT NULL;
CREATE INDEX sightings_track_no_idx ON media_watch.sightings (track_no) WHERE track_no IS NOT NULL;
CREATE INDEX sightings_group_no_idx ON media_watch.sightings (group_no) WHERE group_no IS NOT NULL;
CREATE INDEX sightings_appearance_idx ON media_watch.sightings USING hnsw (appearance vector_cosine_ops);
CREATE INDEX sightings_reid_idx ON media_watch.sightings USING hnsw (reid vector_cosine_ops);

COMMENT ON COLUMN media_watch.sightings.label IS 'what was seen: the detector''s class, or the text read off a plate';
COMMENT ON COLUMN media_watch.sightings.x IS 'the left of the box, as a share of the still''s width';
COMMENT ON COLUMN media_watch.sightings.reid IS 'how the one seen looks, from a learned model: for following someone over minutes or hours, never for who they are';
COMMENT ON COLUMN media_watch.sightings.track_no IS 'sightings on one camera, still after still, that are one person or vehicle';
COMMENT ON COLUMN media_watch.sightings.group_no IS 'tracks on any camera that look like one person, nobody having said so';
COMMENT ON COLUMN media_watch.sightings.persona_id IS 'who it is, as a person said';
