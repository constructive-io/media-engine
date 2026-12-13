-- Deploy schemas/media_watch/tables/cameras to pg

-- requires: schemas/media_watch

-- Every camera footage comes from.
--
-- `slug` is the name used on the command line. `source` says how its
-- recordings are reached: 'files' when clips are handed to the engine, or a
-- recorder the engine can ask for a stretch of recording (e.g. 'frigate').
-- `source_name` is what that recorder calls the camera, and `meta` holds how
-- to reach it. What is in `meta` stays in this database: it may say where a
-- recorder is, and is never printed in full.
CREATE TABLE media_watch.cameras (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  slug        text NOT NULL UNIQUE CHECK (slug ~ '^[a-z0-9][a-z0-9_-]*$'),
  name        text,
  source      text NOT NULL DEFAULT 'files' CHECK (source ~ '^[a-z0-9_-]+$'),
  source_name text,
  meta        jsonb NOT NULL DEFAULT '{}',
  created_at  timestamptz NOT NULL DEFAULT now()
);

COMMENT ON COLUMN media_watch.cameras.source IS 'how its recordings are reached: files, or a recorder such as frigate';
COMMENT ON COLUMN media_watch.cameras.source_name IS 'what the recorder calls this camera, when that is not the slug';
