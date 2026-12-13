-- Verify schemas/media_watch/indexes/queried on pg

SELECT 'media_watch.sightings_persona_id_idx'::regclass;
SELECT 'media_watch.inbox_decided_at_idx'::regclass;
SELECT 'media_watch.objects_deleted_at_idx'::regclass;

DO $$
BEGIN
  IF EXISTS (
    SELECT 1
      FROM pg_index i
      JOIN pg_class c ON c.oid = i.indexrelid
      JOIN pg_namespace n ON n.oid = c.relnamespace
     WHERE n.nspname = 'media_watch'
       AND c.relname = 'sightings_persona_id_idx'
       AND i.indpred IS NOT NULL
  ) THEN
    RAISE EXCEPTION 'sightings_persona_id_idx is still partial and does not cover the foreign key';
  END IF;
END $$;
