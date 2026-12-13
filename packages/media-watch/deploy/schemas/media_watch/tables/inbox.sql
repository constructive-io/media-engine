-- Deploy schemas/media_watch/tables/inbox to pg

-- requires: schemas/media_watch/tables/frames

-- Stills that arrive to be looked at by a periodic runner (media-watch-flow): a recorder's
-- event, or pictures someone dropped in with a sidecar saying the camera and the moment.
-- One row per item, so nothing is looked at twice and every decision, and why, can be read
-- back. This table is the source of truth; a sidecar file is only how an item arrives. The
-- stills are objects (media_watch.objects) and frames of their camera (`assets`); what was
-- found in them (boxes, faces, fingerprints) is in media_watch.sightings and media_image.faces.
CREATE TABLE media_watch.inbox (
  key               text PRIMARY KEY,
  camera            text NOT NULL,
  seen_at           timestamptz NOT NULL,
  source            text NOT NULL DEFAULT 'files',
  event_id          text,
  status            text NOT NULL DEFAULT 'new'
                    CHECK (status IN ('new', 'discarded', 'queued', 'escalated', 'reported', 'failed')),
  decision          text,
  reason            text,
  facts             jsonb,
  sidecar           jsonb NOT NULL DEFAULT '{}'::jsonb,
  probe             jsonb,
  assets            uuid[] NOT NULL DEFAULT '{}'::uuid[],
  created_at        timestamptz NOT NULL DEFAULT now(),
  decided_at        timestamptz,
  images_removed_at timestamptz,
  UNIQUE (source, event_id)
);
CREATE INDEX inbox_status_idx ON media_watch.inbox (status);
CREATE INDEX inbox_seen_at_idx ON media_watch.inbox (seen_at);

COMMENT ON COLUMN media_watch.inbox.decision IS 'discard, or escalate:<graph> naming the escalation graph it went to';
COMMENT ON COLUMN media_watch.inbox.images_removed_at IS 'when its stills were deleted for age; its sidecar, sightings and fingerprints are kept';

-- Every file the runner keeps, as an object in an S3-style store (a folder on this machine, or
-- RustFS / any S3 API): bucket and key, with its size and SHA-256 so it can be shown unchanged.
CREATE TABLE media_watch.objects (
  bucket       text NOT NULL,
  key          text NOT NULL,
  item         text REFERENCES media_watch.inbox(key) ON DELETE SET NULL,
  role         text NOT NULL DEFAULT 'still' CHECK (role IN ('still', 'clip', 'incident')),
  size         bigint NOT NULL CHECK (size >= 0),
  sha256       text NOT NULL,
  content_type text,
  seen_at      timestamptz,
  created_at   timestamptz NOT NULL DEFAULT now(),
  deleted_at   timestamptz,
  PRIMARY KEY (bucket, key)
);
CREATE INDEX objects_item_idx ON media_watch.objects (item);

-- Every escalation graph run on an item: which graph, on which executor, what it decided and found.
CREATE TABLE media_watch.escalations (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  item       text NOT NULL REFERENCES media_watch.inbox(key) ON DELETE CASCADE,
  graph      text NOT NULL,
  depth      integer NOT NULL DEFAULT 0,
  executor   text,
  verdict    text CHECK (verdict IN ('done', 'escalate', 'reported', 'failed')),
  next       text,
  reason     text,
  result     jsonb,
  started_at timestamptz NOT NULL DEFAULT now(),
  seconds    real
);
CREATE INDEX escalations_item_idx ON media_watch.escalations (item);

-- How far a runner has read a recorder's events, so the next run starts there.
CREATE TABLE media_watch.cursors (
  name       text PRIMARY KEY,
  at         timestamptz NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now()
);
