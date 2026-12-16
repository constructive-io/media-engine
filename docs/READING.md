# Reading

`media read` turns a scanned document into text you can trust, or tells you
exactly where you cannot. It reads a picture or every page of a PDF with more
than one reader, keeps every reading, compares them word by word and writes
the text with a report of what to look at.

```sh
pip install ".[reading]"
media read scan.pdf scan.md
```

```
87 pages: 2 from the PDF's own text, 85 read by http:olmOCR-2-7B-1025-mlx-8bit, http:PaddleOCR-VL-1.6-5bit, onnx:ppocrv6_small
  180 disagreements, 110 to look at; 4 loops; 16 readings far from the others' count; 1 of 3 totals do not add up; 26 lines read unsurely
  pages to look at: 1, 4, 5, 6, 32, 35, 44, 55, 59, 60, 61, 62, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 85
scan.md; checks in scan.checks/report.md
```

That is a real run, on a scanned legal document of 87 typewritten pages with
signatures, notary stamps, a table and ten pages of floor plans. The main
reader's text matched a transcription whose every disagreement had been settled against the page, in 99.4%
of its words; most of the rest were the hand transcription's own choices
(headings, form boxes left out). Of the 110 disagreements to look at, 5 were
on the 54 pages of body text; the others were on the signature and notary
pages (handwriting) and the plans. Every word the fast second reader had
quietly put right (a "from" the page misspells read as "form", a name spelled
as it is more often spelled) was settled by the witness for the main reader and the page.
The second reader looped on four plan sheets, each caught, and the table's
total was checked three times: two readers add up, and the third read a decimal
point as a space, which the report names. Reading it again took four seconds.

## What it does with each page

1. **A PDF's own text comes first.** A page made by a program carries its
   words, and nothing reads better than those. A page with ten words or more
   of its own is taken as it is; `--no-own-text` reads it anyway.
2. **Every other page is drawn and read** (`--dpi`, 200 by default) by each
   reader in turn: the main reader, then the second, then any witnesses.
3. **Every reading is kept**, in the engine's database (`media_image.readings`,
   in the `media-image` module) or, when the database has no such table, in the
   work folder. A page is known by the file it is in and its number, so reading
   the document again reads only what was not read before: a new page, a new
   reader, a new model or a new prompt. `--redo` reads everything again.
4. **The readings are checked against each other** (below).
5. **The main reader's text is written**, page by page, each page after a
   `<!-- page N -->` comment, unless the main reader looped or lost words on
   that page and another reader did not: then the other's is written, and the
   report says so.

## The readers

`--reader` names them, the main reader first, as `ADAPTER[:MODEL][@URL]`;
`CONSTRUCTIVE_MEDIA_READERS` sets them for good, with commas between. With
neither, a model on the server the reading slot names
(`CONSTRUCTIVE_MEDIA_URL_READING` and `CONSTRUCTIVE_MEDIA_MODEL_READING`) is
the main reader, and the built-in one checks it. With nothing served, the
built-in reader reads alone, and the report says that nothing was compared.

```sh
export CONSTRUCTIVE_MEDIA_READERS="http:mlx-community/olmOCR-2-7B-1025-mlx-8bit@http://127.0.0.1:8090/v1,http:mlx-community/PaddleOCR-VL-1.6-5bit@http://127.0.0.1:8091/v1,onnx"
```

Choose readers from different families. What was learned on one hard
document (see [Reading in ADAPTERS.md](./ADAPTERS.md#reading) for the
measurements and how to serve each model on a Mac):

- **Main:** the most faithful reader, even if slow. olmOCR 2 kept the page's
  own wording, its typing errors included, everywhere the readers disagreed.
- **Second:** a fast reader of another family. PaddleOCR-VL is good on tables,
  but quietly puts words right that the page spells otherwise, which is
  exactly what the comparison catches.
- **Witness:** the built-in reader. It never loops, counts any line it left
  out as too unsure, and says where every line is, which is what the crops in
  the report are cut by.

A reader that fails on a page (its server down, say) is left out of that page,
and the report says so; the run goes on.

## The checks

| Check | What it catches |
| --- | --- |
| Word by word | Where the main and second reader disagree, the witnesses say which they read, with two words either side. A disagreement the witnesses settle for the main reader is counted and not shown; one they settle for the second, or do not settle, is listed with a crop of the page |
| Words counted | A reader with far more words than the others' median (a fifth more, and at least 12 words) has very likely looped; far fewer, it dropped text |
| Loops | The same words over and over, or a model that stopped for want of room |
| Sums | A row that says it is a total is added up from the rows above it, column by column; a row with more numbers than the others (a number read as two, "45 00" for 45.00) is named |
| Hard to read | Lines the built-in reader was unsure of, with a crop each: handwriting, stamps, smudges. No reader reads handwriting reliably: read those by eye |

A page number one reader writes and another leaves out is not a disagreement.

## The report

Beside `OUT.md`, the folder `OUT.checks/` holds:

- `report.md`: the readers and their roles, the totals, a table of the pages
  to look at and why, and for each such page every disagreement to look at,
  with what each reader read, which the witnesses sided with, and a crop of
  the page; the sums; the lines read unsurely.
- `report.json`: the same as data, for an agent to settle disagreements by. Each
  page lists its `crops` and, beside them, where the line is in each (`boxes`:
  left, top, width and height as shares of the crop under its label).
- `crops/`: a strip of the page around each disagreement and each unsure line,
  the line boxed.

## Settling what they disagree on

```sh
media read scan.pdf scan.md --settle     # read, then serve the page at http://127.0.0.1:8792/
```

The page shows one disagreement at a time: the crop of the page, opened on
the line it is in, and under it what the main and the second reader read, each
where it stands in the sentence with the letters that differ marked, and which
of them the witnesses read. Settle it with a key or a click, and the page goes
on to the next one still to settle:

| Key | What |
| --- | --- |
| `1`, `2` | As the main reader read it, as the second did |
| `E` | Type what the page says when neither is right (`Enter` keeps it; kept empty, nothing is there) |
| `U` | Take a choice back: the main reader's words stand again |
| `⌘Z` / `Ctrl-Z` | Undo the last thing done |
| `←` `→`, `N`, `Home`, `End` | The one before or after, the next still to settle, the first, the end |
| `+` `-` `0`, pinch or `⌘`/`Ctrl`-scroll, drag, double-click | Look closer at the crop, move about it, go back to the line |
| `?` | The keys |
| `⌘K` / `Ctrl-K` | Everything the page can do, to search and choose |

A row along the bottom has every disagreement with what was read and whether
it is settled, and the header counts them (`7 of 23 settled`). The end of the
row says what is left, or, when all are settled, how each was and which
choices could not be placed. Disagreements a person had settled before the
document was last read are in the row too, without a crop, to change or take
back.

Your name is asked once and kept with every choice (it starts as
`CONSTRUCTIVE_MEDIA_PERSON` when that is set). A choice is kept (in
`media_image.reading_choices`, or the work folder) and put into `scan.md` at
once, and again each time the document is read, for as long as the readers
read that place the same way. The report then lists it as settled by that
person. Picking another reading changes it where the first was put; taking it
back puts the main reader's words back and forgets the choice. A choice that
cannot be placed (the words around it are not found once and once only) is
kept and said, for you to put in by hand.

The page is served on `127.0.0.1` only, to a browser that asks for it by that
name, and changes nothing without the token it was served with. It sends only
its own files and the crops of the document's report. It is built from
`apps/pages` (`src/settle`).

## Checking a reader

```sh
media eval reading --adapter onnx
media eval reading --adapter http:mlx-community/olmOCR-2-7B-1025-mlx-8bit@http://127.0.0.1:8090/v1 --pages checked/
```

Reads pages whose words are known, once each, and scores each: a page passes
with at most 5% of its words read wrong (a word put wrong, left out or made up
counts once; a `$` read as `S` is wrong; case is not). With no `--pages`, three
made-up typed pages are drawn: a sum of money, a table, a date. They check the
plumbing more than they measure a reader: a clean drawn page is easier than a
scan. `--pages FOLDER` reads your own: each picture with a `.txt` of its words
beside it, checked by a person. The run is added to `evals.jsonl` in the
engine's home with the reader's name and model, so readers can be compared.

## Settings

| Setting | What |
| --- | --- |
| `--reader SPEC` (again for each) or `CONSTRUCTIVE_MEDIA_READERS` | The readers, the main one first |
| `--pages 1-3,7` | Only these pages |
| `--dpi 200` | How finely a page of a PDF is drawn |
| `--no-own-text` | Read pages that have text of their own too |
| `--redo` | Read every page again |
| `--lines`, `--json` | Print each reader's lines, with where each is and how sure, and check nothing |
| `--settle`, `--port 8792` | Then serve the page to settle each disagreement |

## A page, a slide or a frame

`media read page.png` reads one picture and prints it; `--lines` prints each
line with its box and confidence. The same slot reads words on a slide or a
frame of a video.
