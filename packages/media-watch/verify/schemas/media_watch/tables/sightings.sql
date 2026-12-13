-- Verify schemas/media_watch/tables/sightings on pg

SELECT id, asset_id, kind, label, x, y, w, h, score, model, appearance, appearance_model, reid, reid_model,
       track_no, group_no, persona_id, named_at, created_at
  FROM media_watch.sightings WHERE false;
