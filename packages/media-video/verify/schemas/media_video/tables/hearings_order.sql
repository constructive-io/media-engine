-- Verify schemas/media_video/tables/hearings_order on pg

DO $$
BEGIN
  ASSERT (SELECT to_regclass('media_video.hearings_heard_at_idx') IS NOT NULL), 'hearings_heard_at_idx missing';
  ASSERT (SELECT to_regclass('media_video.sightings_seen_at_idx') IS NOT NULL), 'sightings_seen_at_idx missing';
END $$;
