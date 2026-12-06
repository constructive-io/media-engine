-- Verify schemas/media/tables/notes on pg

SELECT id, subject_hash, kind, said_by, said_for, at, start_s, end_s, place, who, value, sign, sure, why, via,
       via_note, replaces, withdraws, note, path
  FROM media.notes WHERE false;
