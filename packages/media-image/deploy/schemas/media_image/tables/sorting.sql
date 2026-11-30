-- Deploy schemas/media_image/tables/sorting to pg

-- requires: schemas/media_image/indexes/foreign_keys

-- Sorting a collection: each photograph gone through, then given its place.
--
-- A photograph is known by what is in its file. `sha256` is the whole file's
-- hash; `photo_id` is the first ten characters of the hash the photograph had
-- when it was first seen, and never changes after, so a file that is later
-- turned the right way up, or has its date written into it, is still the same
-- photograph. A sorted photograph carries `photo_id` at the end of its name,
-- which finds it again wherever it is moved.
--
-- `done_at` says a person has gone through it: its faces named or set aside,
-- its date set or let be. `sorted_into` is the folder it was then moved into.
ALTER TABLE media_image.photos
  ADD COLUMN sha256      text CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  ADD COLUMN photo_id    text UNIQUE CHECK (photo_id ~ '^[0-9a-f]{10}$'),
  ADD COLUMN done_at     timestamptz,
  ADD COLUMN sorted_into text;

COMMENT ON COLUMN media_image.photos.photo_id IS
  'the first ten characters of the file''s hash when first seen; kept when the file changes, and put in its sorted name';
COMMENT ON COLUMN media_image.photos.done_at IS
  'when a person said they had gone through it; null while it is still to do';
COMMENT ON COLUMN media_image.photos.sorted_into IS
  'the folder it was sorted into; null while it is where it was found';

-- Every file a photograph was found as. The same photograph is often kept
-- twice, in two folders; it is one photograph on record, and when it is
-- sorted the other files are set aside, never deleted.
CREATE TABLE media_image.copies (
  path     text PRIMARY KEY,
  asset_id uuid NOT NULL REFERENCES media.assets(id) ON DELETE CASCADE,
  sha256   text NOT NULL CHECK (sha256 ~ '^[0-9a-f]{64}$'),
  seen_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX copies_asset_id_fk_idx ON media_image.copies (asset_id);

-- What a person is called in a file name: short, and the same every time.
-- With none, the first word of their name is used.
CREATE TABLE media_image.people (
  persona_id uuid PRIMARY KEY REFERENCES media.personas(id) ON DELETE CASCADE,
  short_name text NOT NULL CHECK (short_name ~ '^[A-Za-z0-9][A-Za-z0-9-]*$' AND length(short_name) <= 40)
);

-- A sort moves a photograph into its place; an aside moves a second file of
-- the same photograph out of the way. Both are put back by an undo.
ALTER TABLE media_image.moves DROP CONSTRAINT moves_mode_check;
ALTER TABLE media_image.moves ADD CONSTRAINT moves_mode_check CHECK (mode IN ('copy','rename','sort','aside'));
