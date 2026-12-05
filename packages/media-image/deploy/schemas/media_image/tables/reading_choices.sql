-- Deploy schemas/media_image/tables/reading_choices to pg

-- requires: schemas/media_image/tables/readings

-- What a person settled where two readers disagreed on a page.
--
-- A disagreement is known by the page (`page`, as in media_image.readings),
-- what the main and the second reader read there, and a few words either side
-- as the main reader read them. What the page says (`chosen`) is a person's
-- word, kept with who said it and when, and put into the text each time the
-- document is read again, for as long as the readers read it the same way.
CREATE TABLE media_image.reading_choices (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  page       text NOT NULL CHECK (page <> ''),
  main       text NOT NULL,
  second     text NOT NULL,
  before     text NOT NULL DEFAULT '',
  after      text NOT NULL DEFAULT '',
  chosen     text NOT NULL,
  chosen_by  text NOT NULL CHECK (chosen_by <> ''),
  chosen_at  timestamptz NOT NULL DEFAULT now(),
  UNIQUE (page, main, second, before, after)
);

COMMENT ON COLUMN media_image.reading_choices.chosen IS 'what the page says there, as a person read it: one reader''s words, or their own';
COMMENT ON COLUMN media_image.reading_choices.chosen_by IS 'who settled it';
