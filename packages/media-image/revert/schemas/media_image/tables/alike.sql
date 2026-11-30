-- Revert schemas/media_image/tables/alike from pg

ALTER TABLE media_image.moves DROP CONSTRAINT moves_mode_check;
ALTER TABLE media_image.moves ADD CONSTRAINT moves_mode_check CHECK (mode IN ('copy','rename','sort','aside'));
DROP TABLE IF EXISTS media_image.merged;
DROP TABLE IF EXISTS media_image.alike;
ALTER TABLE media_image.photos DROP COLUMN IF EXISTS sharpness, DROP COLUMN IF EXISTS looks;
