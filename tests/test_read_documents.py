"""A document read into Markdown by several readers, and checked: pages, readings kept, the checks, the report.

No model runs here. Readers are stand-ins that read what the test wrote for them; PDFs are made by hand, one with
text of its own and one that is only a picture; pages are drawn with pillow.
"""

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from constructive_media.reading import Line, Reading, ReadingError, Spec, check, document, pages
from constructive_media.reading.store import DatabaseStore, FileStore
from tests.support import DatabaseTest, settings_in

HAVE_PIL = importlib.util.find_spec("PIL") is not None
HAVE_PDFIUM = importlib.util.find_spec("pypdfium2") is not None


def text_pdf(path: Path, lines) -> Path:
    """A one-page PDF whose text is its own, written by hand."""
    content = "BT /F1 12 Tf 72 720 Td " + " ".join(f"({line}) Tj 0 -16 Td" for line in lines) + " ET"
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
               "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
               "/Resources << /Font << /F1 5 0 R >> >> >>",
               f"<< /Length {len(content)} >>\nstream\n{content}\nendstream",
               "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out, offsets = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, start=1):
        offsets.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode()
    table = len(out)
    out += f"xref\n0 {len(objects) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{offset:010d} 00000 n \n".encode() for offset in offsets)
    out += f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\nstartxref\n{table}\n%%EOF\n".encode()
    path.write_bytes(out)
    return path


def drawn_page(path: Path, rows=("ARTICLE ONE", "The rent is due at lease thirty days ahead.")) -> Path:
    from PIL import Image, ImageDraw

    image = Image.new("RGB", (600, 300), "white")
    draw = ImageDraw.Draw(image)
    for k, row in enumerate(rows):
        draw.text((20, 20 + 40 * k), row, fill="black")
    image.save(path)
    return path


class StandIn:
    """A reader that reads what it was told to, page by page, and counts how often it was asked."""

    def __init__(self, name, model, said, boxes=False, fails=False):
        self.name, self.model, self.recipe = name, model, ""
        self.said, self.boxes, self.fails, self.asked = said, boxes, fails, 0

    def read(self, picture):
        self.asked += 1
        if self.fails:
            raise ReadingError("the server did not answer")
        text = self.said if isinstance(self.said, str) else self.said.pop(0)
        rows = text.splitlines()
        lines = tuple(Line(row, (0.03, 0.06 + 0.13 * k, 0.9, 0.06) if self.boxes else None,
                           0.95 if self.boxes else None) for k, row in enumerate(rows))
        return Reading(text, lines, self.name, self.model, 0.1)


class PagesTest(unittest.TestCase):
    def test_page_numbers_are_chosen_as_written(self):
        self.assertEqual(pages.wanted(None, 3), [1, 2, 3])
        self.assertEqual(pages.wanted("1-2, 5,9", 6), [1, 2, 5])
        for chosen in ("2-1", "a", "0"):
            with self.subTest(chosen=chosen), self.assertRaises(ReadingError):
                pages.wanted(chosen, 6)
        self.assertEqual(pages.numbered([pages.Page(n, "") for n in (1, 2, 3, 7, 9, 10)]), "1-3, 7, 9-10")

    def test_a_picture_is_one_page_known_by_its_bytes(self):
        with tempfile.TemporaryDirectory() as folder:
            picture = Path(folder) / "page.png"
            picture.write_bytes(b"made up")
            (page,) = pages.pages(picture, Path(folder) / "work")
            self.assertEqual((page.number, page.picture, page.text), (1, picture, None))
            self.assertEqual(page.key, pages.digest(picture))
            with self.assertRaises(ReadingError):
                list(pages.pages(Path(folder) / "page.txt", Path(folder)))

    @unittest.skipUnless(HAVE_PDFIUM and HAVE_PIL, "needs pypdfium2 and pillow")
    def test_a_pdf_with_text_of_its_own_is_taken_as_it_is_and_one_without_is_drawn_once(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as folder:
            here = Path(folder)
            written = text_pdf(here / "written.pdf", ["The first line of the agreement, as typed.",
                                                      "The second line, with the number 42 in it."])
            (page,) = pages.pages(written, here / "work")
            self.assertIsNone(page.picture)
            self.assertIn("number 42", page.text)
            (page,) = pages.pages(written, here / "work", own_text=False, dpi=100)
            self.assertTrue(page.key.endswith(":p1@100"))
            with Image.open(page.picture) as drawn:
                self.assertEqual(drawn.size, (850, 1100))
            Image.new("RGB", (612, 792), "white").save(here / "scanned.pdf")
            (scanned,) = pages.pages(here / "scanned.pdf", here / "work")
            self.assertIsNotNone(scanned.picture)
            made = scanned.picture.stat().st_mtime_ns
            (again,) = pages.pages(here / "scanned.pdf", here / "work")
            self.assertEqual((again.picture, again.picture.stat().st_mtime_ns), (scanned.picture, made))


class CheckTest(unittest.TestCase):
    def test_what_a_model_wrote_is_put_in_one_plain_form(self):
        written = ("---\nprimary_language: en\n---\n# Title\n\n**Section 1.1** “Owner” — the\\_owner\n\n"
                   "<table><tr><td>Unit</td><td>Area</td></tr><tr><td>101</td><td>889</td></tr></table>\n"
                   "Contents .............. 4")
        self.assertEqual([w.text for w in check.words(check.clean(written))],
                         ["Title", "Section", "1.1", '"Owner"', "-", "the_owner", "Unit", "Area", "101", "889",
                          "Contents", "4"])

    def test_a_word_the_second_reader_put_right_is_settled_by_the_witness(self):
        main = Reading("Notice at lease thirty (30) days before.")
        second = Reading("Notice at least thirty (30) days before.")
        witness = Reading("Notice at lease thirty (30) days before.")
        (difference,) = check.compare(main, second, {"witness": witness})
        self.assertEqual((difference.main, difference.second), ("lease", "least"))
        self.assertTrue(difference.settled)
        self.assertEqual(difference.for_main, ["witness"])

    def test_the_main_reader_alone_against_the_witness_is_for_a_person_to_look_at(self):
        main = Reading("The mortgage holder shall be told.")
        second = Reading("The mortgagee holder shall be told.")
        (difference,) = check.compare(main, second, {"witness": Reading("The mortgagee holder shall be told.")})
        self.assertFalse(difference.settled)
        self.assertIn("main reader may have put it wrong", difference.why)

    def test_a_word_left_out_is_not_settled_by_the_words_around_it(self):
        main = Reading("one two three four five six")
        second = Reading("one two four five six")
        (difference,) = check.compare(main, second, {"witness": Reading("one two three four five six")})
        self.assertEqual((difference.main, difference.second), ("three", ""))
        self.assertEqual((difference.for_main, difference.for_second), (["witness"], []))

    def test_a_page_number_one_reader_left_out_is_no_disagreement(self):
        main = Reading("the last words of the page")
        for number in ("12", "-12-", "- 12 -", "-iv-"):
            with self.subTest(number=number):
                self.assertEqual(check.compare(main, Reading(f"the last words of the page\n{number}"), {}), [])

    def test_a_reader_far_from_the_others_count_is_named_and_which_way(self):
        found = check.apart({"a": 300, "b": 310, "c": 900, "d": 40})
        self.assertIn("a loop", found["c"])
        self.assertIn("dropped", found["d"])
        self.assertNotIn("a", found)
        self.assertEqual(check.apart({"only": 5}), {})

    def test_a_loop_is_the_same_words_over_and_over_or_a_reader_cut_off(self):
        looped = Reading("Article 1. " + "the owner shall pay the dues " * 8 + "and so on")
        self.assertIn("6 times running".split()[1], check.loop(looped))
        self.assertIsNone(check.loop(Reading("0 0 0 0 a short row of noughts in a table")))
        self.assertEqual(check.loop(Reading("fine words", cut_off=True)), "it stopped where it ran out of room")

    def test_a_total_is_added_up_from_the_rows_above_and_an_odd_row_named(self):
        table = "\n".join(["Unit Lot Area %", "101 87 889 9.98", "201 88 872 9.79", "202 89 1,069 12 00",
                           "TOTAL 2,830 31.77"])
        (found,) = check.sums("a", Reading(table))
        self.assertFalse(found.right)
        self.assertEqual(found.odd, ["202 89 1,069 12 00"])
        (good,) = check.sums("a", Reading(table.replace("12 00", "12.00")))
        self.assertTrue(good.right)
        self.assertEqual(good.added, [2830.0, 31.77])
        self.assertEqual(check.numbers("($12) 1,069 7% x2"), [-12.0, 1069.0, 7.0])

    def test_a_table_written_a_cell_to_a_line_is_added_up_and_a_total_in_a_sentence_is_not(self):
        cells = "<table>\n<tr>\n<td>101</td>\n<td>889</td>\n</tr>\n<tr>\n<td>102</td>\n<td>11</td>\n</tr>\n" \
                "<tr>\n<th>TOTAL</th>\n<th>900</th>\n</tr>\n</table>"
        (found,) = check.sums("a", Reading(cells))
        self.assertTrue(found.right)
        prose = "Rows 1 2 3\n4 5 6\nThe total of the shares of 12 owners is set out in Section 4.2 for 2025."
        self.assertEqual(check.sums("a", Reading(prose)), [])

    def test_a_looping_main_reader_gives_way_to_the_second(self):
        checked = check.Checked(loops={"main": "it stopped where it ran out of room"})
        self.assertEqual(check.chosen(checked, ["main", "second"]), "second")
        self.assertEqual(check.chosen(check.Checked(), ["main", "second"]), "main")


class ReadDocumentTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.folder)
        self.settings = settings_in(self.folder)
        self.kept = FileStore(self.folder / "readings")
        self.page = self.folder / "page.png"
        if HAVE_PIL:
            drawn_page(self.page)
        else:
            self.page.write_bytes(b"made up")

    def readers(self):
        return [StandIn("http", "org/main-model", "ARTICLE ONE\nThe rent is due at lease thirty days ahead."),
                StandIn("http", "fast-model", "ARTICLE ONE\nThe rent is due at least thirty days ahead.\n12"),
                StandIn("onnx", "small", "ARTICLE ONE\nThe rent is due at lease thirty days ahead.", boxes=True)]

    def test_a_page_is_read_by_each_reader_checked_and_written_with_its_report(self):
        made = self.readers()
        out = self.folder / "out" / "doc.md"
        told = document.read(self.page, out, readers=["http:a", "http:b", "onnx"], settings=self.settings,
                             built=made, kept=self.kept)
        self.assertEqual(told["readers"], ["http:main-model", "http:fast-model", "onnx:small"])
        self.assertEqual((told["read"], told["differences"], told["to_look_at"]), (1, 1, 0))
        self.assertEqual(out.read_text(), "<!-- page 1 -->\n\nARTICLE ONE\nThe rent is due at lease thirty days ahead.\n")
        report = (out.parent / "doc.checks" / "report.md").read_text()
        self.assertIn("http:main-model (main), http:fast-model (second), onnx:small (witness)", report)
        data = json.loads((out.parent / "doc.checks" / "report.json").read_text())
        (difference,) = data["pages_done"][0]["checks"]["differences"]
        self.assertEqual((difference["main"], difference["second"], difference["settled"]), ("lease", "least", True))

    def test_reading_again_reads_nothing_already_read(self):
        made = self.readers()
        document.read(self.page, None, readers=["a", "b", "c"], settings=self.settings, built=made, kept=self.kept)
        again = self.readers()
        document.read(self.page, None, readers=["a", "b", "c"], settings=self.settings, built=again, kept=self.kept)
        self.assertEqual([r.asked for r in made], [1, 1, 1])
        self.assertEqual([r.asked for r in again], [0, 0, 0])
        document.read(self.page, None, readers=["a", "b", "c"], settings=self.settings, built=again, kept=self.kept,
                      redo=True)
        self.assertEqual([r.asked for r in again], [1, 1, 1])

    @unittest.skipUnless(HAVE_PIL, "needs pillow")
    def test_a_disagreement_to_look_at_comes_with_a_crop_of_the_page(self):
        made = [StandIn("http", "main", "ARTICLE ONE\nThe rent is due at lease thirty days ahead."),
                StandIn("http", "fast", "ARTICLE ONE\nThe rent is due at least thirty days ahead."),
                StandIn("onnx", "small", "ARTICLE ONE\nThe rent is due at least thirty days ahead.", boxes=True)]
        out = self.folder / "doc.md"
        told = document.read(self.page, out, readers=["a", "b", "c"], settings=self.settings, built=made,
                             kept=self.kept)
        self.assertEqual(told["to_look_at"], 1)
        self.assertEqual(told["flagged"], [1])
        crop = self.folder / "doc.checks" / "crops" / "p001-01.png"
        self.assertTrue(crop.is_file())
        self.assertIn("crops/p001-01.png", (self.folder / "doc.checks" / "report.md").read_text())

    def test_a_reader_that_fails_does_not_fail_the_run_and_a_looping_main_gives_way(self):
        made = [StandIn("http", "main", "dues " * 200, fails=False), StandIn("http", "down", "", fails=True),
                StandIn("onnx", "small", "The dues are paid monthly by every owner.")]
        made[0].said = "the dues " * 60
        told = document.read(self.page, self.folder / "doc.md", readers=["a", "b", "c"], settings=self.settings,
                             built=made, kept=self.kept)
        (done,) = told["done"]
        self.assertEqual(done.by, "onnx:small")
        self.assertIn("http:down", done.failed)
        self.assertTrue(any("looped" in flag for flag in done.flags))
        self.assertIn("The dues are paid monthly", (self.folder / "doc.md").read_text())

    def test_with_one_reader_the_page_is_still_read_and_the_report_says_so(self):
        told = document.read(self.page, self.folder / "doc.md", readers=["onnx"], settings=self.settings,
                             built=[StandIn("onnx", "small", "Some words.", boxes=True)], kept=self.kept)
        self.assertEqual((told["read"], told["read_once"]), (1, 1))
        self.assertIn("read by one reader only", (self.folder / "doc.checks" / "report.md").read_text())

    def test_the_readers_are_those_named_else_set_else_a_served_model_and_the_built_in_one(self):
        self.assertEqual(document.readers_for(["onnx"], self.settings), [Spec("onnx")])
        self.assertEqual(document.readers_for(None, settings_in(self.folder, readers=("http:m", "onnx"))),
                         [Spec("http", "m"), Spec("onnx")])
        served = settings_in(self.folder, urls={"reading": "http://127.0.0.1:1/v1"}, models={"reading": "m"})
        self.assertEqual(document.readers_for(None, served), [Spec("http"), Spec("onnx")])
        self.assertEqual(document.readers_for(None, self.settings), [Spec("onnx")])

    def test_media_read_writes_the_text_and_says_what_the_checks_found(self):
        from constructive_media.cli import main

        out = self.folder / "doc.md"
        printed = io.StringIO()
        made = self.readers()
        real = document.read

        def read(*args, **kwargs):
            return real(*args, **{**kwargs, "settings": self.settings, "built": made, "kept": self.kept})

        with mock.patch.object(document, "read", side_effect=read), contextlib.redirect_stdout(printed), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["read", str(self.page), str(out), "--reader", "a", "--reader", "b",
                                   "--reader", "c"]), 0)
        said = printed.getvalue()
        self.assertIn("1 pages: 0 from the PDF's own text, 1 read by http:main-model, http:fast-model, onnx:small", said)
        self.assertIn("1 disagreements, 0 to look at", said)
        self.assertTrue(out.is_file())


class FileStoreTest(unittest.TestCase):
    def test_a_reading_is_found_again_by_page_reader_model_and_recipe(self):
        with tempfile.TemporaryDirectory() as folder:
            kept = FileStore(Path(folder))
            got = Reading("WORDS", (Line("WORDS", (0.1, 0.1, 0.2, 0.05), 0.9),), "onnx", "small", 0.5)
            kept.put("abc:p1@200", got, "r1")
            self.assertEqual(kept.get("abc:p1@200", "onnx", "small", "r1"), got)
            self.assertIsNone(kept.get("abc:p1@200", "onnx", "small", "r2"))
            self.assertIsNone(kept.get("abc:p2@200", "onnx", "small", "r1"))


class DatabaseStoreTest(DatabaseTest):
    def test_a_reading_is_kept_in_the_database_and_replaced_when_read_again(self):
        kept = DatabaseStore()
        got = Reading("WORDS", (Line("WORDS", (0.1, 0.1, 0.2, 0.05), 0.9),), "onnx", "small", 0.5, True, ("a table",))
        kept.put("abc:p1@200", got, "r1")
        self.assertEqual(kept.get("abc:p1@200", "onnx", "small", "r1"), got)
        kept.put("abc:p1@200", Reading("OTHER", (), "onnx", "small", 0.2), "r1")
        self.assertEqual(kept.get("abc:p1@200", "onnx", "small", "r1").text, "OTHER")
        self.assertEqual(self.query("SELECT count(*) FROM media_image.readings WHERE page = 'abc:p1@200'")[0][0], 1)
        self.assertIsNone(kept.get("abc:p1@200", "http", "small", "r1"))


if __name__ == "__main__":
    unittest.main()
