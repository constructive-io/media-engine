-- Revert schemas/media_image/indexes/foreign_keys from pg

DROP INDEX IF EXISTS media_image.faces_persona_id_fk_idx;
DROP INDEX IF EXISTS media_image.faces_suggested_id_fk_idx;
DROP INDEX IF EXISTS media_image.moves_asset_id_fk_idx;
