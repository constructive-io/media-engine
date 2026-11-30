-- Verify schemas/media_image/tables/photos on pg

SELECT asset_id, width, height, camera, taken_at, taken_precision, taken_source, looked_at, model
  FROM media_image.photos WHERE false;
