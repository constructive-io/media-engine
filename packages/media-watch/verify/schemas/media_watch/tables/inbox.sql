-- Verify schemas/media_watch/tables/inbox on pg

SELECT key, camera, seen_at, source, event_id, status, decision, reason, facts, sidecar, probe, assets, created_at, decided_at, images_removed_at FROM media_watch.inbox WHERE false;
SELECT bucket, key, item, role, size, sha256, content_type, seen_at, created_at, deleted_at FROM media_watch.objects WHERE false;
SELECT id, item, graph, depth, executor, verdict, next, reason, result, started_at, seconds FROM media_watch.escalations WHERE false;
SELECT name, at, updated_at FROM media_watch.cursors WHERE false;
