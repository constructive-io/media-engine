-- Verify schemas/media_image/tables/reading_choices on pg

SELECT id, page, main, second, before, after, chosen, chosen_by, chosen_at
  FROM media_image.reading_choices WHERE false;
