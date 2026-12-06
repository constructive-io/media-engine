-- Deploy schemas/media/tables/notes to pg

-- requires: schemas/media

-- What people and models have said about a file, mirrored from its notes file.
--
-- The record is the notes file beside the media (`NAME.media-notes.json`, the
-- spec in docs/MEDIA-NOTES.md): it travels with the file, any program can read
-- it, and it outlives this database. This table is an index of those files, so
-- a question across thousands of them ("every stretch where this person is
-- speaking and the sound is good") is one query rather than a walk over a
-- drive. `media notes index FOLDER` fills it; dropping it loses nothing.
--
-- A note is one row by its id (a ULID, unique wherever the note is copied).
-- The file is keyed by content, not path: `subject_hash` is the notes file's
-- `subject.hash` (`qh1:` and the quick hash media.assets keeps as
-- content_hash; `set:` for a take), so a renamed or moved file keeps its rows.
-- `path` is only where its notes file was last seen.
--
-- The current view (people over models, newer over older, withdrawn and
-- replaced notes dropped) is worked out by the readers from the whole log, as
-- the spec says, not stored: the rows are the log.
CREATE TABLE media.notes (
  id            text PRIMARY KEY CHECK (id ~ '^[0-9A-HJKMNP-TV-Z]{26}$'),
  subject_hash  text NOT NULL,
  kind          text NOT NULL,
  -- `by` and `for` of the note: person:…, model:…@…, rule:…, engine:…, app:….
  said_by       text NOT NULL,
  said_for      text,
  at            timestamptz NOT NULL,
  -- `when`, in the subject's own clock; both null for the whole file.
  start_s       double precision,
  end_s         double precision,
  -- `where`: a box, a point, a track, a face or a crop, in fractions of the picture.
  place         jsonb,
  who           text[] NOT NULL DEFAULT '{}',
  value         jsonb NOT NULL DEFAULT '{}',
  sign          smallint CHECK (sign IN (-1, 1)),
  sure          real CHECK (sure BETWEEN 0 AND 1),
  why           text,
  -- A copy carried back from what was made from the subject: from which file, which note.
  via           jsonb,
  via_note      text,
  replaces      text[] NOT NULL DEFAULT '{}',
  withdraws     text[] NOT NULL DEFAULT '{}',
  -- The note as written, keys this table has no column for included.
  note          jsonb NOT NULL,
  path          text NOT NULL,
  CHECK ((start_s IS NULL) = (end_s IS NULL) AND (start_s IS NULL OR start_s <= end_s))
);
CREATE INDEX notes_subject_kind_idx ON media.notes (subject_hash, kind);
CREATE INDEX notes_kind_idx ON media.notes (kind);
CREATE INDEX notes_at_idx ON media.notes (at);
CREATE INDEX notes_who_idx ON media.notes USING gin (who);
CREATE INDEX notes_via_note_idx ON media.notes (via_note) WHERE via_note IS NOT NULL;
