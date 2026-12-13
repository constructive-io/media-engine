-- Deploy schemas/media_watch/tables/frames to pg

-- requires: schemas/media_watch/tables/cameras

-- A still taken from a camera's recording, and the moment it shows.
--
-- The still is an image asset like any other, so everything the engine does
-- with pictures works on it: the faces in it are found, grouped and named in
-- media_image.faces exactly as a photograph's are. What this table adds is
-- the camera and the moment, with its time zone, so "who was where, when"
-- is one query.
CREATE TABLE media_watch.frames (
  asset_id   uuid PRIMARY KEY REFERENCES media.assets(id) ON DELETE CASCADE,
  camera_id  uuid NOT NULL REFERENCES media_watch.cameras(id) ON DELETE CASCADE,
  seen_at    timestamptz NOT NULL,
  width      integer CHECK (width > 0),
  height     integer CHECK (height > 0),
  looked_at  timestamptz,
  model      text,
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (camera_id, seen_at)
);
CREATE INDEX frames_seen_at_idx ON media_watch.frames (seen_at);

COMMENT ON COLUMN media_watch.frames.seen_at IS 'the moment the still shows, by the recorder''s clock';
COMMENT ON COLUMN media_watch.frames.looked_at IS 'when it was looked at for people and vehicles, by `model`; null if it has not been';
