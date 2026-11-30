-- Deploy schemas/media_image/tables/photos to pg

-- requires: schemas/media_image

-- What is known of a photograph beyond its file: its size the right way up,
-- the camera, and when it was taken.
--
-- When is the hard part of an old collection. A camera writes the moment into
-- the file, unless its clock was never set; a scan has only the day it was
-- scanned; a phone puts the date in the file name; a person put "Christmas
-- 1987" on the folder. So a date carries how it is known (`taken_source`) and
-- how finely (`taken_precision`): a folder that says 1987 gives a year, never
-- a day. A date a person gave is never replaced by one worked out again.
--
-- `looked_at` says the photograph has been looked at for faces, which is not
-- the same as it having any: a landscape has none, and is not looked at twice.
CREATE TABLE media_image.photos (
  asset_id        uuid PRIMARY KEY REFERENCES media.assets(id) ON DELETE CASCADE,
  width           integer CHECK (width > 0),
  height          integer CHECK (height > 0),
  camera          text,
  taken_at        timestamp,
  taken_precision text CHECK (taken_precision IN ('time','day','month','year','decade')),
  taken_source    text CHECK (taken_source IN ('camera','filename','folder','file','person')),
  looked_at       timestamptz,
  model           text,
  updated_at      timestamptz NOT NULL DEFAULT now(),
  CHECK ((taken_at IS NULL) = (taken_precision IS NULL) AND (taken_at IS NULL) = (taken_source IS NULL))
);
CREATE INDEX photos_taken_at_idx ON media_image.photos (taken_at);

COMMENT ON COLUMN media_image.photos.taken_at IS
  'when it was taken, as the clock that took it read; no time zone is known for most photographs';
COMMENT ON COLUMN media_image.photos.taken_precision IS
  'how much of taken_at is known: the time, the day, the month, the year or only the decade';
COMMENT ON COLUMN media_image.photos.taken_source IS
  'what says so: the camera, the file name, the folder, the file''s own date, or a person';
COMMENT ON COLUMN media_image.photos.looked_at IS
  'when it was looked at for faces, by `model`; null if it has not been';
