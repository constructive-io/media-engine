-- Verify schemas/media_watch on pg

SELECT 1 / count(*) FROM pg_namespace WHERE nspname = 'media_watch';
