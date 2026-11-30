-- Revert schemas/media_image/tables/sorting from pg

ALTER TABLE media_image.moves DROP CONSTRAINT moves_mode_check;
ALTER TABLE media_image.moves ADD CONSTRAINT moves_mode_check CHECK (mode IN ('copy','rename'));
DROP TABLE IF EXISTS media_image.people;
DROP TABLE IF EXISTS media_image.copies;
ALTER TABLE media_image.photos
  DROP COLUMN IF EXISTS sorted_into,
  DROP COLUMN IF EXISTS done_at,
  DROP COLUMN IF EXISTS photo_id,
  DROP COLUMN IF EXISTS sha256;
