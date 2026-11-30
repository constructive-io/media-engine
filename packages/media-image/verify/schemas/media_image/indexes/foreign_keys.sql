-- Verify schemas/media_image/indexes/foreign_keys on pg

SELECT 'media_image.faces_persona_id_fk_idx'::regclass,
       'media_image.faces_suggested_id_fk_idx'::regclass, 'media_image.moves_asset_id_fk_idx'::regclass;
