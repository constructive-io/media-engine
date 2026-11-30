-- Deploy schemas/media_image/tables/alike to pg

-- requires: schemas/media_image/tables/sorting

-- Photographs that are one picture kept more than once, though their files
-- differ: a print scanned twice, a copy made smaller, a JPEG saved from a
-- TIFF, a copy with a caption written on. No hash finds these; how they look
-- does.
--
-- `looks` is a photograph's fingerprint: what a tiny copy of it looks like,
-- once for each quarter turn, so a copy scanned on its side is still found.
-- `sharpness` says how much fine detail it has, to choose the best copy by.
ALTER TABLE media_image.photos
  ADD COLUMN looks     bigint[] CHECK (cardinality(looks) = 4),
  ADD COLUMN sharpness real CHECK (sharpness >= 0);

-- Two photographs that look alike: how far apart their fingerprints are
-- (`distance`, of 64), how well their edges line up (`edges`, 1 for the same
-- picture), the quarter turns from one to the other, and whether that is sure.
-- A person's `verdict` is kept when the photographs are looked at again.
CREATE TABLE media_image.alike (
  a        uuid NOT NULL REFERENCES media.assets(id) ON DELETE CASCADE,
  b        uuid NOT NULL REFERENCES media.assets(id) ON DELETE CASCADE,
  distance smallint NOT NULL CHECK (distance BETWEEN 0 AND 64),
  edges    real NOT NULL,
  turn     smallint NOT NULL DEFAULT 0 CHECK (turn BETWEEN 0 AND 3),
  sure     boolean NOT NULL,
  verdict  text CHECK (verdict IN ('same','different')),
  PRIMARY KEY (a, b),
  CHECK (a < b)
);
CREATE INDEX alike_b_fk_idx ON media_image.alike (b);

-- A file whose photograph was kept as another, better copy. The file was set
-- aside, its photograph's names and date given to the copy kept, and the
-- photograph taken off record; if the file is found again it is that copy's.
CREATE TABLE media_image.merged (
  sha256     text PRIMARY KEY CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  quick_hash text NOT NULL,
  keeper     uuid NOT NULL REFERENCES media.assets(id) ON DELETE CASCADE,
  merged_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX merged_keeper_fk_idx ON media_image.merged (keeper);
CREATE INDEX merged_quick_hash_idx ON media_image.merged (quick_hash);

-- A drop sets aside the file of a photograph kept as another copy; a trash
-- moves a file into the system's trash. Both are put back by an undo.
ALTER TABLE media_image.moves DROP CONSTRAINT moves_mode_check;
ALTER TABLE media_image.moves ADD CONSTRAINT moves_mode_check
  CHECK (mode IN ('copy','rename','sort','aside','drop','trash'));
