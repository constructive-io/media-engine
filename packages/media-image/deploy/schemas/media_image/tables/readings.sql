-- Deploy schemas/media_image/tables/readings to pg

-- requires: schemas/media_image/tables/alike

-- What each reader read on each page, so a page is read once by each.
--
-- A page is known by `page`: the SHA-256 of the file it is in, and for a page
-- of a PDF its number and how finely it was drawn (`<sha256>:p12@200`). The
-- same page of the same file is the same page wherever the file is kept and
-- however often it is read; a file that changes is a new file.
--
-- A reading is kept for each reader: the adapter that read it (`reader`), its
-- `model`, and its `recipe` (anything else that shaped what it read, such as
-- the prompt a model was asked with). A page read again by the same reader is
-- not read again; another model or another prompt reads it afresh.
--
-- `text` is what the reader wrote, in its own order and its own markup.
-- `lines` are its lines, each with where it is on the page and how sure the
-- reader was, when the reader says. `cut_off` is true when it stopped because
-- it ran out of room, which a model that goes round in a loop does.
CREATE TABLE media_image.readings (
  id         uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  page       text NOT NULL CHECK (page <> ''),
  reader     text NOT NULL CHECK (reader <> ''),
  model      text NOT NULL,
  recipe     text NOT NULL DEFAULT '',
  text       text NOT NULL,
  lines      jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(lines) = 'array'),
  cut_off    boolean NOT NULL DEFAULT false,
  notes      text[] NOT NULL DEFAULT '{}',
  seconds    real CHECK (seconds >= 0),
  created_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (page, reader, model, recipe)
);

COMMENT ON COLUMN media_image.readings.page IS 'the SHA-256 of the file the page is in, and for a page of a PDF :p<number>@<dots an inch>';
COMMENT ON COLUMN media_image.readings.recipe IS 'what else shaped the reading, such as a hash of the prompt; empty for nothing';
COMMENT ON COLUMN media_image.readings.lines IS 'each line: text, box (left, top, width, height as shares of the page) and confidence, or null where the reader does not say';
COMMENT ON COLUMN media_image.readings.cut_off IS 'the reader stopped because it ran out of room: very likely a loop';
