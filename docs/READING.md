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
- `report.json`: the same as data, for an agent to settle disagreements by.
- `crops/`: a strip of the page around each disagreement and each unsure line,
  the line boxed.

## Settings

| Setting | What |
| --- | --- |
| `--reader SPEC` (again for each) or `CONSTRUCTIVE_MEDIA_READERS` | The readers, the main one first |
| `--pages 1-3,7` | Only these pages |
| `--dpi 200` | How finely a page of a PDF is drawn |
| `--no-own-text` | Read pages that have text of their own too |
| `--redo` | Read every page again |
| `--lines`, `--json` | Print each reader's lines, with where each is and how sure, and check nothing |

## A page, a slide or a frame

`media read page.png` reads one picture and prints it; `--lines` prints each
line with its box and confidence. The same slot reads words on a slide or a
frame of a video.
