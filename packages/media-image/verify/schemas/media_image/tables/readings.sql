-- Verify schemas/media_image/tables/readings on pg

SELECT id, page, reader, model, recipe, text, lines, cut_off, notes, seconds, created_at
  FROM media_image.readings WHERE false;
