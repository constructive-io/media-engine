-- Deploy schemas/media_image/tables/moves to pg

-- requires: schemas/media_image/tables/faces

-- Every file renamed or copied to put a collection in order.
--
-- A family's photographs are irreplaceable, so nothing is moved that cannot be
-- put back. Each run of `media photos organize --apply` is one `batch`; a
-- rename is undone by renaming the file back, a copy by removing the copy, and
-- the row keeps when that was done.
CREATE TABLE media_image.moves (
  id        uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  batch     uuid NOT NULL,
  asset_id  uuid REFERENCES media.assets(id) ON DELETE SET NULL,
  mode      text NOT NULL CHECK (mode IN ('copy','rename')),
  from_path text NOT NULL,
  to_path   text NOT NULL CHECK (to_path <> from_path),
  done_at   timestamptz NOT NULL DEFAULT now(),
  undone_at timestamptz
);
CREATE INDEX moves_batch_idx ON media_image.moves (batch);
