-- Revert schemas/media_watch/tables/inbox from pg

DROP TABLE IF EXISTS media_watch.cursors;
DROP TABLE IF EXISTS media_watch.escalations;
DROP TABLE IF EXISTS media_watch.objects;
DROP TABLE IF EXISTS media_watch.inbox;
