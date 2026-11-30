-- Deploy schemas/media_image to pg

-- requires: media-core:schemas/media/tables/geometry

CREATE SCHEMA media_image;
COMMENT ON SCHEMA media_image IS
  'Photographs: when each was taken and how that is known, the faces in each and whose '
  'they are, and every file renamed or copied to put a collection in order. The people '
  'are media.personas, the same rows a voice is named with.';
