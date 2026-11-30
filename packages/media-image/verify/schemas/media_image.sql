-- Verify schemas/media_image on pg

SELECT 1 / count(*) FROM pg_namespace WHERE nspname = 'media_image';
