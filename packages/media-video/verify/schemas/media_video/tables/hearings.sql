-- Verify schemas/media_video/tables/hearings on pg

SELECT id, fingerprint, recipe, adapter, model, language, prompt, settings, seconds, segments, took_s, heard_at
  FROM media_video.hearings WHERE false;
SELECT path, size, mtime, fingerprint, seen_at FROM media_video.sightings WHERE false;
