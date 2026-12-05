"""Settling what readers disagree on, and checking a reader against pages whose words are known.

No model runs here. Readers are stand-ins; the settling page is served on this machine on a free port and asked
as its own page asks.
"""

import importlib.util
import json
import shutil
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from constructive_media import evals
from constructive_media.reading import Line, Reading, check, document, settle
from constructive_media.reading.store import DatabaseStore, FileStore
from tests.support import DatabaseTest, settings_in

HAVE_PIL = importlib.util.find_spec("PIL") is not None
MAIN = "SECTION 2\nNotice at lease thirty (30) days, before the meeting."


class Stand:
    def __init__(self, name, model, text, boxes=False):
        self.name, self.model, self.recipe, self.text, self.boxes = name, model, "", text, boxes

    def read(self, picture):
        rows = self.text.splitlines()
        return Reading(self.text, tuple(Line(row, (0.05, 0.1 + 0.2 * k, 0.9, 0.1) if self.boxes else None,
                                             0.95 if self.boxes else None) for k, row in enumerate(rows)),
                       self.name, self.model)


class SettleTextTest(unittest.TestCase):
    def test_a_word_is_put_as_settled_in_the_text_as_it_was_written(self):
        main = Reading("**Section 2** Notice at lease thirty (30) days, before the meeting.")
        (difference,) = check.compare(main, Reading("**Section 2** Notice at least thirty (30) days, before the meeting."), {})
        self.assertEqual(check.settle(main.text, difference, "lease,"),
                         "**Section 2** Notice at lease, thirty (30) days, before the meeting.")

    def test_a_word_one_reader_left_out_is_put_back_where_it_was(self):
        main = Reading("one two four five six")
        (difference,) = check.compare(main, Reading("one two three four five six"), {})
        self.assertEqual(check.settle(main.text, difference, "three"), "one two three four five six")

    def test_a_place_that_is_found_twice_or_not_at_all_is_left_alone(self):
        twice = "at lease thirty days. at lease thirty days."
        difference = check.Difference("lease", "least", "at", "thirty days.")
        self.assertIsNone(check.settle(twice, difference, "least"))
        self.assertIsNone(check.settle("nothing like it", difference, "least"))


class Settled(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.settings = settings_in(self.folder)
        self.kept = FileStore(self.folder / "readings")
        self.page = self.folder / "page.png"
        if HAVE_PIL:
            from PIL import Image

            Image.new("RGB", (300, 200), "white").save(self.page)
        else:
            self.page.write_bytes(b"made up")

    def read(self):
        made = [Stand("http", "main", MAIN),
                Stand("http", "second", MAIN.replace("lease", "least")),
                Stand("onnx", "small", "SECTION 2\nNotice at lease thirty", boxes=True)]
        return document.read(self.page, self.folder / "doc.md", readers=["a", "b", "c"], settings=self.settings,
                             built=made, kept=self.kept)

    def test_a_choice_kept_is_put_into_the_text_each_time_and_said_with_who(self):
        told = self.read()
        self.assertEqual(told["to_look_at"], 1)
        (difference,) = told["done"][0].checked.differences
        self.kept.choose(told["done"][0].page.key, difference.told, "least", "a reviewer")
        told = self.read()
        self.assertEqual((told["to_look_at"], told["chosen"]), (0, 1))
        self.assertIn("Notice at least thirty", (self.folder / "doc.md").read_text())
        self.assertIn("Settled by people: `least` where the main read `lease` and the second `least` (a reviewer)",
                      (self.folder / "doc.checks" / "report.md").read_text())

    def test_the_page_lists_what_to_settle_and_keeps_and_places_a_choice(self):
        self.read()
        servers = []
        thread = threading.Thread(target=settle.serve, args=(self.folder / "doc.md", self.kept),
                                  kwargs={"port": 0, "ready": servers.append}, daemon=True)
        thread.start()
        for _ in range(200):
            if servers:
                break
            threading.Event().wait(0.01)
        server = servers[0]
        self.addCleanup(thread.join)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_address[1]}"
        page = urllib.request.urlopen(url + "/").read().decode()
        self.assertIn("1 disagreements to settle", page)
        self.assertIn("Second: least", page)

        def ask(body):
            request = urllib.request.Request(url + "/choose", data=json.dumps(body).encode(),
                                             headers={"Content-Type": "application/json"})
            return json.loads(urllib.request.urlopen(request).read())

        self.assertIn("error", ask({"n": 0, "chosen": "least", "by": " "}))
        self.assertEqual(ask({"n": 0, "chosen": "least", "by": "a reviewer"}), {"ok": True, "placed": True})
        self.assertIn("Notice at least thirty", (self.folder / "doc.md").read_text())
        (kept,) = self.kept.choices(self.read()["done"][0].page.key)
        self.assertEqual((kept["chosen"], kept["by"]), ("least", "a reviewer"))
        with self.assertRaises(urllib.error.HTTPError):
            urllib.request.urlopen(url + "/../doc.md")

    def test_a_choice_made_again_replaces_the_first(self):
        told = {"main": "a", "second": "b", "before": "x", "after": "y"}
        self.kept.choose("p", told, "a", "one reviewer")
        self.kept.choose("p", told, "b", "another")
        (kept,) = self.kept.choices("p")
        self.assertEqual((kept["chosen"], kept["by"]), ("b", "another"))


class DatabaseChoicesTest(DatabaseTest):
    def test_a_choice_is_kept_in_the_database_with_who_made_it(self):
        kept = DatabaseStore()
        told = {"main": "lease", "second": "least", "before": "at", "after": "thirty"}
        kept.choose("p:1", told, "least", "a reviewer")
        kept.choose("p:1", told, "lease", "another reviewer")
        (found,) = kept.choices("p:1")
        self.assertEqual((found["chosen"], found["by"]), ("lease", "another reviewer"))


class ReadingEvalTest(unittest.TestCase):
    def test_a_page_read_wrong_counts_each_word_once_and_keeps_money_marks(self):
        self.assertEqual(check.misread("Pay $412.50 now", "Pay $412.50 now"), 0.0)
        self.assertAlmostEqual(check.misread("Pay $412.50 now", "Pay S412.50 now"), 1 / 3)
        self.assertEqual(check.misread("The Owner", "the owner"), 0.0)
        self.assertEqual(check.misread("a b", "a b " + "loop " * 10), 1.0)

    @unittest.skipUnless(HAVE_PIL, "needs pillow")
    def test_a_reader_is_scored_on_made_up_pages_and_the_run_written_down(self):
        class Copier:
            name, model, recipe = "stand-in", "perfect", ""

            def __init__(self):
                self.pages = list(evals.PAGES)

            def read(self, picture):
                return Reading(self.pages.pop(0))

        with tempfile.TemporaryDirectory() as folder:
            told = evals.run_pages("reading", folder=folder, reader=Copier(), record=Path(folder) / "evals.jsonl")
            self.assertTrue(told["passed"])
            self.assertEqual((told["good"], told["of"], told["word_error"]), (3, 3, 0.0))
            self.assertTrue((Path(folder) / "page_01.png").is_file())
            self.assertEqual(json.loads((Path(folder) / "evals.jsonl").read_text())["adapter"], "stand-in")

    def test_a_folder_of_pages_with_their_words_beside_them_is_read_instead(self):
        class Misreader:
            name, model, recipe = "stand-in", "poor", ""

            def read(self, picture):
                return Reading("nothing like what is there")

        with tempfile.TemporaryDirectory() as folder:
            pages = Path(folder) / "pages"
            pages.mkdir()
            (pages / "one.png").write_bytes(b"made up")
            (pages / "one.txt").write_text("The dues are paid monthly.")
            (pages / "two.png").write_bytes(b"no words beside it, so left out")
            told = evals.run_pages("reading", folder=folder, pages=pages, reader=Misreader(),
                                   record=Path(folder) / "evals.jsonl")
            self.assertEqual((told["good"], told["of"], told["passed"]), (0, 1, False))
            self.assertIn("of the words read wrong", told["lines"][0]["reason"])


if __name__ == "__main__":
    unittest.main()
