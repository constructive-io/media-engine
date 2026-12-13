-- Verify schemas/media_watch/tables/inbox_kind on pg

SELECT kind FROM media_watch.inbox WHERE false;
SELECT 'media_watch.inbox_kind_status_idx'::regclass;
