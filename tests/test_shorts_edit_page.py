"""`media shorts edit SHORT.conv`: a short's script on a page, its pieces changed there, and what is said of one.

The page's server is asked as the page asks it. The recordings are a few made-up bytes: the server sends them and
their notes are kept by their content, nothing plays them. Only the small copy made for real needs ffmpeg, and
makes its own recording.
"""

import contextlib
import importlib.util
import io
import json
import shutil
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock
from urllib import request
from urllib.error import HTTPError

from constructive_media import cli, conv
from constructive_media.notes import paths, store
from constructive_media.settings import Settings
from constructive_media.shorts import cutpage, edit

from .support import HAVE_FFMPEG

HAVE_PIL = importlib.util.find_spec("PIL") is not None
HAVE_NUMPY = importlib.util.find_spec("numpy") is not None

SCRIPT = """# a short about column names
@characters
ADA: { persona: ada }
GRACE: { persona: grace }
---
[source talk.mp4]
[output 9:16 size:1080x1920 loud:-14]
[captions pop]
[frame follow:faces]
# the hook
ADA[start:0:01.0, end:0:04.0, follow:centre, zoom:1.2]: Where does the time go?
[cut]
GRACE[start:0:10.0, end:0:12.5]: Into the column names, mostly.   # keep this one
[join dissolve for:0.4]
ADA[start:1:20, end:1:26.5, in:1:21]: And then <key zoom:1.3> into the tests.
"""

SEVERAL = """[source intro.mp4]
[output 9:16]
HOST[start:1, end:3]: Tonight, one question.
[cut]
[source talk.mp4]
ADA[start:10, end:14]: One agent can send thousands of requests.
"""


def write_bytes(path, size, seed=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((seed * (size // len(seed) + 1))[:size])
    return path


class Reading(unittest.TestCase):
    def test_the_pieces_in_order_with_what_is_in_force_at_each(self):
        told = cutpage.read(SCRIPT)
        self.assertEqual(told["problems"], [])
        self.assertEqual([(p["line"], p["who"], p["a"], p["b"], p["source"]) for p in told["pieces"]],
                         [(11, "ADA", 1.0, 4.0, "talk.mp4"), (13, "GRACE", 10.0, 12.5, "talk.mp4"),
                          (15, "ADA", 81.0, 86.5, "talk.mp4")])
        self.assertEqual(told["pieces"][0]["words"], "Where does the time go?")
        self.assertIsNone(told["pieces"][0]["join"])
        self.assertEqual(told["pieces"][1]["join"], {"kind": "cut", "line": 12})
        self.assertEqual(told["pieces"][2]["join"], {"kind": "dissolve", "line": 14, "for": 0.4})
        self.assertEqual(told["pieces"][0]["framing"], {"follow": "centre", "zoom": 1.2, "x": 0.0, "y": 0.0})
        self.assertEqual([p["at"] for p in told["pieces"]], [0.0, 3.0, 5.5])
        self.assertEqual((told["seconds"], told["aspect"], told["window"]), (11.0, "9:16", [1080, 1920]))

    def test_a_pause_between_lines_that_follow_each_other_is_played_as_the_render_plays_it(self):
        told = cutpage.read("[source talk.mp4]\nA[start:1, end:2]: one\nB[start:3, end:4]: two\n[cut]\nA[start:5, end:6]: x\n")
        self.assertEqual([(p["plays_to"], p["at"]) for p in told["pieces"]], [(3.0, 0.0), (4.0, 2.0), (6.0, 3.0)])
        self.assertEqual(told["seconds"], 4.0)
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "short.conv"
            script.write_text("[source talk.mp4]\nA[start:1, end:2]: one\nB[start:3, end:4]: two\n[cut]\nA[start:5, end:6]: x\n")
            self.assertEqual(edit.plan(script, words=False)["seconds"], told["seconds"])

    def test_a_dropped_line_is_a_piece_that_plays_no_part(self):
        told = cutpage.read("[source talk.mp4]\nA[start:1, end:2]: one\n# dropped: B[start:3, end:4]: two\n"
                            "# dropped: only a comment\nA[start:5, end:6]: x\n")
        self.assertEqual([(p["line"], p["dropped"], p["at"]) for p in told["pieces"]],
                         [(2, False, 0.0), (3, True, None), (5, False, 4.0)])     # the pause is played
        self.assertEqual(told["pieces"][1]["source"], "talk.mp4")

    def test_a_script_the_reader_refuses_has_no_pieces_and_says_why(self):
        told = cutpage.read("[source talk.mp4]\nA[start:1, end:2, zoom:99]: one\n")
        self.assertEqual(told["pieces"], [])
        self.assertIn("line 2", told["problems"][0])

    def test_times_are_written_as_a_script_writes_them(self):
        self.assertEqual([cutpage.clock(t) for t in (5, 0.5, 86.81, 65, 60.004, 3725.125)],
                         ["5", "0.5", "1:26.81", "1:05", "1:00.004", "62:05.125"])
        for said in ("5", "0.5", "1:26.81", "62:05.125"):
            line = conv.parse(f"[source a.mp4]\nA[start:{said}, end:99:00]: x\n")["items"][-1]
            self.assertEqual(cutpage.clock(line["overrides"]["start"]), said)

    def test_a_key_is_set_and_the_rest_of_the_line_is_as_it_was(self):
        line = "  ADA[start:1:26.81,  end:1:34.21, follow:centre]: So I, said [x]   # kept"
        self.assertEqual(cutpage.set_keys(line, {"in": "1:27", "end": "1:35"}),
                         "  ADA[start:1:26.81,  end:1:35, in:1:27, follow:centre]: So I, said [x]   # kept")
        self.assertEqual(cutpage.set_keys("A[in:3,start:1,end:9]: x", {"in": None, "out": "8"}), "A[start:1,end:9, out:8]: x")
        with self.assertRaises(cutpage.CutError):
            cutpage.set_keys("[cut]", {"in": "1"})


class Served(unittest.TestCase):
    """The server, with a script and the recordings it names in a folder of their own."""

    script_text = SCRIPT

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.settings = Settings.from_env({"CONSTRUCTIVE_MEDIA_HOME": str(self.folder / "home"),
                                           "CONSTRUCTIVE_MEDIA_PERSON": "ada"})
        patcher = mock.patch.object(Settings, "from_env", return_value=self.settings)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cut = self.folder / "cut"
        self.talk = write_bytes(self.cut / "talk.mp4", 5000)
        self.intro = write_bytes(self.cut / "intro.mp4", 4000, seed=b"y")
        self.outside = write_bytes(self.folder / "outside.mp4", 100, seed=b"z")
        self.script = self.cut / "short.conv"
        self.script.write_text(self.script_text, encoding="utf-8")
        self.server = self.serve()

    def serve(self, **how):
        server = cutpage.Editor(self.script, 0, settings=self.settings, **how).start()
        self.addCleanup(server.stop)
        return server

    def ask(self, path, body=None, *, token=True, host=None, headers=None, server=None):
        server = server or self.server
        sent = dict(headers or {})
        if host:
            sent["Host"] = host
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            sent["Content-Type"] = "application/json"
            if token:
                sent["X-Token"] = server.token
        try:
            with request.urlopen(request.Request(server.address + path, data=data, headers=sent)) as got:
                return got.status, got.read(), dict(got.headers)
        except HTTPError as error:
            return error.code, error.read(), dict(error.headers)

    def state(self, server=None):
        status, answer, _ = self.ask("/api/cut", server=server)
        self.assertEqual(status, 200, answer)
        return json.loads(answer)

    def said(self, path, body=None):
        """A change asked for as the page asks: with the script it is looking at."""
        status, answer, _ = self.ask(path, {"rev": self.state()["rev"], **(body or {})})
        self.assertEqual(status, 200, answer)
        return json.loads(answer)

    def refused(self, path, body=None):
        before = self.script.read_text(encoding="utf-8")
        status, answer, _ = self.ask(path, {"rev": self.state()["rev"], **(body or {})})
        self.assertEqual(status, 400, answer)
        self.assertEqual(self.script.read_text(encoding="utf-8"), before)
        return json.loads(answer)["error"]

    def planned(self):
        """The script as the render reads it: what a change leaves must still be a short."""
        return edit.plan(self.script, words=False)

    def lines(self):
        return self.script.read_text(encoding="utf-8").split("\n")


class ThePage(Served):
    def test_the_page_is_served_with_its_token_to_this_machine_only(self):
        status, page, _ = self.ask("/")
        self.assertEqual(status, 200)
        self.assertIn(self.server.token.encode(), page)
        self.assertNotIn(b"{{token}}", page)
        self.assertEqual(self.ask("/", host="elsewhere.example:8794")[0], 403)
        self.assertEqual(self.ask("/api/cut", host="elsewhere.example")[0], 403)
        self.assertTrue(self.server.address.startswith("http://127.0.0.1:"))

    def test_nothing_changes_without_the_token(self):
        before = self.script.read_text()
        body = {"rev": self.state()["rev"], "line": 11}
        self.assertEqual(self.ask("/api/drop", body, token=False)[0], 403)
        self.assertEqual(self.ask("/api/drop", body, headers={"X-Token": "guessed"}, token=False)[0], 403)
        self.assertEqual(self.ask("/api/drop", body, host="elsewhere.example")[0], 403)
        self.assertEqual(self.script.read_text(), before)
        self.assertEqual(self.ask("/api/nothing", body)[0], 404)

    def test_the_pieces_are_listed_with_where_each_is_from(self):
        told = self.state()
        self.assertEqual((told["script"], told["aspect"], told["seconds"], told["by"]),
                         ("short.conv", "9:16", 11.0, "person:ada"))
        self.assertEqual([(p["line"], p["who"], p["a"], p["b"], p["file"], p["shown"], p["why_not"])
                          for p in told["pieces"]],
                         [(11, "ADA", 1.0, 4.0, 0, "talk.mp4", None), (13, "GRACE", 10.0, 12.5, 0, "talk.mp4", None),
                          (15, "ADA", 81.0, 86.5, 0, "talk.mp4", None)])
        self.assertEqual(told["pieces"][2]["join"]["kind"], "dissolve")
        self.assertEqual(told["pieces"][1]["words"], "Into the column names, mostly. # keep this one")
        self.assertEqual(told["notes_file"], "short.conv.media-notes.json")
        self.assertIn("media shorts render", told["command"])
        self.assertIsNone(told["undo"])

    def test_only_the_recordings_the_script_names_are_sent_each_by_its_number(self):
        self.state()
        status, body, headers = self.ask("/media?i=0")
        self.assertEqual((status, body, headers["Content-Type"]), (200, self.talk.read_bytes(), "video/mp4"))
        status, body, headers = self.ask("/media?i=0", headers={"Range": "bytes=10-19"})
        self.assertEqual((status, body, headers["Content-Range"]), (206, self.talk.read_bytes()[10:20], "bytes 10-19/5000"))
        status, body, _ = self.ask("/media?i=0", headers={"Range": "bytes=-5"})
        self.assertEqual((status, body), (206, self.talk.read_bytes()[-5:]))
        self.assertEqual(self.ask("/media?i=0", headers={"Range": "bytes=9000-"})[0], 416)
        for asked in ("/media?i=1", "/media?i=-1", "/media?i=../outside.mp4", "/media", "/outside.mp4",
                      "/media?i=" + str(self.outside)):
            self.assertIn(self.ask(asked)[0], (400, 404), asked)
        self.assertEqual(self.ask("/rendered")[0], 404)

    def test_a_recording_that_is_not_there_is_said_and_its_piece_still_shown(self):
        self.talk.unlink()
        told = self.state()
        self.assertEqual([p["file"] for p in told["pieces"]], [None, None, None])
        self.assertIn("talk.mp4 is not here", told["pieces"][0]["why_not"])
        self.assertEqual(told["seconds"], 11.0)

    def test_a_script_changed_by_hand_is_seen(self):
        before = json.loads(self.ask("/api/rev")[1])["rev"]
        self.assertEqual(before, self.state()["rev"])
        self.script.write_text(SCRIPT.replace("end:0:04.0", "end:0:03.0"), encoding="utf-8")
        self.assertNotEqual(json.loads(self.ask("/api/rev")[1])["rev"], before)
        told = self.state()
        self.assertEqual((told["pieces"][0]["b"], told["seconds"]), (3.0, 10.0))

    def test_a_change_asked_of_a_script_that_has_changed_since_is_refused(self):
        stale = self.state()["rev"]
        self.script.write_text(SCRIPT.replace("mostly", "chiefly"), encoding="utf-8")
        status, answer, _ = self.ask("/api/drop", {"rev": stale, "line": 11})
        self.assertEqual(status, 400)
        self.assertIn("changed since", json.loads(answer)["error"])
        self.assertIn("chiefly", self.script.read_text())
        self.assertNotIn("dropped", self.script.read_text())

    def test_a_script_with_something_wrong_in_it_is_shown_and_not_changed(self):
        self.script.write_text(SCRIPT.replace("zoom:1.2", "zoom:99"), encoding="utf-8")
        told = self.state()
        self.assertEqual(told["pieces"], [])
        self.assertIn("line 11", told["problems"][0])
        self.assertIn("mend it in the file", self.refused("/api/drop", {"line": 11}))

    def test_a_reel_is_not_for_this_page(self):
        reel = self.cut / "night.reel"
        reel.write_text("[music song.mp3]\n")
        with self.assertRaisesRegex(cutpage.CutError, "short's script"):
            cutpage.Editor(reel, 0, settings=self.settings)
        with self.assertRaisesRegex(cutpage.CutError, "no such script"):
            cutpage.Editor(self.cut / "missing.conv", 0, settings=self.settings)


class Changing(Served):
    def unchanged_but(self, *numbers):
        """Every line of the script but these is as it was written."""
        was, now = SCRIPT.split("\n"), self.lines()
        self.assertEqual(len(was), len(now))
        self.assertEqual([k + 1 for k, (a, b) in enumerate(zip(was, now)) if a != b], sorted(numbers))

    def test_a_trim_inside_the_line_is_its_in_and_out_and_the_rest_of_the_file_is_kept(self):
        told = self.said("/api/trim", {"line": 11, "a": 1.5})
        self.assertEqual(self.lines()[10], "ADA[start:0:01.0, end:0:04.0, in:1.5, follow:centre, zoom:1.2]: Where does the time go?")
        self.unchanged_but(11)
        self.assertEqual((told["pieces"][0]["a"], told["pieces"][0]["b"], told["seconds"]), (1.5, 4.0, 10.5))
        self.assertEqual(told["undo"], "line 11 trimmed")
        told = self.said("/api/trim", {"line": 11, "b": 3.25})
        self.assertIn("in:1.5, out:3.25,", self.lines()[10])
        self.assertEqual([(c["a"], c["b"]) for c in self.planned()["clips"]], [(1.5, 3.25), (10.0, 12.5), (81.0, 86.5)])
        # back to where the line starts: the trim goes
        self.said("/api/trim", {"line": 11, "a": 1.0})
        self.assertEqual(self.lines()[10], "ADA[start:0:01.0, end:0:04.0, out:3.25, follow:centre, zoom:1.2]: Where does the time go?")

    def test_a_trim_past_where_the_line_was_said_moves_its_start_or_end(self):
        self.said("/api/trim", {"line": 15, "a": 79.5, "b": 88})
        self.assertEqual(self.lines()[14], "ADA[start:1:19.5, end:1:28]: And then <key zoom:1.3> into the tests.")
        self.unchanged_but(15)
        self.assertEqual([(c["start"], c["end"], c["a"], c["b"]) for c in self.planned()["clips"]][2], (79.5, 88.0, 79.5, 88.0))
        self.said("/api/trim", {"line": 13, "b": 12.0})
        self.assertEqual(self.lines()[12], "GRACE[start:0:10.0, end:0:12.5, out:12]: Into the column names, mostly.   # keep this one")

    def test_a_trim_that_leaves_no_time_or_no_script_is_refused_and_the_file_is_as_it_was(self):
        self.assertIn("plays for some time", self.refused("/api/trim", {"line": 11, "a": 4.0}))
        self.assertIn("plays for some time", self.refused("/api/trim", {"line": 11, "b": 0.5}))
        self.assertIn("starts at or after 0", self.refused("/api/trim", {"line": 11, "a": -1}))
        self.assertIn("in seconds", self.refused("/api/trim", {"line": 11, "a": "soon"}))
        self.assertIn("no piece at line 12", self.refused("/api/trim", {"line": 12, "a": 1}))
        # a key at a moment of the line that the trim would leave after its end: the reader says so
        self.script.write_text(SCRIPT.replace("zoom:1.2]", "zoom:1@0 1.3@2.5]"), encoding="utf-8")
        self.assertIn("cannot be made", self.refused("/api/trim", {"line": 11, "b": 2.0}))
        self.assertEqual(list(self.cut.glob(".*part*")), [])

    def test_a_piece_is_dropped_as_a_comment_and_brought_back(self):
        told = self.said("/api/drop", {"line": 13})
        self.assertEqual(self.lines()[12], "# dropped: GRACE[start:0:10.0, end:0:12.5]: Into the column names, mostly.   # keep this one")
        self.unchanged_but(13)
        self.assertEqual([(p["line"], p["dropped"]) for p in told["pieces"]], [(11, False), (13, True), (15, False)])
        self.assertEqual(told["seconds"], 8.5)
        self.assertEqual([c["line"] for c in self.planned()["clips"]], [11, 15])
        self.assertIn("no piece at line 13", self.refused("/api/drop", {"line": 13}))
        self.assertIn("not a dropped piece", self.refused("/api/restore", {"line": 11}))
        told = self.said("/api/restore", {"line": 13})
        self.assertEqual(self.script.read_text(), SCRIPT)
        self.assertEqual([p["dropped"] for p in told["pieces"]], [False, False, False])

    def test_the_last_piece_left_is_not_dropped(self):
        self.said("/api/drop", {"line": 11})
        self.said("/api/drop", {"line": 13})
        self.assertIn("nothing to cut", self.refused("/api/drop", {"line": 15}))

    def test_a_piece_moves_earlier_and_later_and_the_marks_stay_where_they_are(self):
        told = self.said("/api/move", {"line": 13, "by": -1})
        now = self.lines()
        self.assertEqual((now[10], now[12]), (SCRIPT.split("\n")[12], SCRIPT.split("\n")[10]))
        self.unchanged_but(11, 13)
        self.assertEqual([(p["who"], p["a"]) for p in told["pieces"]], [("GRACE", 10.0), ("ADA", 1.0), ("ADA", 81.0)])
        self.assertEqual([(c["who"], c["a"], c["join"]["kind"]) for c in self.planned()["clips"]],
                         [("GRACE", 10.0, "cut"), ("ADA", 1.0, "cut"), ("ADA", 81.0, "dissolve")])
        self.said("/api/move", {"line": 11, "by": 1})
        self.assertEqual(self.script.read_text(), SCRIPT)
        self.assertIn("first piece already", self.refused("/api/move", {"line": 11, "by": -1}))
        self.assertIn("last piece already", self.refused("/api/move", {"line": 15, "by": 1}))
        self.assertIn("earlier (-1) or later (1)", self.refused("/api/move", {"line": 13, "by": 3}))

    def test_a_piece_moves_over_a_dropped_one(self):
        self.said("/api/drop", {"line": 13})
        told = self.said("/api/move", {"line": 15, "by": -1})
        self.assertEqual([(p["line"], p["a"], p["dropped"]) for p in told["pieces"]],
                         [(11, 81.0, False), (13, 10.0, True), (15, 1.0, False)])

    def test_moved_past_a_source_each_line_says_its_own_recording(self):
        self.script.write_text(SEVERAL, encoding="utf-8")
        before = [(c["who"], str(c["recording"]), c["a"], c["b"]) for c in self.planned()["clips"]]
        told = self.said("/api/move", {"line": 6, "by": -1})
        self.assertEqual(self.lines()[2], "ADA[start:10, end:14, source:talk.mp4]: One agent can send thousands of requests.")
        self.assertEqual(self.lines()[5], "HOST[start:1, end:3, source:intro.mp4]: Tonight, one question.")
        self.assertEqual([(c["who"], str(c["recording"]), c["a"], c["b"]) for c in self.planned()["clips"]], before[::-1])
        self.assertEqual([(p["who"], p["shown"]) for p in told["pieces"]], [("ADA", "talk.mp4"), ("HOST", "intro.mp4")])
        # and back: each already says its own, so nothing is written twice
        self.said("/api/move", {"line": 6, "by": -1})
        self.assertEqual(self.lines()[2].count("source:"), 1)
        self.assertEqual([(c["who"], str(c["recording"])) for c in self.planned()["clips"]], [b[:2] for b in before])

    def test_a_piece_is_not_moved_past_a_mark_that_would_change_how_it_is_made(self):
        self.script.write_text(SCRIPT.replace("[cut]\n", "[cut]\n[grade log]\n"), encoding="utf-8")
        self.assertIn("`[grade]` is written between them (line 13)", self.refused("/api/move", {"line": 14, "by": -1}))
        self.script.write_text(SEVERAL.replace("[source talk.mp4]", "[source a,b.mp4]"), encoding="utf-8")
        self.assertIn("cannot say its own recording", self.refused("/api/move", {"line": 6, "by": -1}))

    def test_the_last_changes_are_undone_while_the_file_is_as_the_page_left_it(self):
        self.said("/api/trim", {"line": 11, "a": 2})
        self.said("/api/drop", {"line": 13})
        told = self.said("/api/undo")
        self.assertEqual(told["undo"], "line 11 trimmed")
        self.assertNotIn("dropped", self.script.read_text())
        self.assertIn("in:2", self.script.read_text())
        self.script.write_text(self.script.read_text() + "# a note by hand\n", encoding="utf-8")
        self.assertIn("changed in the file", self.refused("/api/undo"))
        self.script.write_text(self.script.read_text().replace("# a note by hand\n", ""), encoding="utf-8")
        self.said("/api/undo")
        self.assertEqual(self.script.read_text(), SCRIPT)
        self.assertIn("nothing to undo", self.refused("/api/undo"))

    def test_line_ends_and_a_file_with_no_last_one_are_kept(self):
        self.script.write_bytes(b"[source talk.mp4]\r\nA[start:1, end:2]: one\r\n[cut]\r\nB[start:5, end:6]: two")
        self.said("/api/trim", {"line": 2, "b": 1.5})
        self.said("/api/move", {"line": 4, "by": -1})
        self.assertEqual(self.script.read_bytes(),
                         b"[source talk.mp4]\r\nB[start:5, end:6]: two\r\n[cut]\r\nA[start:1, end:2, out:1.5]: one")


    def test_a_script_reached_through_a_link_is_written_where_it_is(self):
        link = self.cut / "linked.conv"
        link.symlink_to(self.script)
        linked = cutpage.Editor(link, 0, settings=self.settings)
        self.addCleanup(linked._server.server_close)
        linked.trim({"rev": linked.state()["rev"], "line": 11, "a": 2})
        self.assertTrue(link.is_symlink())
        self.assertIn("in:2", self.script.read_text())


class SayingWhy(Served):
    def notes_of(self, file):
        return store.read(paths.beside(file)).notes

    def test_a_note_on_this_cut_only_is_kept_beside_the_script_and_never_reaches_the_footage(self):
        told = self.said("/api/note", {"line": 13, "scope": "cut", "thumb": -1, "text": "  she trails   off here ",
                                      "decision": "ending"})
        self.assertEqual(told["written"], ["short.conv.media-notes.json"])
        (note,) = self.notes_of(self.script)
        self.assertEqual((note.kind, note.sign, note.value, note.why, note.by),
                         ("moment", -1, {"label": "pick"}, "she trails off here", "person:ada"))
        self.assertEqual(note.context, {"conv": "short.conv", "line": 13, "decision": "ending", "source": "talk.mp4",
                                        "src": [10.0, 12.5]})
        self.assertEqual(note.when, (3.0, 5.5))            # where the piece is in the cut, as it is laid now
        self.assertFalse(paths.beside(self.talk).exists())
        self.assertEqual(list((self.folder / "home").rglob("*.media-notes.json")), [])
        self.assertEqual(store.load(paths.beside(self.script))["subject"]["name"], "short.conv")
        self.assertNotIn("hash", store.load(paths.beside(self.script))["subject"])
        shown = told["pieces"][1]["notes"]
        self.assertEqual([(n["scope"], n["sign"], n["why"], n["decision"]) for n in shown],
                         [("cut", -1, "she trails off here", "ending")])
        self.assertEqual([p["notes"] for p in told["pieces"][::2]], [[], []])

    def test_a_note_on_the_cut_stays_with_its_piece_when_lines_move_and_the_script_changes(self):
        self.said("/api/note", {"line": 13, "scope": "cut", "text": "the best line"})
        told = self.said("/api/move", {"line": 13, "by": -1})
        self.assertEqual([(p["line"], p["who"], len(p["notes"])) for p in told["pieces"]],
                         [(11, "GRACE", 1), (13, "ADA", 0), (15, "ADA", 0)])
        self.assertEqual(told["pieces"][0]["notes"][0]["value"], {"text": "the best line"})
        self.said("/api/note", {"line": 11, "scope": "cut", "thumb": 1})
        self.assertEqual(len(self.notes_of(self.script)), 2)          # one file still, whatever the script says now
        # trimmed away from the stretch the note was said of, it fits no piece, and is still shown
        told = self.said("/api/note", {"line": 15, "scope": "cut", "text": "the pause", "when": [85.5, 86.5]})
        told = self.said("/api/trim", {"line": 15, "b": 85.0})
        self.assertEqual(told["pieces"][2]["notes"], [])
        self.assertEqual([n["value"] for n in told["loose"]], [{"text": "the pause"}])

    def test_a_note_on_the_footage_is_written_on_the_recording_over_the_stretch_the_piece_uses(self):
        told = self.said("/api/note", {"line": 15, "scope": "footage", "thumb": -1, "text": "he looks away"})
        self.assertEqual(told["written"], ["talk.mp4.media-notes.json"])
        (note,) = self.notes_of(self.talk)
        self.assertEqual((note.kind, note.sign, note.value, note.why, note.when),
                         ("moment", -1, {"label": "pick"}, "he looks away", (81.0, 86.5)))
        self.assertEqual(note.context, {"conv": "short.conv", "line": 15, "decision": "span"})
        self.assertEqual(store.read(paths.beside(self.talk)).hash, store.identify(self.talk))
        self.assertFalse(paths.beside(self.script).exists())
        self.assertEqual([(n["scope"], n["file"], n["spans"], n["whole"]) for n in told["pieces"][2]["notes"]],
                         [("footage", "talk.mp4", [[81.0, 86.5]], False)])
        self.assertEqual([p["notes"] for p in told["pieces"][:2]], [[], []])
        # the next cut from that footage reads it where it reads every note
        standing = store.gather(self.talk, settings=self.settings).view(when=(80, 90), kinds=["moment"]).standing
        self.assertEqual([one.note.sign for one in standing], [-1])

    def test_a_comment_alone_and_a_stretch_marked_inside_the_piece(self):
        told = self.said("/api/note", {"line": 15, "scope": "footage", "text": "a cough", "when": [83.25, 82.0],
                                      "decision": "sound"})
        (note,) = self.notes_of(self.talk)
        self.assertEqual((note.kind, note.value, note.sign, note.when), ("comment", {"text": "a cough"}, None, (82.0, 83.25)))
        self.assertEqual(note.context["decision"], "sound")
        self.assertEqual(told["pieces"][2]["notes"][0]["spans"], [[82.0, 83.25]])
        # a stretch is kept inside its piece
        self.said("/api/note", {"line": 11, "scope": "footage", "thumb": 1, "when": [0, 2.5]})
        self.assertEqual(self.notes_of(self.talk)[1].when, (1.0, 2.5))

    def test_the_whole_recording_turned_down_is_the_note_media_view_writes(self):
        told = self.said("/api/note", {"line": 11, "scope": "footage", "whole": True, "text": "out of focus all through"})
        stretch, whole = self.notes_of(self.talk)
        self.assertEqual((stretch.kind, stretch.when), ("comment", (1.0, 4.0)))
        self.assertEqual((whole.kind, whole.value, whole.sign, whole.when, whole.why),
                         ("moment", {"label": "pick"}, -1, None, "out of focus all through"))
        self.assertEqual(whole.context, {"conv": "short.conv", "line": 11, "decision": "span"})
        # it stands on every piece cut from that recording
        self.assertEqual([[n["whole"] for n in p["notes"]] for p in told["pieces"]], [[False, True], [True], [True]])
        from constructive_media.notes import viewer

        listed = viewer.Viewer(self.cut, 0, settings=self.settings)
        self.addCleanup(listed._server.server_close)
        self.assertEqual({one["name"]: one.get("flag") for one in listed.listed()["files"]}["talk.mp4"], "reject")
        # with nothing else said, it is the one note
        self.said("/api/note", {"line": 13, "scope": "footage", "whole": True})
        self.assertEqual(len(self.notes_of(self.talk)), 3)

    def test_what_a_note_must_say(self):
        for body, why in (({"scope": "cut"}, "says something"), ({"scope": "everywhere", "thumb": 1}, "this cut only"),
                          ({"scope": "cut", "thumb": 5}, "up (1) or down (-1)"),
                          ({"scope": "cut", "whole": True}, "said of the footage"),
                          ({"scope": "cut", "thumb": 1, "decision": "mood"}, "is about one of"),
                          ({"scope": "cut", "thumb": 1, "when": [90, 95]}, "not inside this piece"),
                          ({"scope": "cut", "thumb": 1, "when": "later"}, "a start and an end")):
            self.assertIn(why, self.refused("/api/note", {"line": 15, **body}), body)
        self.assertFalse(paths.beside(self.script).exists())
        self.assertFalse(paths.beside(self.talk).exists())

    def test_a_note_is_taken_back_where_it_was_said(self):
        self.said("/api/note", {"line": 11, "scope": "cut", "thumb": 1})
        told = self.said("/api/note", {"line": 11, "scope": "footage", "thumb": -1})
        mine, theirs = told["pieces"][0]["notes"]
        self.assertEqual((mine["scope"], theirs["scope"], theirs["number"]), ("cut", "footage", 0))
        self.assertIn("no such note", self.refused("/api/withdraw", {"id": theirs["id"], "scope": "cut"}))
        self.assertIn("no such note", self.refused("/api/withdraw", {"id": mine["id"], "scope": "footage", "file": 0}))
        self.assertIn("no recording", self.refused("/api/withdraw", {"id": theirs["id"], "scope": "footage", "file": 7}))
        told = self.said("/api/withdraw", {"id": theirs["id"], "scope": "footage", "file": 0})
        self.assertEqual([n["scope"] for n in told["pieces"][0]["notes"]], ["cut"])
        told = self.said("/api/withdraw", {"id": mine["id"], "scope": "cut"})
        self.assertEqual(told["pieces"][0]["notes"], [])
        self.assertEqual([n.kind for n in self.notes_of(self.talk)], ["moment", "withdraw"])      # nothing is erased

    def test_notes_standing_on_the_footage_from_elsewhere_are_shown_on_the_pieces_that_use_it(self):
        store.add(self.talk, store.note("person:grace", "rating", when=[11.0, 30.0], value={"stars": 5}), settings=self.settings)
        store.add(self.talk, store.note("model:faces@2", "object", when=[0.0, 99.0], value={"label": "a lamp"}),
                  settings=self.settings)
        told = self.state()
        self.assertEqual([[(n["kind"], n["by"], n["spans"]) for n in p["notes"]] for p in told["pieces"]],
                         [[], [("rating", "person:grace", [[11.0, 30.0]])], []])

    def test_a_piece_whose_recording_is_not_here_takes_a_note_on_the_cut_only(self):
        self.talk.unlink()
        self.assertIn("not here to note", self.refused("/api/note", {"line": 11, "scope": "footage", "thumb": -1}))
        told = self.said("/api/note", {"line": 11, "scope": "cut", "thumb": -1})
        self.assertEqual(len(told["pieces"][0]["notes"]), 1)

    def test_a_dropped_piece_can_be_said_why_of(self):
        self.said("/api/drop", {"line": 13})
        told = self.said("/api/note", {"line": 13, "scope": "cut", "text": "said better later"})
        (note,) = self.notes_of(self.script)
        self.assertIsNone(note.when)
        self.assertEqual(told["pieces"][1]["notes"][0]["value"], {"text": "said better later"})


class FromATake(Served):
    script_text = ("@characters\nHOST: { persona: jo-host }\nGUEST: { persona: sam-guest }\n---\n"
                   "[source take:panel-01]\n[output 1:1]\n[camera CAM2]\nHOST[start:5, end:6]: one\n"
                   "[cut]\nGUEST[start:7, end:9, camera:CAM1]: two\n")

    def shoot(self):
        from constructive_media.shorts.shoot import Recording, Shoot

        at = lambda name: write_bytes(self.cut / name, 3000, seed=name.encode())  # noqa: E731
        return Shoot("panel-01", [
            Recording("CAM1", at("cam1.mp4"), 0.0, 10.0, picture=True, sound=True, primary=True),
            Recording("CAM2", at("cam2.mp4"), 4.0, 8.0, picture=True, sound=True),
            Recording("LAV1", at("lav1.wav"), -1.0, 12.0, sound=True, role="lav", wearer=("Jo Host", "jo-host")),
            Recording("LAV2", at("lav2.wav"), 0.5, 9.0, sound=True, role="lav", wearer=("Sam Guest", "sam-guest"))])

    def test_a_take_that_cannot_be_found_is_said_and_its_pieces_still_shown(self):
        def lost(name):
            from constructive_media.shorts.shoot import ShootError

            raise ShootError(f"no take {name} in the database")

        server = self.serve(shoot=lost)
        told = self.state(server)
        self.assertEqual([(p["who"], p["source"], p["a"], p["b"], p["file"]) for p in told["pieces"]],
                         [("HOST", "take:panel-01", 5.0, 6.0, None), ("GUEST", "take:panel-01", 7.0, 9.0, None)])
        self.assertIn("take panel-01 is found through the engine's database", told["pieces"][0]["why_not"])
        self.assertIn("no take panel-01", told["pieces"][0]["why_not"])
        status, answer, _ = self.ask("/api/note", {"rev": told["rev"], "line": 8, "scope": "footage", "thumb": -1},
                                     server=server)
        self.assertEqual(status, 400)
        self.assertEqual(self.ask("/api/trim", {"rev": told["rev"], "line": 8, "b": 5.5}, server=server)[0], 200)
        self.assertIn("out:5.5", self.script.read_text())

    def test_a_take_that_is_found_plays_each_line_from_its_camera_in_that_cameras_own_time(self):
        server = self.serve(shoot=self.shoot())
        told = self.state(server)
        self.assertEqual([(p["shown"], p["offset"], p["why_not"]) for p in told["pieces"]],
                         [("CAM2", 4.0, None), ("CAM1", 0.0, None)])
        self.assertEqual(self.ask(f"/media?i={told['pieces'][0]['file']}", server=server)[1],
                         (self.cut / "cam2.mp4").read_bytes())
        # a note on the footage goes to the camera seen and the microphone heard, each in its own time
        status, answer, _ = self.ask("/api/note", {"rev": told["rev"], "line": 8, "scope": "footage", "thumb": -1,
                                                   "text": "soft"}, server=server)
        self.assertEqual(status, 200, answer)
        self.assertEqual(sorted(json.loads(answer)["written"]), ["cam2.mp4.media-notes.json", "lav1.wav.media-notes.json"])
        self.assertEqual(store.read(paths.beside(self.cut / "cam2.mp4")).notes[0].when, (1.0, 2.0))
        self.assertEqual(store.read(paths.beside(self.cut / "lav1.wav")).notes[0].when, (6.0, 7.0))
        shown = json.loads(answer)["pieces"][0]["notes"]
        self.assertEqual([(n["file"], n["spans"]) for n in shown], [("cam2.mp4", [[5.0, 6.0]]), ("lav1.wav", [[5.0, 6.0]])])


class TheCommand(unittest.TestCase):
    def run_cli(self, *arguments):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                status = cli.main(list(arguments))
            except SystemExit as stopped:
                status = stopped.code
        return status, out.getvalue(), err.getvalue()

    def test_edit_serves_a_script_on_its_own_port_or_the_one_named(self):
        with mock.patch.object(cutpage, "run") as served:
            self.assertEqual(self.run_cli("shorts", "edit", "short-01.conv")[0], 0)
            served.assert_called_with("short-01.conv", 8794, open_page=True)
            self.assertEqual(self.run_cli("shorts", "edit", "short-01.conv", "--port", "9001", "--no-open")[0], 0)
            served.assert_called_with("short-01.conv", 9001, open_page=False)
            status, _, err = self.run_cli("shorts", "edit", "a.conv", "b.conv")
            self.assertNotEqual(status, 0)
            self.assertIn("takes one script", err)

    def test_it_says_what_it_serves_and_what_cannot_be_played(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "short.conv"
            script.write_text(SCRIPT, encoding="utf-8")
            settings = Settings.from_env({"CONSTRUCTIVE_MEDIA_HOME": str(Path(folder) / "home")})
            said = []
            with mock.patch.object(Settings, "from_env", return_value=settings), \
                    mock.patch.object(cutpage.ThreadingHTTPServer, "serve_forever", side_effect=KeyboardInterrupt), \
                    mock.patch.object(cutpage.webbrowser, "open") as opened:
                cutpage.run(script, 0, say=said.append)
                opened.assert_called_once()
                cutpage.run(script, 0, open_page=False, say=said.append)
                opened.assert_called_once()
        self.assertIn("3 pieces, 11.0 s", said[0])
        self.assertIn("not played: talk.mp4 is not here", said[1])
        self.assertTrue(any(line.startswith("serving http://127.0.0.1:") for line in said))

    def test_a_port_in_use_is_said(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "short.conv"
            script.write_text(SCRIPT, encoding="utf-8")
            settings = Settings.from_env({"CONSTRUCTIVE_MEDIA_HOME": str(Path(folder) / "home")})
            first = cutpage.Editor(script, 0, settings=settings)
            self.addCleanup(first._server.server_close)
            with self.assertRaisesRegex(cutpage.CutError, "try --port"):
                cutpage.Editor(script, first._server.server_address[1], settings=settings)


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class MadeForReal(Served):
    script_text = ("[source talk.mp4]\n[output 9:16 size:180x320]\n[captions off]\n[frame follow:centre]\n"
                   "A[start:1, end:2]: one two\n[cut]\nA[start:4, end:5]: three four\n")

    def setUp(self):
        from constructive_media import ffmpeg

        super().setUp()
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                   "-f", "lavfi", "-i", "testsrc=s=320x180:r=24:d=6", "-f", "lavfi", "-i", "sine=f=440:d=6",
                   "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", self.talk)

    def test_a_small_copy_is_made_as_the_render_makes_it_and_the_short_beside_the_script_is_left_alone(self):
        from constructive_media import ffmpeg

        beside = write_bytes(self.cut / "short.mp4", 64, seed=b"the short made before")
        told = self.said("/api/render")
        self.assertEqual(told["render"]["state"], "running")
        self.assertIn("being made already", self.refused("/api/render"))
        for _ in range(600):
            told = json.loads(self.ask("/api/rev")[1])
            if told["render"]["state"] != "running":
                break
            time.sleep(0.1)
        self.assertEqual(told["render"]["state"], "done", told["render"])
        self.assertEqual(told["render"]["rev"], told["rev"])
        status, body, headers = self.ask("/rendered")
        self.assertEqual((status, headers["Content-Type"]), (200, "video/mp4"))
        small = self.folder / "small.mp4"
        small.write_bytes(body)
        found = ffmpeg.probe(small)
        self.assertAlmostEqual(found.duration_s, 2.0, delta=0.3)
        self.assertEqual(found.width, 540)
        self.assertEqual(beside.read_bytes()[:21], b"the short made before")
        self.assertEqual(sorted(p.name for p in self.cut.iterdir()), ["intro.mp4", "short.conv", "short.mp4", "talk.mp4"])


if __name__ == "__main__":
    unittest.main()
