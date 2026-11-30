-- Verify schemas/media_image/tables/sorting on pg

SELECT sha256, photo_id, done_at, sorted_into FROM media_image.photos WHERE false;
SELECT path, asset_id, sha256, seen_at FROM media_image.copies WHERE false;
SELECT persona_id, short_name FROM media_image.people WHERE false;
