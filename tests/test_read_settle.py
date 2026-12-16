"""Settling what readers disagree on, and checking a reader against pages whose words are known.

No model runs here. Readers are stand-ins; the settling page is served on this machine on a free port and asked
as its own page asks.
"""

import contextlib
import importlib.util
import io
import json
import shutil
import tempfile
import unittest
import urllib.error
import urllib.request
from unittest import mock
from pathlib import Path

from constructive_media import evals
from constructive_media.reading import Line, Reading, check, document, settle
from constructive_media.reading.store import DatabaseStore, FileStore
from tests.support import DatabaseTest, settings_in

HAVE_PIL = importlib.util.find_spec("PIL") is not None
MAIN = "SECTION 2\nReturn the from within ten days, before the meeting."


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
        main = Reading("**Section 2** Return the from within ten days, before the meeting.")
        (difference,) = check.compare(main, Reading("**Section 2** Return the form within ten days, before the meeting."), {})
        self.assertEqual(check.settle(main.text, difference, "form,"),
                         "**Section 2** Return the form, within ten days, before the meeting.")

    def test_a_word_one_reader_left_out_is_put_back_where_it_was(self):
        main = Reading("one two four five six")
        (difference,) = check.compare(main, Reading("one two three four five six"), {})
        self.assertEqual(check.settle(main.text, difference, "three"), "one two three four five six")

    def test_words_settled_as_nothing_are_taken_out_with_the_space_beside_them(self):
        difference = check.Difference("two", "", "one", "three four")
        self.assertEqual(check.settle("one two three four", difference, ""), "one three four")
        self.assertEqual(check.settle("one two\nthree four", difference, ""), "one\nthree four")
        self.assertEqual(check.settle("one\ntwo three four", difference, ""), "one\nthree four")

    def test_a_place_that_is_found_twice_or_not_at_all_is_left_alone(self):
        twice = "the from within ten days. the from within ten days."
        difference = check.Difference("from", "form", "the", "within ten")
        self.assertIsNone(check.settle(twice, difference, "form"))
        self.assertIsNone(check.settle("nothing like it", difference, "form"))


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
                Stand("http", "second", MAIN.replace("from", "form")),
                Stand("onnx", "small", "SECTION 2\nReturn the from within", boxes=True)]
        return document.read(self.page, self.folder / "doc.md", readers=["a", "b", "c"], settings=self.settings,
                             built=made, kept=self.kept)

    def test_a_choice_kept_is_put_into_the_text_each_time_and_said_with_who(self):
        told = self.read()
        self.assertEqual(told["to_look_at"], 1)
        (difference,) = told["done"][0].checked.differences
        self.kept.choose(told["done"][0].page.key, difference.told, "form", "a reviewer")
        told = self.read()
        self.assertEqual((told["to_look_at"], told["chosen"]), (0, 1))
        self.assertIn("Return the form within", (self.folder / "doc.md").read_text())
        self.assertIn("Settled by people: `form` where the main read `from` and the second `form` (a reviewer)",
                      (self.folder / "doc.checks" / "report.md").read_text())

    def serve(self, **how):
        server = settle.Settler(self.folder / "doc.md", self.kept, 0, **how).start()
        self.addCleanup(server.stop)
        return server

    def ask(self, server, path, body=None, *, token=True, host=None):
        sent = {}
        if host:
            sent["Host"] = host
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            sent["Content-Type"] = "application/json"
            if token:
                sent["X-Token"] = server.token
        try:
            with urllib.request.urlopen(urllib.request.Request(server.address + path, data=data, headers=sent)) as got:
                return got.status, got.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def listed(self, server):
        status, answer = self.ask(server, "/api/items")
        self.assertEqual(status, 200, answer)
        return json.loads(answer)

    def said(self, server, path, body):
        status, answer = self.ask(server, path, {"made": self.listed(server)["made"], **body})
        self.assertEqual(status, 200, answer)
        return json.loads(answer)

    def test_the_page_is_served_with_its_token_to_this_machine_only(self):
        self.read()
        server = self.serve()
        status, page = self.ask(server, "/")
        self.assertEqual(status, 200)
        self.assertIn(server.token.encode(), page)
        self.assertNotIn(b"{{token}}", page)
        self.assertIn(b'<div id="root">', page)
        self.assertTrue(server.address.startswith("http://127.0.0.1:"))
        self.assertEqual(self.ask(server, "/", host="elsewhere.example:8792")[0], 403)
        self.assertEqual(self.ask(server, "/api/items", host="elsewhere.example")[0], 403)
        names = [file.name for file in (settle.PAGE / "assets").iterdir()]
        self.assertTrue(any(name.endswith(".js") for name in names))
        for name in names:
            self.assertEqual(self.ask(server, f"/assets/{name}")[0], 200)
            self.assertIn(f"assets/{name}".encode(), page)
        for path in ("/assets/../index.html", "/assets/", "/assets/nothing.js", "/doc.md", "/../doc.md",
                     "/crops/p001-01.png", "/api/crop?n=0&v=guessed", "/report.json"):
            self.assertEqual(self.ask(server, path)[0], 404, path)

    def test_nothing_changes_without_the_token(self):
        self.read()
        server = self.serve()
        before = (self.folder / "doc.md").read_text()
        body = {"made": self.listed(server)["made"], "n": 0, "chosen": "form", "by": "a reviewer"}
        self.assertEqual(self.ask(server, "/api/choose", body, token=False)[0], 403)
        self.assertEqual(self.ask(server, "/api/choose", body, host="elsewhere.example")[0], 403)
        self.assertEqual(self.ask(server, "/api/take-back", body, token=False)[0], 403)
        self.assertEqual(self.ask(server, "/api/nothing", body)[0], 404)
        self.assertEqual((self.folder / "doc.md").read_text(), before)
        self.assertEqual(self.kept.choices(self.read()["done"][0].page.key), [])

    def test_the_page_lists_what_to_settle_and_keeps_and_places_a_choice(self):
        self.read()
        server = self.serve(by="a reviewer")
        told = self.listed(server)
        self.assertEqual((told["name"], told["source"], told["by"], told["label"]), ("doc.md", "page.png", "a reviewer", 30))
        self.assertEqual(told["readers"], ["http:main", "http:second", "onnx:small"])
        (item,) = told["items"]
        self.assertEqual((item["n"], item["page"], item["main"], item["second"]), (0, 1, "from", "form"))
        self.assertEqual((item["before"], item["after"]), ("SECTION 2 Return the", "within ten days, before the meeting."))
        self.assertEqual((item["chosen"], item["placed"], item["earlier"], item["crop"]), (None, None, False, HAVE_PIL))
        self.assertNotIn("key", item)

        made = told["made"]
        status, answer = self.ask(server, "/api/choose", {"made": made, "n": 0, "chosen": "form", "by": " "})
        self.assertEqual(status, 400)
        self.assertIn("who you are", json.loads(answer)["error"])
        for wrong in ({"n": 5}, {"n": -1}, {"n": "x"}, {}, {"n": 0, "chosen": 3}, {"n": 0, "made": "another"}):
            body = {"made": made, "chosen": "form", "by": "a reviewer", **wrong}
            self.assertEqual(self.ask(server, "/api/choose", body)[0], 400, wrong)
        self.assertNotIn("form within", (self.folder / "doc.md").read_text())

        told = self.said(server, "/api/choose", {"n": 0, "chosen": "form", "by": "a reviewer"})
        self.assertEqual((told["ok"], told["placed"]), (True, True))
        self.assertEqual((told["item"]["chosen"], told["item"]["by"], told["item"]["placed"]), ("form", "a reviewer", True))
        self.assertIn("Return the form within", (self.folder / "doc.md").read_text())
        (item,) = self.listed(server)["items"]
        self.assertEqual((item["chosen"], item["by"], item["placed"]), ("form", "a reviewer", True))
        (kept,) = self.kept.choices(self.read()["done"][0].page.key)
        self.assertEqual((kept["chosen"], kept["by"]), ("form", "a reviewer"))

    def test_a_choice_is_changed_where_the_first_was_put_and_taken_back(self):
        self.read()
        server = self.serve()
        document = self.folder / "doc.md"
        first = document.read_text()
        self.said(server, "/api/choose", {"n": 0, "chosen": "form", "by": "a reviewer"})
        told = self.said(server, "/api/choose", {"n": 0, "chosen": "  the  forms ", "by": "another"})
        self.assertEqual((told["placed"], told["item"]["chosen"], told["item"]["by"]), (True, "the forms", "another"))
        self.assertIn("Return the the forms within", document.read_text())
        told = self.said(server, "/api/choose", {"n": 0, "chosen": "", "by": "another"})
        self.assertEqual((told["placed"], told["item"]["chosen"]), (True, ""))
        self.assertIn("Return the within", document.read_text())
        told = self.said(server, "/api/choose", {"n": 0, "chosen": "form", "by": "another"})
        self.assertTrue(told["placed"])
        self.assertIn("Return the form within", document.read_text())

        told = self.said(server, "/api/take-back", {"n": 0})
        self.assertEqual((told["placed"], told["item"]["chosen"], told["item"]["by"], told["item"]["placed"]),
                         (True, None, "", None))
        self.assertEqual(document.read_text(), first)
        key = self.read()["done"][0].page.key
        self.assertEqual(self.kept.choices(key), [])
        status, answer = self.ask(server, "/api/take-back", {"made": self.listed(server)["made"], "n": 0})
        self.assertEqual(status, 400)
        self.assertIn("nothing was settled", json.loads(answer)["error"])

    def test_a_choice_that_cannot_be_placed_is_kept_and_said(self):
        self.read()
        document = self.folder / "doc.md"
        document.write_text(document.read_text().replace("Return the from within", "Send it back in"))
        server = self.serve()
        told = self.said(server, "/api/choose", {"n": 0, "chosen": "form", "by": "a reviewer"})
        self.assertEqual((told["ok"], told["placed"], told["item"]["placed"]), (True, False, False))
        self.assertIn("Send it back in", document.read_text())
        (kept,) = self.kept.choices(self.read()["done"][0].page.key)
        self.assertEqual(kept["chosen"], "form")

    def test_the_main_readers_words_stand_where_a_place_is_found_twice_and_others_cannot_be_put(self):
        self.read()
        document = self.folder / "doc.md"
        document.write_text(document.read_text() + "PART 2\nReturn the from within ten days, again.\n")
        twice = document.read_text()
        server = self.serve()
        told = self.said(server, "/api/choose", {"n": 0, "chosen": "from", "by": "a reviewer"})
        self.assertEqual((told["placed"], told["item"]["placed"]), (True, True))
        told = self.said(server, "/api/choose", {"n": 0, "chosen": "form", "by": "a reviewer"})
        self.assertEqual((told["placed"], told["item"]["placed"]), (False, False))
        told = self.said(server, "/api/take-back", {"n": 0})
        self.assertTrue(told["placed"])
        self.assertEqual(document.read_text(), twice)

    def test_what_was_settled_before_the_last_reading_is_listed_and_can_be_taken_back(self):
        told = self.read()
        (difference,) = told["done"][0].checked.differences
        self.kept.choose(told["done"][0].page.key, difference.told, "form", "a reviewer")
        self.read()
        server = self.serve()
        (item,) = self.listed(server)["items"]
        self.assertEqual((item["chosen"], item["by"], item["earlier"], item["crop"], item["placed"]),
                         ("form", "a reviewer", True, False, True))
        self.said(server, "/api/take-back", {"n": 0})
        self.assertIn("Return the from within", (self.folder / "doc.md").read_text())
        self.assertEqual(self.read()["to_look_at"], 1)

    def test_a_document_read_again_is_listed_afresh_and_an_old_page_is_refused(self):
        self.read()
        server = self.serve()
        made = self.listed(server)["made"]
        report = self.folder / "doc.checks" / "report.json"
        told = json.loads(report.read_text())
        told["pages_done"][0]["checks"]["differences"][0]["second"] = "forum"
        report.write_text(json.dumps(told))
        fresh = self.listed(server)
        self.assertNotEqual(fresh["made"], made)
        self.assertEqual(fresh["items"][0]["second"], "forum")
        status, answer = self.ask(server, "/api/choose", {"made": made, "n": 0, "chosen": "form", "by": "a reviewer"})
        self.assertEqual(status, 400)
        self.assertIn("read again", json.loads(answer)["error"])

    @unittest.skipUnless(HAVE_PIL, "needs pillow")
    def test_only_a_crop_of_the_documents_own_report_is_sent_and_where_its_place_is(self):
        self.read()
        server = self.serve()
        told = self.listed(server)
        (item,) = told["items"]
        self.assertTrue(item["crop"])
        left, top, wide, tall = item["box"]
        self.assertEqual((left, wide), (0.05, 0.9))
        self.assertTrue(0 < top < top + tall < 1)
        status, picture = self.ask(server, f"/api/crop?n=0&v={told['made']}")
        self.assertEqual((status, picture[:4]), (200, b"\x89PNG"))
        for path in ("/api/crop?n=1&v=" + told["made"], "/api/crop?n=x&v=" + told["made"], "/api/crop?v=" + told["made"]):
            self.assertEqual(self.ask(server, path)[0], 404, path)
        # A report that names a file outside its crops is not believed.
        (self.folder / "secret.png").write_bytes(b"not a crop")
        report = self.folder / "doc.checks" / "report.json"
        changed = json.loads(report.read_text())
        changed["pages_done"][0]["crops"] = ["../secret.png"]
        report.write_text(json.dumps(changed))
        told = self.listed(server)
        self.assertFalse(told["items"][0]["crop"])
        self.assertEqual(self.ask(server, f"/api/crop?n=0&v={told['made']}")[0], 404)

    def test_a_document_with_no_report_and_a_port_in_use_are_said(self):
        with self.assertRaisesRegex(settle.SettleError, "no report to settle"):
            settle.Settler(self.folder / "unread.md", self.kept, 0)
        self.read()
        server = self.serve()
        with self.assertRaisesRegex(settle.SettleError, "cannot be listened on"):
            settle.Settler(self.folder / "doc.md", self.kept, int(server.address.rsplit(":", 1)[1]))

    def test_a_choice_taken_back_is_forgotten_and_the_others_are_kept(self):
        one = {"main": "a", "second": "b", "before": "x", "after": "y"}
        other = {**one, "after": "z"}
        self.kept.forget("p", one)
        self.kept.choose("p", one, "a", "one reviewer")
        self.kept.choose("p", other, "b", "another")
        self.kept.forget("p", one)
        (kept,) = self.kept.choices("p")
        self.assertEqual((kept["after"], kept["chosen"]), ("z", "b"))

    def test_media_read_settle_serves_the_page_and_says_where_and_how_many(self):
        from constructive_media.cli import main
        from constructive_media.reading import store
        from constructive_media.settings import Settings

        made = [Stand("http", "main", MAIN), Stand("http", "second", MAIN.replace("from", "form"))]
        real = document.read
        served = []

        def read(*args, **kwargs):
            return real(*args, **{**kwargs, "settings": self.settings, "built": made, "kept": self.kept})

        def forever(server):
            served.append((server.by, server.out.name, len(server.items)))
            raise KeyboardInterrupt

        printed = io.StringIO()
        person = settings_in(self.folder, person="person:a reviewer")
        with mock.patch.object(document, "read", side_effect=read), \
                mock.patch.object(store, "store", return_value=self.kept), \
                mock.patch.object(Settings, "from_env", return_value=person), \
                mock.patch.object(settle.Settler, "serve_forever", forever), \
                contextlib.redirect_stdout(printed), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(main(["read", str(self.page), str(self.folder / "doc.md"), "--reader", "a", "--reader",
                                   "b", "--settle", "--port", "0"]), 0)
            self.assertNotEqual(main(["read", str(self.page), "--settle"]), 0)
        self.assertEqual(served, [("a reviewer", "doc.md", 1)])
        self.assertRegex(printed.getvalue(), r"1 to settle at http://127\.0\.0\.1:\d+/ \(Ctrl-C to stop\)")

    def test_a_choice_made_again_replaces_the_first(self):
        told = {"main": "a", "second": "b", "before": "x", "after": "y"}
        self.kept.choose("p", told, "a", "one reviewer")
        self.kept.choose("p", told, "b", "another")
        (kept,) = self.kept.choices("p")
        self.assertEqual((kept["chosen"], kept["by"]), ("b", "another"))


class DatabaseChoicesTest(DatabaseTest):
    def test_a_choice_is_kept_in_the_database_with_who_made_it(self):
        kept = DatabaseStore()
        told = {"main": "from", "second": "form", "before": "the", "after": "within"}
        kept.choose("p:1", told, "form", "a reviewer")
        kept.choose("p:1", told, "from", "another reviewer")
        (found,) = kept.choices("p:1")
        self.assertEqual((found["chosen"], found["by"]), ("from", "another reviewer"))
        kept.forget("p:1", {**told, "after": "another place"})
        self.assertEqual(len(kept.choices("p:1")), 1)
        kept.forget("p:1", told)
        self.assertEqual(kept.choices("p:1"), [])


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
