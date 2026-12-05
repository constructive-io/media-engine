-- Deploy schemas/media_video/tables/hearings to pg

-- requires: schemas/media_video

-- A recording is heard once.
--
-- Hearing an hour of speech is minutes of a graphics card; the words it gives
-- are the same every time for the same sound, the same recogniser, the same
-- language and the same names to listen for. So each hearing is kept, by what
-- was heard and how, not by where the file was: a recording moved, renamed or
-- copied to another folder is found again, and nothing hears it twice.
--
-- `fingerprint` is the recording's content, made as media.assets.content_hash
-- is (size, head and tail), so the two join. `recipe` is a digest of what
-- changes the words: the adapter, the model, the language, the prompt and any
-- setting of the adapter's own that changes what it writes; they are kept
-- beside it, readable. `segments` is what the recogniser wrote, before any
-- cleaning, so a better clean later costs nothing to apply.
--
-- media_video.segments stays the transcript of record, the one mended, voiced
-- and cut into passages; a hearing is what it is made from.
CREATE TABLE media_video.hearings (
  id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  fingerprint text NOT NULL,
  recipe      text NOT NULL,
  adapter     text NOT NULL,
  model       text NOT NULL,
  language    text NOT NULL,
  prompt      text,
  settings    jsonb NOT NULL DEFAULT '{}',
  seconds     double precision,
  segments    jsonb NOT NULL,
  took_s      double precision,
  heard_at    timestamptz NOT NULL DEFAULT now(),
  UNIQUE (fingerprint, recipe)
);

-- Where each fingerprint was last seen, so a file not touched since is known
-- without reading a byte of it: a file kept only in the cloud stays there.
CREATE TABLE media_video.sightings (
  path        text PRIMARY KEY,
  size        bigint NOT NULL,
  mtime       double precision NOT NULL,
  fingerprint text NOT NULL,
  seen_at     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX sightings_fingerprint_idx ON media_video.sightings(fingerprint);
