-- Deploy schemas/media_watch/tables/inbox_kind to pg

-- requires: schemas/media_watch/tables/inbox

-- The inbox is the ticket table: each row is something to look at, from a source (a recorder, a folder,
-- an upload) and of a kind. The kind decides which pipeline (an FBP graph) handles it; `security` rows are
-- triaged by the place's rules and may be escalated, other kinds name their own graph. Existing rows are security.
ALTER TABLE media_watch.inbox ADD COLUMN kind text NOT NULL DEFAULT 'security';
CREATE INDEX inbox_kind_status_idx ON media_watch.inbox (kind, status);

COMMENT ON COLUMN media_watch.inbox.kind IS 'what to do with the ticket: security is triaged and maybe escalated; any other kind is routed to the graph its route names';
