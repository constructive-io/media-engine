-- Verify schemas/media_image/tables/alike on pg

SELECT looks, sharpness FROM media_image.photos WHERE false;
SELECT a, b, distance, edges, turn, sure, verdict FROM media_image.alike WHERE false;
SELECT sha256, quick_hash, keeper, merged_at FROM media_image.merged WHERE false;
