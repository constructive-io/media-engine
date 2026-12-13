-- Deploy schemas/media_watch to pg

-- requires: media-core:schemas/media/tables/notes

CREATE SCHEMA media_watch;
COMMENT ON SCHEMA media_watch IS
  'Cameras that record a place: stills taken from their recordings at known moments, and the '
  'people, vehicles and plates seen in them, followed from still to still and grouped across '
  'cameras by how they look. The people are media.personas, the same rows a face or a voice is '
  'named with, and only a person ever says who someone is.';
