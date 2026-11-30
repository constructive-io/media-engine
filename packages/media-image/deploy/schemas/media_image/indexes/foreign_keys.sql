-- Deploy schemas/media_image/indexes/foreign_keys to pg

-- requires: schemas/media_image/tables/moves

-- Every foreign key leads an index, so deleting a parent row or joining across
-- the key does not scan the child table. faces.asset_id leads its unique key
-- (asset_id, model, idx), which serves it.
CREATE INDEX faces_persona_id_fk_idx ON media_image.faces (persona_id);
CREATE INDEX faces_suggested_id_fk_idx ON media_image.faces (suggested_id);
CREATE INDEX moves_asset_id_fk_idx ON media_image.moves (asset_id);
