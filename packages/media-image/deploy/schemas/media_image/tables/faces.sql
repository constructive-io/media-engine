-- Deploy schemas/media_image/tables/faces to pg

-- requires: schemas/media_image/tables/photos

-- Every face in every photograph.
--
-- A model finds a face and puts it into numbers (`embedding`), close together
-- for one person and apart for two. Who it is comes from a person, never from
-- the model: `persona_id` is set only when somebody says so. What the model
-- thinks is kept apart, in `suggested_id`, with how alike (`likeness`), for a
-- person to confirm or turn down; a turned-down guess goes into `not_ids` and
-- is not offered again.
--
-- Every named face stays an example of that person. Faces are compared with
-- all of someone's faces rather than with one average, because a family
-- collection holds the same person at five and at fifty.
--
-- `clear` marks the faces good enough to compare: big enough, sure enough and
-- facing the camera. A blur at the back of a crowd is kept, so it can still be
-- named by hand, but it is not grouped or guessed at.
--
-- A face a person drew by hand, that no model found, has no numbers and its
-- model is 'person'.
CREATE TABLE media_image.faces (
  id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  asset_id     uuid NOT NULL REFERENCES media_image.photos(asset_id) ON DELETE CASCADE,
  idx          integer NOT NULL CHECK (idx >= 0),
  model        text NOT NULL,
  x            double precision NOT NULL CHECK (x >= 0 AND x <= 1),
  y            double precision NOT NULL CHECK (y >= 0 AND y <= 1),
  w            double precision NOT NULL CHECK (w > 0 AND w <= 1),
  h            double precision NOT NULL CHECK (h > 0 AND h <= 1),
  score        real,
  pixels       integer,
  landmarks    real[],
  embedding    real[],
  clear        boolean NOT NULL DEFAULT false,
  persona_id   uuid REFERENCES media.personas(id) ON DELETE SET NULL,
  named_at     timestamptz,
  suggested_id uuid REFERENCES media.personas(id) ON DELETE SET NULL,
  likeness     real,
  not_ids      uuid[] NOT NULL DEFAULT '{}',
  group_no     integer,
  ignored      boolean NOT NULL DEFAULT false,
  created_at   timestamptz NOT NULL DEFAULT now(),
  UNIQUE (asset_id, model, idx),
  CHECK ((model = 'person') = (embedding IS NULL))
);
CREATE INDEX faces_group_no_idx ON media_image.faces (group_no) WHERE group_no IS NOT NULL;

COMMENT ON COLUMN media_image.faces.x IS 'the left of the box, as a share of the photograph''s width the right way up';
COMMENT ON COLUMN media_image.faces.pixels IS 'how many pixels across the face is in the photograph';
COMMENT ON COLUMN media_image.faces.embedding IS 'the face as numbers, at unit length, in the numbers of `model`';
COMMENT ON COLUMN media_image.faces.persona_id IS 'whose face it is, as a person said';
COMMENT ON COLUMN media_image.faces.suggested_id IS 'whose face the model thinks it is, until a person says';
COMMENT ON COLUMN media_image.faces.likeness IS 'how alike it is to the suggested person''s named faces, 0 to 1';
COMMENT ON COLUMN media_image.faces.not_ids IS 'people a person has said it is not';
COMMENT ON COLUMN media_image.faces.group_no IS 'faces nobody has named that look like one person share a number';
COMMENT ON COLUMN media_image.faces.ignored IS 'not a face, or nobody to name: not asked about again';
