-- Verify schemas/media_watch/tables/cameras on pg

SELECT id, slug, name, source, source_name, meta, created_at FROM media_watch.cameras WHERE false;
