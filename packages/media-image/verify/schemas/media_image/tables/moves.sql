-- Verify schemas/media_image/tables/moves on pg

SELECT id, batch, asset_id, mode, from_path, to_path, done_at, undone_at FROM media_image.moves WHERE false;
