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
        self.assertIn(b'<div id="root">', page)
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
        # Grace's line was framed by the key Ada's left (a key holds until the next): moved before it, it says so
        # itself, and is framed as it was.
        graces = "GRACE[start:0:10.0, end:0:12.5, follow:centre, zoom:1.2]: Into the column names, mostly.   # keep this one"
        self.assertEqual((now[10], now[12]), (graces, SCRIPT.split("\n")[10]))
        self.assertEqual(told["line"], 11)
        self.unchanged_but(11, 13)
        self.assertEqual([(p["who"], p["a"]) for p in told["pieces"]], [("GRACE", 10.0), ("ADA", 1.0), ("ADA", 81.0)])
        self.assertEqual([(c["who"], c["a"], c["join"]["kind"]) for c in self.planned()["clips"]],
                         [("GRACE", 10.0, "cut"), ("ADA", 1.0, "cut"), ("ADA", 81.0, "dissolve")])
        self.assertEqual(self.said("/api/move", {"line": 11, "by": 1})["line"], 13)
        self.assertEqual(self.script.read_text(), SCRIPT.replace(SCRIPT.split("\n")[12], graces))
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


#: A made-up MagicDNS name, as `tailscale serve` puts in Host and Origin.
TAILNET = "desk.tail0a1b2c.ts.net:8801"


class WhoItAnswers(unittest.TestCase):
    """Which Host and Origin the cut editor answers, before a request is served."""

    def test_localhost_an_address_or_a_tailscale_name(self):
        for name in ("localhost", "LOCALHOST", "127.0.0.1", "::1", "100.64.0.2", "192.168.1.20",
                     "desk.tail0a1b2c.ts.net", "Desk.Tail0a1b2c.ts.net.", "[::1]"):
            self.assertTrue(cutpage._host_ok(cutpage._split_host(name)[0]), name)
        for name in ("", "elsewhere.example", "ts.net", "evil.ts.net.example", "desk.tail0a1b2c.ts.net.evil.example",
                     "-bad.ts.net"):
            self.assertFalse(cutpage._host_ok(cutpage._split_host(name)[0]), name)

    def test_a_proxied_origin_is_this_page_and_another_pages_is_not(self):
        proxied = {"Host": TAILNET, "Origin": f"https://{TAILNET}", "X-Forwarded-Proto": "https",
                   "X-Forwarded-Host": TAILNET}
        self.assertTrue(cutpage._for_this_server(proxied, "127.0.0.1"))
        self.assertTrue(cutpage._for_this_server(proxied, "100.64.0.8"))          # the phone, if it connects direct
        # The proxy rewrote Host to the upstream and left the browser's host in X-Forwarded-Host.
        rewritten = {"Host": "127.0.0.1:8794", "Origin": f"https://{TAILNET}", "X-Forwarded-Proto": "https",
                     "X-Forwarded-Host": TAILNET}
        self.assertTrue(cutpage._for_this_server(rewritten, "127.0.0.1"))
        self.assertFalse(cutpage._for_this_server(rewritten, "100.64.0.8"))       # a remote client cannot borrow it
        direct = {"Host": "100.64.0.2:8794", "Origin": "http://100.64.0.2:8794"}
        self.assertTrue(cutpage._for_this_server(direct, "100.64.0.9"))
        self.assertTrue(cutpage._for_this_server({"Host": "[::1]:8794"}, "::1"))
        self.assertTrue(cutpage._for_this_server({"Host": TAILNET}, "127.0.0.1"))  # opening the page sends no Origin
        for headers in (
            {**proxied, "Origin": "https://other.example"},
            {**proxied, "Origin": "https://other.tail0a1b2c.ts.net:8801"},
            {**proxied, "Origin": "https://desk.tail0a1b2c.ts.net"},             # another port
            {"Host": TAILNET, "Origin": f"https://{TAILNET}"},                    # https, and no proxy said so
            {"Host": "elsewhere.example:8801", "Origin": "http://elsewhere.example:8801"},
            {"Host": TAILNET, "Origin": "null", "X-Forwarded-Proto": "https"},
        ):
            self.assertFalse(cutpage._for_this_server(headers, "127.0.0.1"), headers)


class FromAPhone(Served):
    """The page opened from another machine: bound with `--host`, or proxied by `tailscale serve`."""

    def proxy(self, **over):
        """What a browser at the tailnet address sends, once `tailscale serve` has forwarded it."""
        headers = {"Host": TAILNET, "Origin": f"https://{TAILNET}", "X-Forwarded-Proto": "https",
                   "X-Forwarded-Host": TAILNET}
        headers.update(over)
        return headers

    def test_it_listens_where_host_says(self):
        self.assertEqual(self.server._server.server_address[0], "127.0.0.1")
        self.assertIsNone(self.server.nearby())
        wide = self.serve(host="0.0.0.0")
        self.assertEqual(wide._server.server_address[0], "0.0.0.0")
        self.assertEqual(wide.address, f"http://127.0.0.1:{wide.port}")
        near = wide.nearby()
        if near is not None:
            self.assertRegex(near, rf"^http://(\d+\.){{3}}\d+:{wide.port}$")
        chosen = self.serve(host="127.0.0.2")
        self.assertEqual((chosen._server.server_address[0], chosen.address),
                         ("127.0.0.2", f"http://127.0.0.2:{chosen.port}"))
        status, page, _ = self.ask("/", server=chosen)
        self.assertEqual(status, 200)
        self.assertIn(chosen.token.encode(), page)

    def test_a_proxied_page_is_read_and_its_comment_is_kept(self):
        headers = self.proxy()
        status, page, _ = self.ask("/", headers=headers)
        self.assertEqual(status, 200)
        self.assertIn(self.server.token.encode(), page)
        self.assertNotIn(b"{{token}}", page)
        # Opening the address sends no Origin; the page's own fetches do.
        self.assertEqual(self.ask("/", host=TAILNET)[0], 200)
        status, answer, _ = self.ask("/api/cut", headers=headers)
        self.assertEqual(status, 200, answer)
        told = json.loads(answer)
        self.assertEqual(told["script"], "short.conv")
        status, body, _ = self.ask(f"/media?i={told['pieces'][0]['file']}", headers=headers)
        self.assertEqual((status, body), (200, self.talk.read_bytes()))
        comment = {"rev": told["rev"], "line": 13, "scope": "cut", "text": "hold the pause"}
        status, answer, _ = self.ask("/api/note", comment, headers=headers)
        self.assertEqual(status, 200, answer)
        self.assertEqual(json.loads(answer)["written"], ["short.conv.media-notes.json"])
        (note,) = store.read(paths.beside(self.script)).notes
        self.assertEqual((note.kind, note.value), ("comment", {"text": "hold the pause"}))
        # The same comment, when the proxy has put the upstream in Host.
        rewritten = self.proxy(Host=f"127.0.0.1:{self.server.port}")
        status, answer, _ = self.ask("/api/note", {**comment, "text": "and from the proxy"}, headers=rewritten)
        self.assertEqual(status, 200, answer)
        self.assertEqual([one.value["text"] for one in store.read(paths.beside(self.script)).notes],
                         ["hold the pause", "and from the proxy"])
        # Reached by the machine's Tailscale address, with no proxy in front.
        direct = {"Host": "100.64.0.2:8794", "Origin": "http://100.64.0.2:8794"}
        self.assertEqual(self.ask("/api/cut", headers=direct)[0], 200)
        status, answer, _ = self.ask("/api/note", {**comment, "text": "on the tailscale address"}, headers=direct)
        self.assertEqual(status, 200, answer)
        self.assertEqual(store.read(paths.beside(self.script)).notes[-1].value, {"text": "on the tailscale address"})

    def test_another_origin_or_a_bad_token_changes_nothing(self):
        rev = self.state()["rev"]
        comment = {"rev": rev, "line": 13, "scope": "cut", "text": "should not be kept"}
        refused = (
            self.proxy(Origin="https://other.example"),
            self.proxy(Origin="https://other.tail0a1b2c.ts.net:8801"),
            self.proxy(Origin="https://desk.tail0a1b2c.ts.net"),
            {"Host": TAILNET, "Origin": f"https://{TAILNET}"},
            {"Host": "elsewhere.example:8801", "Origin": "https://elsewhere.example:8801",
             "X-Forwarded-Proto": "https"},
        )
        for headers in refused:
            self.assertEqual(self.ask("/", headers=headers)[0], 403, headers)
            self.assertEqual(self.ask("/api/cut", headers=headers)[0], 403, headers)
            self.assertNotIn(self.server.token.encode(), self.ask("/", headers=headers)[1])
            self.assertEqual(self.ask("/api/note", comment, headers=headers)[0], 403, headers)
        good = self.proxy()
        self.assertEqual(self.ask("/api/note", comment, token=False, headers=good)[0], 403)
        self.assertEqual(self.ask("/api/note", comment, token=False,
                                  headers={**good, "X-Token": "guessed"})[0], 403)
        self.assertFalse(paths.beside(self.script).exists())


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
            served.assert_called_with("short-01.conv", 8794, host="127.0.0.1", open_page=True)
            self.assertEqual(self.run_cli("shorts", "edit", "short-01.conv", "--port", "9001", "--no-open")[0], 0)
            served.assert_called_with("short-01.conv", 9001, host="127.0.0.1", open_page=False)
            self.assertEqual(self.run_cli("shorts", "edit", "short-01.conv", "--host", "0.0.0.0")[0], 0)
            served.assert_called_with("short-01.conv", 8794, host="0.0.0.0", open_page=True)
            self.assertEqual(self.run_cli("shorts", "edit", "short-01.conv", "--host", "100.64.0.2",
                                          "--port", "8801", "--no-open")[0], 0)
            served.assert_called_with("short-01.conv", 8801, host="100.64.0.2", open_page=False)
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

    def test_a_host_is_printed_as_an_address_that_opens(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "short.conv"
            script.write_text(SCRIPT, encoding="utf-8")
            settings = Settings.from_env({"CONSTRUCTIVE_MEDIA_HOME": str(Path(folder) / "home")})
            said = []
            with mock.patch.object(Settings, "from_env", return_value=settings), \
                    mock.patch.object(cutpage.ThreadingHTTPServer, "serve_forever", side_effect=KeyboardInterrupt), \
                    mock.patch.object(cutpage.webbrowser, "open") as opened:
                cutpage.run(script, 0, host="127.0.0.2", open_page=False, say=said.append)
                cutpage.run(script, 0, host="0.0.0.0", open_page=True, say=said.append)
        serving = [line for line in said if line.startswith("serving ")]
        self.assertRegex(serving[0], r"^serving http://127\.0\.0\.2:\d+ \(Ctrl-C to stop\)$")
        self.assertRegex(serving[1], r"^serving http://127\.0\.0\.1:\d+(, and http://\S+ on this network)? "
                         r"\(Ctrl-C to stop\)$")
        opened.assert_called_once()
        self.assertTrue(opened.call_args.args[0].startswith("http://127.0.0.1:"))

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


FRAMED = """@characters
ADA: { persona: ada }
GRACE: { persona: grace }
---
[source talk.mp4]
[output 9:16]
ADA[start:1, end:3]: One two three.
[cut]
GRACE[start:4, end:6, follow:centre, zoom:1.5, offset:0.5/-0.25]: Four five six.
[cut]
ADA[start:7, end:9]: Seven <key zoom:2 ease:hold> eight nine.
[cut]
GRACE[start:10, end:12, follow:fit]: Ten.
[cut]
ADA[start:13, end:15, follow:centre, zoom:1.2, offset:0/0@0 0.5/0@1]: Eleven.
"""


class Geometry(unittest.TestCase):
    """The window the page draws, and the numbers a window dragged there is written as."""

    def test_the_window_shown_is_the_one_the_renders_own_function_gives(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "short.conv"
            script.write_text(FRAMED)
            made = edit.plan(script, words=False)
        clip = made["clips"][1]
        picture, size = (1920, 1080), edit.SIZES["9:16"]
        boxes = edit.frame_boxes(clip, made["keys"], edit.follows(made["keys"], clip), {}, picture,
                                 edit._window(*picture, size))
        self.assertEqual(cutpage.shown(picture, size, 1.5, 0.5, -0.25), boxes[0][1])
        self.assertEqual(cutpage.shown(picture, size, follow="fit"), [0.0, 0.0, 1.0, 1.0])
        # At rest: the middle of the picture, as tall as it is, as wide as the short's shape gives.
        left, top, wide, high = cutpage.shown(picture, size)
        self.assertEqual((top, high), (0.0, 1.0))
        self.assertAlmostEqual(wide * 1920, 607, delta=1)
        self.assertAlmostEqual(left + wide / 2, 0.5, places=4)

    def test_a_window_dragged_is_written_as_numbers_that_put_it_back_where_it_was_left(self):
        import random

        chance = random.Random(7)
        for picture, size, within in (((1920, 1080), (1080, 1920), 1.0), ((1280, 720), (1080, 1350), 1.0),
                                      ((1080, 1920), (1080, 1920), 1.0), ((640, 360), (180, 320), 1.0),
                                      ((3840, 2160), (1080, 1920), 2.0), ((1920, 1080), None, 1.0)):
            width, height = picture
            cw, ch = edit._window(width, height, size or picture)
            for _ in range(200):
                zoom = chance.uniform(1.0, 8.0)
                wide, high = cw / zoom / width, ch / zoom / height
                box = [chance.uniform(0, 1 - wide), chance.uniform(0, 1 - high), wide, high]
                numbers = cutpage.framing_of(box, picture, size)
                self.assertTrue(1 <= numbers["zoom"] <= 8 and -1 <= numbers["x"] <= 1 and -1 <= numbers["y"] <= 1)
                # As the script would say them, read back by the format's own reader.
                line = conv.parse("[source a.mp4]\n" + cutpage.framed("A[start:1, end:2]: x", "centre", numbers)
                                  + "\n")["items"][-1]
                read = {key["property"]: key["value"] for key in line["keys"]}
                back = cutpage.shown(picture, size, read["zoom"], read["x"], read["y"])
                for was, now, side in zip(box, back, (width, height, width, height)):
                    self.assertAlmostEqual(was * side, now * side, delta=within, msg=(picture, size, box, numbers))

    def test_a_window_the_format_cannot_say_gives_the_nearest_it_can(self):
        picture, size = (1920, 1080), (1080, 1920)
        self.assertEqual(cutpage.framing_of([0.9, 0.0, 0.3, 1.0], picture, size), {"zoom": 1.054, "x": 1.0, "y": 0.0})
        self.assertEqual(cutpage.framing_of([0.0, 0.0, 0.9, 1.0], picture, size)["zoom"], 1.0)
        self.assertEqual(cutpage.framing_of([0.5, 0.5, 0.001, 0.001], picture, size)["zoom"], 8.0)
        for bad in ([1, 2, 3], "window", [0, 0, 0, 1], [0, 0, float("nan"), 1], None):
            with self.assertRaises(cutpage.CutError):
                cutpage.framing_of(bad, picture, size)

    def test_a_lines_framing_is_written_again_and_its_words_are_not_touched(self):
        line = "  ADA[start:1, end:3, x:0.2, hold:2, follow:faces]: One <key zoom:2> two   # kept"
        self.assertEqual(cutpage.framed(line, "centre", {"zoom": 1.25, "x": -0.5, "y": 0}),
                         "  ADA[start:1, end:3, follow:centre, zoom:1.25, offset:-0.5/0, hold:2]: One <key zoom:2> two   # kept")
        self.assertEqual(cutpage.framed("A[start:1, end:3]: x", "centre", {"zoom": 1, "x": 0, "y": 0},
                                        {"zoom": 1.3, "x": 0.2, "y": 0}),
                         "A[start:1, end:3, follow:centre, zoom:1->1.3, offset:0/0->0.2/0]: x")
        self.assertEqual(cutpage.framed("A[start:1, end:3, zoom:1->1.3, offset:0/0->0.2/0, follow:centre]: x", None),
                         "A[start:1, end:3]: x")
        self.assertEqual(cutpage._n(-0.0004), "0")

    def test_what_is_in_force_where_each_line_starts(self):
        states = cutpage.held(conv.parse(FRAMED)["items"])
        self.assertEqual(states[7]["begins"], {"follow": "faces", "zoom": 1.0, "x": 0.0, "y": 0.0})
        self.assertEqual(states[9]["begins"], {"follow": "centre", "zoom": 1.5, "x": 0.5, "y": -0.25})
        # A key holds until the next: the third line begins as the second left off, and leaves its own zoom.
        self.assertEqual(states[11]["before"], states[9]["begins"])
        self.assertEqual(states[13]["before"]["zoom"], 2)
        self.assertEqual(states[13]["marks"], {"follow": "faces", "zoom": 1.0, "x": 0.0, "y": 0.0})
        self.assertEqual(states[15]["before"]["follow"], "fit")

    def test_the_lines_after_a_change_begin_as_they_began(self):
        before = "[source a.mp4]\nA[start:1, end:2, zoom:1.5]: one\nA[start:3, end:4]: two\nA[start:5, end:6]: three\n"
        after = before.replace("zoom:1.5", "zoom:2, follow:centre")
        self.assertEqual(cutpage.pinned(before, after, "x.conv", skip={2}).split("\n")[2:4],
                         ["A[start:3, end:4, follow:faces, zoom:1.5]: two", "A[start:5, end:6]: three"])
        self.assertEqual(cutpage.pinned(before, before, "x.conv"), before)


class Framing(Served):
    """A piece's window: where the page is told it is, and what moving it writes."""

    script_text = FRAMED
    picture = (1920, 1080)

    def setUp(self):
        patcher = mock.patch.object(cutpage, "pictured", side_effect=lambda file: self.picture)
        patcher.start()
        self.addCleanup(patcher.stop)
        super().setUp()

    def frames(self):
        return {piece["line"]: piece["frame"] for piece in self.state()["pieces"]}

    def near(self, box, other, within=1.0):
        for a, b, side in zip(box, other, (*self.picture, *self.picture)):
            self.assertAlmostEqual(a * side, b * side, delta=within, msg=(box, other))

    def test_each_piece_is_told_its_window_or_that_the_render_will_choose(self):
        told = self.state()
        self.assertEqual((told["cast"], told["follows"], told["zooms"]), (["ADA", "GRACE"], ["faces", "group", "centre", "fit"], [1.0, 8.0]))
        frames = self.frames()
        first = frames[7]
        self.assertEqual((first["chooses"], first["boxes"], first["said"], first["picture"]), ("faces", None, False, [1920, 1080]))
        self.assertEqual(first["rest"], cutpage.shown(self.picture, (1080, 1920)))
        second = frames[9]
        self.assertEqual((second["follow"], second["chooses"], second["said"], second["pan"]), ("centre", None, True, False))
        self.assertEqual(second["boxes"], [[0.0, cutpage.shown(self.picture, (1080, 1920), 1.5, 0.5, -0.25)]])
        self.assertEqual((second["zoom"], second["x"], second["y"]), ([1.5, 1.5], [0.5, 0.5], [-0.25, -0.25]))
        # A key at a word is a cut to another framing inside the piece: drawn as a cut, not a glide.
        third = frames[11]
        self.assertTrue(third["inline"] and not third["said"])
        self.assertEqual(third["boxes"][0][1], second["boxes"][0][1])
        self.assertEqual(third["boxes"][-1][1], cutpage.shown(self.picture, (1080, 1920), 2, 0.5, -0.25))
        jump = [n for n in range(1, len(third["boxes"])) if third["boxes"][n][1] != third["boxes"][n - 1][1]]
        self.assertEqual(len(jump), 1)
        self.assertAlmostEqual(third["boxes"][jump[0]][0] - third["boxes"][jump[0] - 1][0], 0.001, places=3)
        self.assertTrue(frames[13]["whole"])
        self.assertEqual(frames[13]["boxes"], [[0.0, [0.0, 0.0, 1.0, 1.0]]])
        # Keys at times of their own are shown as they move.
        fifth = frames[15]
        self.assertTrue(fifth["timed"])
        self.assertEqual(fifth["boxes"][0][1], cutpage.shown(self.picture, (1080, 1920), 1.2, 0, 0))
        self.assertEqual(fifth["boxes"][-1][1], cutpage.shown(self.picture, (1080, 1920), 1.2, 0.5, 0))
        self.assertGreater(len(fifth["boxes"]), 3)

    def test_a_window_dragged_is_written_on_the_line_and_is_where_it_was_left(self):
        before = self.frames()
        box = [0.1, 0.2, 0.158, 0.5]
        asked = json.loads(self.ask("/api/window?line=9&box=" + ",".join(map(str, box)))[1])
        self.assertEqual(self.script.read_text(), FRAMED)                       # asking writes nothing
        self.near(asked["box"], box)
        told = self.said("/api/frame", {"line": 9, "box": box})
        self.assertEqual(told["line"], 9)
        self.assertEqual(self.lines()[8], f"GRACE[start:4, end:6, follow:centre, zoom:{asked['zoom']:g}, "
                                          f"offset:{asked['x']:g}/{asked['y']:g}]: Four five six.")
        now = self.frames()
        self.assertEqual(now[9]["boxes"], [[0.0, asked["box"]]])
        self.near(now[9]["boxes"][0][1], box)
        # The line after it began with this line's framing, and still begins with what that was.
        self.assertEqual(self.lines()[10], "ADA[start:7, end:9, zoom:1.5, offset:0.5/-0.25]: Seven "
                                           "<key zoom:2 ease:hold> eight nine.")
        self.assertEqual({line: now[line]["boxes"] for line in (11, 13, 15)}, {line: before[line]["boxes"] for line in (11, 13, 15)})
        self.assertEqual(told["undo"], "line 9 framed")
        self.said("/api/undo")
        self.assertEqual(self.script.read_text(), FRAMED)

    def test_a_window_dragged_where_the_render_would_choose_sets_it_by_hand(self):
        self.said("/api/frame", {"line": 7, "box": cutpage.shown(self.picture, (1080, 1920), 2, -1, 0)})
        self.assertEqual(self.lines()[6], "ADA[start:1, end:3, follow:centre, zoom:2, offset:-1/0]: One two three.")
        self.assertEqual(self.lines()[8], FRAMED.split("\n")[8])                # it says its own framing already
        frame = self.frames()[7]
        self.assertEqual((frame["chooses"], frame["boxes"][0][1][0]), (None, 0.0))

    def test_where_a_move_ends_is_set_apart_from_where_it_starts(self):
        end = cutpage.shown(self.picture, (1080, 1920), 2, 0.5, 0.5)
        self.said("/api/frame", {"line": 9, "box": end, "end": True})
        self.assertEqual(self.lines()[8], "GRACE[start:4, end:6, follow:centre, zoom:1.5->2, offset:0.5/-0.25->0.5/0.5]: Four five six.")
        frame = self.frames()[9]
        self.assertTrue(frame["pan"])
        self.assertEqual(frame["ends"], {"zoom": 2.0, "x": 0.5, "y": 0.5, "box": end})
        self.assertEqual(frame["boxes"][0][1], cutpage.shown(self.picture, (1080, 1920), 1.5, 0.5, -0.25))
        self.near(frame["boxes"][-1][1], end, within=2.0)                        # read a moment before the end
        self.assertGreater(len(frame["boxes"]), 2)
        # The start moved, the end stays; and in numbers.
        self.said("/api/frame", {"line": 9, "zoom": 1, "x": 0, "y": 0})
        self.assertIn("zoom:1->2, offset:0/0->0.5/0.5", self.lines()[8])
        self.said("/api/frame", {"line": 9, "y": -0.5, "end": True})
        self.assertIn("zoom:1->2, offset:0/0->0.5/-0.5", self.lines()[8])
        self.assertEqual(self.said("/api/frame", {"line": 9, "pan": False})["undo"], "line 9's move taken away")
        self.assertEqual(self.lines()[8], "GRACE[start:4, end:6, follow:centre, zoom:1, offset:0/0]: Four five six.")
        self.assertIn("no move to take away", self.refused("/api/frame", {"line": 9, "pan": False}))

    def test_who_a_line_follows_is_one_of_the_formats_or_of_the_cast(self):
        self.said("/api/frame", {"line": 9, "follow": "GRACE"})
        self.assertEqual(self.lines()[8], "GRACE[start:4, end:6, follow:GRACE]: Four five six.")
        frame = self.frames()[9]
        self.assertEqual((frame["chooses"], frame["boxes"]), ("GRACE", None))
        self.said("/api/frame", {"line": 9, "follow": "fit"})
        self.assertTrue(self.frames()[9]["whole"])
        self.said("/api/frame", {"line": 9, "follow": "centre"})
        self.assertEqual(self.lines()[8], "GRACE[start:4, end:6, follow:centre, zoom:1, offset:0/0]: Four five six.")
        # Following the faces again, where a zoom is held from the line before: said, so it is not on top of them.
        self.said("/api/frame", {"line": 13, "follow": "faces"})
        self.assertEqual(self.lines()[12], "GRACE[start:10, end:12, follow:faces, zoom:1, offset:0/0]: Ten.")
        for nobody in ("NOBODY", "", 7, None):
            self.assertIn("a character of the script (ADA, GRACE)", self.refused("/api/frame", {"line": 9, "follow": nobody}))

    def test_reset_gives_the_line_back_to_the_render(self):
        told = self.said("/api/frame", {"line": 9, "reset": True})
        self.assertEqual(self.lines()[8], "GRACE[start:4, end:6]: Four five six.")
        self.assertEqual(told["undo"], "line 9's framing given back to the render")
        self.assertEqual(self.frames()[9]["chooses"], "faces")
        # The line after it keeps the window it had, which it had from this line.
        self.assertIn("follow:centre, zoom:1.5, offset:0.5/-0.25", self.lines()[10])
        # A line that begins with what an earlier line left is given the script's own framing, said.
        self.said("/api/frame", {"line": 15, "reset": True})
        self.assertEqual(self.lines()[14], "ADA[start:13, end:15, follow:faces, zoom:1, offset:0/0]: Eleven.")

    def test_keys_at_words_are_kept_and_keys_at_times_are_left_alone(self):
        self.said("/api/frame", {"line": 11, "box": cutpage.shown(self.picture, (1080, 1920), 1.25, 0, 0)})
        self.assertEqual(self.lines()[10], "ADA[start:7, end:9, follow:centre, zoom:1.25, offset:0/0]: Seven "
                                           "<key zoom:2 ease:hold> eight nine.")
        self.assertEqual(self.frames()[11]["boxes"][-1][1], cutpage.shown(self.picture, (1080, 1920), 2, 0, 0))
        for asked in ({"box": [0.1, 0.1, 0.2, 0.6]}, {"zoom": 2}, {"follow": "faces"}):
            self.assertIn("keys at times of their own", self.refused("/api/frame", {"line": 15, **asked}))

    def test_what_a_framing_must_say(self):
        self.assertIn("a number from 1 to 8", self.refused("/api/frame", {"line": 9, "zoom": 9}))
        self.assertIn("a number from -1 to 1", self.refused("/api/frame", {"line": 9, "x": "left"}))
        self.assertIn("four numbers", self.refused("/api/frame", {"line": 9, "box": [1, 2]}))
        self.assertIn("who to `follow`, or `reset`", self.refused("/api/frame", {"line": 9}))
        self.assertIn("no piece at line 8", self.refused("/api/frame", {"line": 8, "zoom": 2}))
        status, answer, _ = self.ask("/api/window?line=9&box=1,2")
        self.assertEqual(status, 400)
        status, answer, _ = self.ask("/api/frame", {"rev": "stale", "line": 9, "zoom": 2})
        self.assertIn("changed since the page read it", json.loads(answer)["error"])

    def test_a_recording_with_no_picture_to_read_has_no_window(self):
        self.picture = None
        frame = self.frames()[9]
        self.assertEqual(list(frame), ["why_not"])
        self.assertIn("has no window to move here", self.refused("/api/frame", {"line": 9, "box": [0.1, 0.1, 0.2, 0.6]}))
        self.said("/api/frame", {"line": 9, "zoom": 2})                         # numbers need no picture
        self.assertIn("zoom:2, offset:0.5/-0.25", self.lines()[8])

    def test_a_piece_dropped_or_brought_back_leaves_the_others_framed_as_they_were(self):
        before = self.frames()
        self.said("/api/drop", {"line": 9})
        self.assertEqual(self.lines()[10], "ADA[start:7, end:9, follow:centre, zoom:1.5, offset:0.5/-0.25]: Seven "
                                           "<key zoom:2 ease:hold> eight nine.")
        self.assertEqual(self.frames()[11]["boxes"], before[11]["boxes"])
        self.said("/api/restore", {"line": 9})
        self.assertEqual(self.frames()[11]["boxes"], before[11]["boxes"])

    def test_a_piece_moves_to_a_place_and_each_is_framed_as_it_was(self):
        before = self.state()
        told = self.said("/api/move", {"line": 7, "to": 2})
        self.assertEqual(told["line"], 11)
        self.assertEqual([p["words"].split()[0] for p in told["pieces"]], ["Four", "Seven", "One", "Ten.", "Eleven."])
        self.assertEqual(told["undo"], "line 7 moved later, 2 places")
        was = {p["words"]: p["frame"]["boxes"] for p in before["pieces"]}
        self.assertEqual({p["words"]: p["frame"]["boxes"] for p in told["pieces"]}, was)
        self.assertEqual({p["words"]: p["frame"]["chooses"] for p in told["pieces"]}["One two three."], "faces")
        self.said("/api/undo")
        self.assertEqual(self.script.read_text(), FRAMED)
        self.assertIn("it is there already", self.refused("/api/move", {"line": 7, "to": 0}))
        for nowhere in (5, -1, "2", 1.5, True):
            self.assertIn("counted from 0", self.refused("/api/move", {"line": 7, "to": nowhere}))


class WorkedOut(Served):
    """Working out the framing: what `media shorts frame` does, started from the page."""

    def framer(self, release=None, text=None):
        from constructive_media.shorts import framing

        self.given = []

        def frame(script, target, **how):
            self.assertEqual(Path(script), self.script)
            self.given.append((how["text"], Path(target)))
            how["progress"]("line 13 (GRACE): framed on faces")
            if release is not None:
                release.wait(10)
            Path(target).write_text(text or SCRIPT.replace("GRACE[start:0:10.0, end:0:12.5]",
                                                           "# shot 1 of 1: the whole picture (no face)\n"
                                                           "GRACE[start:0:10.0, end:0:12.5, follow:fit]"))
            return {"lines": [{"line": 11, "what": "left as framed by hand"},
                              {"line": 13, "what": "framed shot by shot, in 1 part"}], "notes": ["a note"], "before": None}

        patcher = mock.patch.object(framing, "frame", side_effect=frame)
        patcher.start()
        self.addCleanup(patcher.stop)

    def finished(self):
        for _ in range(200):
            told = json.loads(self.ask("/api/rev")[1])
            if told["working"]["state"] != "running":
                return told
            time.sleep(0.02)
        self.fail("it never finished")

    def test_the_framing_is_worked_out_beside_the_page_and_written_as_one_change(self):
        import threading

        release = threading.Event()
        self.framer(release)
        told = self.said("/api/work-out")
        self.assertEqual(told["working"]["state"], "running")
        self.assertIn("worked out already", self.refused("/api/work-out"))
        self.assertEqual(self.script.read_text(), SCRIPT)
        release.set()
        told = self.finished()
        self.assertEqual((told["working"]["state"], told["working"]["said"]), ("done", "1 line framed shot by shot"))
        self.assertEqual(told["working"]["notes"], ["a note"])
        self.assertIn("GRACE[start:0:10.0, end:0:12.5, follow:fit]", self.script.read_text())
        self.assertEqual(sorted(p.name for p in self.cut.iterdir()), ["intro.mp4", "short.conv", "talk.mp4"])
        self.assertEqual(self.state()["undo"], "framing worked out")
        self.said("/api/undo")
        self.assertEqual(self.script.read_text(), SCRIPT)

    def test_a_script_changed_meanwhile_is_not_written_over(self):
        import threading

        release = threading.Event()
        self.framer(release)
        self.said("/api/work-out")
        changed = SCRIPT.replace("mostly.", "mostly!")
        self.script.write_text(changed)
        release.set()
        told = self.finished()
        self.assertEqual(told["working"]["state"], "failed")
        self.assertIn("changed while its framing was worked out", told["working"]["said"])
        self.assertEqual(self.script.read_text(), changed)

    def test_what_stops_it_is_said_and_a_script_it_would_break_is_left(self):
        from constructive_media.shorts import framing

        with mock.patch.object(framing, "frame", side_effect=framing.FrameError("talk.mp4 holds no picture")):
            self.said("/api/work-out")
            told = self.finished()
        self.assertEqual((told["working"]["state"], told["working"]["said"]), ("failed", "talk.mp4 holds no picture"))
        self.framer(text="[source talk.mp4]\nADA[start:1, end:2, zoom:99]: no\n")
        self.said("/api/work-out")
        told = self.finished()
        self.assertEqual(told["working"]["state"], "failed")
        self.assertIn("cannot be made", told["working"]["said"])
        self.assertEqual(self.script.read_text(), SCRIPT)


    def test_what_is_framed_is_the_script_that_was_asked_about_whatever_the_file_says_meanwhile(self):
        import threading

        release = threading.Event()
        self.framer(release)
        self.said("/api/work-out")
        self.script.write_text(SCRIPT + "# written meanwhile\n")
        self.script.write_text(SCRIPT)                       # and taken back before the job looks again
        release.set()
        told = self.finished()
        self.assertEqual(told["working"]["state"], "done")
        self.assertEqual(self.given[0][0], SCRIPT)           # the text it was given: not what the file said then
        self.assertNotIn("written meanwhile", self.script.read_text())

    def test_each_asking_writes_beside_the_script_in_a_file_of_its_own_gone_before_it_says_it_is_done(self):
        self.framer(text=SCRIPT)                              # nothing to frame: nothing written, and asked again
        self.said("/api/work-out")
        self.assertEqual(self.finished()["working"]["state"], "done")
        self.assertEqual(sorted(p.name for p in self.cut.iterdir()), ["intro.mp4", "short.conv", "talk.mp4"])
        self.said("/api/work-out")
        self.assertEqual(self.finished()["working"]["state"], "done")
        self.assertEqual(sorted(p.name for p in self.cut.iterdir()), ["intro.mp4", "short.conv", "talk.mp4"])
        (_, first), (_, second) = self.given
        self.assertNotEqual(first, second)
        self.assertEqual({first.parent, second.parent}, {self.cut})

    def test_a_finder_that_exits_is_said_and_the_next_asking_is_free(self):
        from constructive_media.shorts import framing

        with mock.patch.object(framing, "frame", side_effect=SystemExit("no face finder is installed")):
            self.said("/api/work-out")
            told = self.finished()
        self.assertEqual((told["working"]["state"], told["working"]["said"]), ("failed", "no face finder is installed"))
        self.framer()
        self.said("/api/work-out")
        self.assertEqual(self.finished()["working"]["state"], "done")

    def test_a_job_that_cannot_be_started_is_not_left_running(self):
        import threading

        real = threading.Thread

        def none_to_be_had(*args, **how):
            if getattr(how.get("target"), "__name__", "") == "_work_out":
                raise RuntimeError("can't start new thread")
            return real(*args, **how)

        with mock.patch.object(cutpage.threading, "Thread", side_effect=none_to_be_had):
            self.assertIn("could not be started", self.refused("/api/work-out"))
        told = json.loads(self.ask("/api/rev")[1])["working"]
        self.assertEqual(told["state"], "failed")
        self.framer()
        self.said("/api/work-out")
        self.assertEqual(self.finished()["working"]["state"], "done")

    def test_lines_it_did_not_frame_keep_the_ends_they_were_written_with(self):
        written = SCRIPT.replace("\n", "\r\n")
        with self.script.open("w", encoding="utf-8", newline="") as file:
            file.write(written)
        self.framer()
        self.said("/api/work-out")
        self.assertEqual(self.finished()["working"]["state"], "done")
        with self.script.open(encoding="utf-8", newline="") as file:
            after = file.read()
        self.assertNotIn("\n", after.replace("\r\n", ""))
        self.assertEqual(after, written.replace("GRACE[start:0:10.0, end:0:12.5]",
                                                "# shot 1 of 1: the whole picture (no face)\r\n"
                                                "GRACE[start:0:10.0, end:0:12.5, follow:fit]"))

    def test_line_ends_are_put_back_as_they_were(self):
        self.assertEqual(cutpage.ended_as("a\r\nb\r\nc", "a\nB\nB2\nc\n"), "a\r\nB\r\nB2\r\nc")
        self.assertEqual(cutpage.ended_as("a\nb\n", "a\nb\n"), "a\nb\n")
        self.assertEqual(cutpage.ended_as("a\nb", "a\nB\n"), "a\nB")
        self.assertEqual(cutpage.ended_as("a\r\nb\n", "A\nb\n"), "A\r\nb\n")


class KeptAsItWas(Framing):
    """What a change to one line must not do to another, and what the page is told of a framing that moves."""

    def write(self, text):
        self.script.write_text(text, encoding="utf-8")

    def test_a_line_that_moves_from_the_line_before_it_stops_that_line_being_changed(self):
        # B has no key at its start: its zoom eases to 2 from whatever A left. Nothing the page may write keeps it.
        self.write("[source talk.mp4]\n[output 9:16]\n"
                   "A[start:1, end:3, follow:centre, zoom:1.5]: One two.\n[cut]\n"
                   "B[start:4, end:8, zoom:2@2, ease:linear]: Three four.\n[cut]\n"
                   "C[start:9, end:11, follow:centre, zoom:1]: Five.\n")
        before = self.planned()
        self.assertAlmostEqual(edit.value_at(before["keys"], "zoom", 2.0), 1.75)     # as B starts
        # (moved, it is said by the line it would be on)
        for path, body, on in (("/api/frame", {"line": 3, "zoom": 3}, 5), ("/api/frame", {"line": 3, "follow": "fit"}, 5),
                               ("/api/frame", {"line": 3, "reset": True}, 5), ("/api/drop", {"line": 3}, 5),
                               ("/api/move", {"line": 5, "by": -1}, 3), ("/api/move", {"line": 3, "to": 2}, 3)):
            why = self.refused(path, body)
            self.assertIn(f"line {on} takes its framing from what is before it", why, (path, body))
            self.assertIn("Nothing was changed", why)
        # A line after it is not held by it: C says its own, and may be changed.
        self.said("/api/frame", {"line": 7, "zoom": 2})
        self.assertIn("C[start:9, end:11, follow:centre, zoom:2, offset:0/0]", self.script.read_text())

    def test_bringing_a_line_back_before_one_that_moves_from_it_is_refused(self):
        self.write("[source talk.mp4]\n[output 9:16]\n"
                   "# dropped: A[start:1, end:3, follow:centre, zoom:1.5]: One two.\n[cut]\n"
                   "B[start:4, end:8, zoom:2@2, ease:linear]: Three four.\n")
        self.assertIn("line 5 takes its framing", self.refused("/api/restore", {"line": 3}))

    def test_a_line_framed_as_the_one_before_it_is_given_that_framing_to_the_number(self):
        self.write("[source talk.mp4]\n[output 9:16]\n"
                   "A[start:1, end:3, follow:centre, zoom:1.2345, offset:0.33333/-0.1]: One two.\n[cut]\n"
                   "B[start:4, end:8]: Three four.\n")
        self.said("/api/frame", {"line": 3, "zoom": 2})
        self.assertEqual(self.lines()[4], "B[start:4, end:8, zoom:1.2345]: Three four.")
        keys = self.planned()["keys"]
        self.assertEqual([edit.value_at(keys, prop, 2.5) for prop in ("zoom", "x", "y")], [1.2345, 0.33333, -0.1])
        # and the line changed keeps what it was not asked to change
        self.assertEqual(self.lines()[2], "A[start:1, end:3, follow:centre, zoom:2, offset:0.33333/-0.1]: One two.")

    def test_where_a_move_ends_is_set_with_the_start_the_render_has(self):
        # The line begins inside a move written before it: its start is where the render has the window then.
        self.write("[source talk.mp4]\n[frame 9:16 centre zoom:2->4]\nA[start:0, end:4]: aa\n")
        self.assertEqual(self.frames()[3]["zoom"][0], 2.0)
        self.said("/api/frame", {"line": 3, "zoom": 3, "end": True})
        self.assertEqual(self.lines()[2], "A[start:0, end:4, follow:centre, zoom:2->3, offset:0/0]: aa")
        self.assertEqual(self.frames()[3]["zoom"][0], 2.0)
        # The second of two lines under it starts where the move had got to.
        self.write("[source talk.mp4]\n[frame 9:16 centre zoom:2->4 ease:linear]\nA[start:0, end:4]: aa\n"
                   "B[start:10, end:14]: bb\n")
        self.assertAlmostEqual(self.frames()[4]["zoom"][0], 3.0)
        self.said("/api/frame", {"line": 4, "zoom": 3.5, "end": True})
        self.assertEqual(self.lines()[3], "B[start:10, end:14, follow:centre, zoom:3->3.5, offset:0/0]: bb")
        self.assertAlmostEqual(self.frames()[3]["zoom"][0], 2.0)

    def test_a_change_to_a_line_under_a_move_that_runs_on_is_refused_for_the_lines_after_it(self):
        self.write("[source talk.mp4]\n[frame 9:16 centre zoom:2->4]\nA[start:0, end:4]: aa\nB[start:10, end:14]: bb\n")
        self.assertIn("line 4 takes its framing", self.refused("/api/frame", {"line": 3, "zoom": 3, "end": True}))
        self.assertIn("line 4 takes its framing", self.refused("/api/frame", {"line": 3, "zoom": 3}))

    def test_a_start_that_cannot_be_told_is_not_guessed(self):
        self.write("[source talk.mp4]\n[frame 9:16 centre zoom:2->4]\nA[start:0, end:4]: aa\n")
        with mock.patch.object(cutpage, "pictured", side_effect=lambda file: None):
            self.server._frames.clear()
            self.server._pictures.clear()
            for body in ({"zoom": 3, "end": True}, {"follow": "centre"}):
                self.assertIn("begins inside a move written before it", self.refused("/api/frame", {"line": 3, **body}))

    def test_the_plan_is_of_the_text_it_is_kept_under(self):
        other = FRAMED.replace("[cut]\nGRACE[start:10, end:12, follow:fit]: Ten.\n", "")
        self.write(other)                                    # an editor saved another script meanwhile
        made = self.server._planned(FRAMED)
        self.assertEqual([clip["line"] for clip in made["clips"]], [7, 9, 11, 13, 15])
        self.assertEqual([clip["line"] for clip in self.server._planned(other)["clips"]], [7, 9, 11, 13])

    def test_a_piece_is_the_whole_picture_only_when_all_of_it_is(self):
        self.write("[source talk.mp4]\n[output 9:16]\n"
                   "A[start:1, end:5, follow:fit]: One two <frame follow:centre zoom:2> three four.\n[cut]\n"
                   "B[start:6, end:8, follow:fit]: Five.\n")
        frames = self.frames()
        self.assertFalse(frames[3]["whole"])
        self.assertEqual(frames[3]["follows"], ["fit", "centre"])
        self.assertEqual(frames[3]["boxes"][0][1], [0.0, 0.0, 1.0, 1.0])
        self.assertEqual(frames[3]["boxes"][-1][1], cutpage.shown(self.picture, (1080, 1920), 2))
        self.assertTrue(frames[5]["whole"])

    def test_a_move_that_only_passes_through_a_piece_is_read_through_it(self):
        self.write("[source talk.mp4]\n[frame 9:16 centre zoom:1->1.4 ease:linear]\nA[start:0, end:4]: aa\n"
                   "B[start:10, end:14]: bb\n")
        frames = self.frames()
        for line, (first, last) in ((3, (1.0, 1.2)), (4, (1.2, 1.4))):
            boxes = frames[line]["boxes"]
            self.assertGreater(len(boxes), 1, line)
            self.near(boxes[0][1], cutpage.shown(self.picture, (1080, 1920), first))
            self.assertAlmostEqual(boxes[-1][0], 3.999, places=3)
            self.near(boxes[-1][1], cutpage.shown(self.picture, (1080, 1920), last), within=2.0)
        # A window that stays is still told once.
        self.write(FRAMED)
        self.assertEqual(len(self.frames()[9]["boxes"]), 1)

    def test_a_key_at_a_word_is_put_where_the_recording_says_the_word_was_said(self):
        text = ("[source talk.mp4]\n[output 9:16]\n"
                "A[start:0, end:4, follow:centre, zoom:1]: abcd <key zoom:2 ease:hold> efgh\n")
        self.write(text)

        def cut_at():
            boxes = self.frames()[3]["boxes"]
            return next(boxes[n][0] for n in range(1, len(boxes)) if boxes[n][1] != boxes[n - 1][1])

        self.assertAlmostEqual(cut_at(), 2.0, delta=0.3)     # by its letters, when no words are kept
        (self.cut / "talk.words.json").write_text(json.dumps({"words": [
            {"start": 0.0, "end": 0.5, "text": "abcd"}, {"start": 3.0, "end": 3.5, "text": "efgh"}]}))
        self.write(text + "# read again\n")
        with mock.patch("constructive_media.captions.words_of", side_effect=AssertionError("nothing is heard here")):
            self.assertAlmostEqual(cut_at(), 3.0, places=2)


class TheBuiltPage(Served):
    """The page as it is built from apps/pages and kept in the package: all there, and nothing from elsewhere."""

    def named(self):
        import re

        page = (cutpage.PAGE / "index.html").read_text(encoding="utf-8")
        return page, re.findall(r'(?:src|href)="([^"]+)"', page)

    def test_the_page_names_only_files_that_are_kept_with_it(self):
        page, named = self.named()
        self.assertIn('<meta name="media-token" content="{{token}}"', page)
        self.assertTrue(named)
        for name in named:
            self.assertTrue(name.startswith("./assets/"), name)
            self.assertTrue((cutpage.PAGE / name).is_file(), name)
        kept = sorted(file.name for file in (cutpage.PAGE / "assets").iterdir())
        self.assertEqual(sorted(name.rsplit("/", 1)[1] for name in named), kept)   # and nothing is kept that it does not name

    def test_nothing_is_fetched_from_anywhere_else(self):
        import re

        for file in (cutpage.PAGE / "assets").iterdir():
            text = file.read_text(encoding="utf-8")
            if file.suffix == ".css":
                self.assertEqual(re.findall(r"url\((?!['\"]?data:)[^)]*\)", text), [], file.name)
                self.assertNotIn("@import", text)
            self.assertEqual(re.findall(r"""(?:src|href)=["']https?://""", text), [], file.name)

    def test_its_files_are_sent_by_their_exact_names_and_nothing_else_is(self):
        _, named = self.named()
        kinds = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}
        for name in named:
            status, body, headers = self.ask(name[1:])
            self.assertEqual((status, headers["Content-Type"]), (200, kinds[Path(name).suffix]), name)
            self.assertEqual(body, (cutpage.PAGE / name).read_bytes())
            self.assertEqual(self.ask(name[1:], host="elsewhere.example")[0], 403)
        for nothing in ("/assets/", "/assets/nothing.js", "/assets/../index.html", "/assets/%2e%2e/index.html",
                        "/assets/..%2Fcutpage.py", "/cutpage.py", "/assets//etc/hosts"):
            self.assertEqual(self.ask(nothing)[0], 404, nothing)


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class FramedForReal(Served):
    """A window set on the page is the part of the picture the render shows."""

    script_text = ("[source talk.mp4]\n[output 9:16 size:180x320]\n[captions off]\n"
                   "A[start:1, end:2]: one two\n[cut]\nA[start:4, end:5]: three four\n")

    def setUp(self):
        from constructive_media import ffmpeg

        super().setUp()
        # Brighter from left to right and redder from top to bottom: where a window is can be read off it.
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                   "-f", "lavfi", "-i", "nullsrc=s=640x360:r=24:d=6", "-f", "lavfi", "-i", "sine=f=440:d=6",
                   "-vf", "geq=lum='X/W*255':cb=128:cr='Y/H*255',format=yuv420p",
                   "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10", "-c:a", "aac", "-shortest", self.talk)

    def test_the_render_shows_the_part_of_the_picture_the_window_was_left_on(self):
        import numpy as np

        from constructive_media import ffmpeg

        box = [0.55, 0.5, 0.158203125, 0.5]                      # right of the middle, the lower half
        self.assertEqual(self.state()["pieces"][0]["frame"]["picture"], [640, 360])
        told = self.said("/api/frame", {"line": 4, "box": box})
        shown = told["pieces"][0]["frame"]["boxes"][0][1]
        for was, now, side in zip(box, shown, (640, 360, 640, 360)):
            self.assertAlmostEqual(was * side, now * side, delta=1.0)
        made = edit.render(self.script, self.folder / "made.mp4", settings=self.settings, notes_file=False)
        raw = ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", "0.5", "-i", made["output"], "-frames:v", "1",
                         "-f", "rawvideo", "-pix_fmt", "yuv444p", "-", binary=True).stdout
        luma, _, red = np.frombuffer(raw, dtype=np.uint8).reshape(3, 320, 180).astype(float)
        left, top, wide, high = shown
        # Its left and right edges are as bright as the picture is at the window's, its top and bottom as red.
        self.assertAlmostEqual(luma[:, :3].mean(), left * 255, delta=6)
        self.assertAlmostEqual(luma[:, -3:].mean(), (left + wide) * 255, delta=6)
        self.assertAlmostEqual(red[:5, :].mean(), top * 255, delta=8)
        self.assertAlmostEqual(red[-5:, :].mean(), (top + high) * 255, delta=8)
        # The piece after it was framed by the render and still is: nothing was written on it but that.
        self.assertEqual(self.lines()[5], "A[start:4, end:5, follow:faces, zoom:1, offset:0/0]: three four")


if __name__ == "__main__":
    unittest.main()
