-- Verify schemas/media_image/tables/faces on pg

SELECT id, asset_id, idx, model, x, y, w, h, score, pixels, landmarks, embedding, clear,
       persona_id, named_at, suggested_id, likeness, not_ids, group_no, ignored
  FROM media_image.faces WHERE false;
