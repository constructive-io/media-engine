-- Verify schemas/media_watch/tables/frames on pg

SELECT asset_id, camera_id, seen_at, width, height, looked_at, model, created_at FROM media_watch.frames WHERE false;
