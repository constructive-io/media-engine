"""`media shorts edit`: what the page changes beyond a piece's times and window.

A line's words as the captions show them, the keys among its words, a piece split, written again or added from a
recording, what a line says of itself, and the marks between lines (joins, captions, what is made, the grade, a name
card). Each is asked of the server as the page asks it, and read back from the script on disk: what the page does
not change is as it was written, and what it leaves is a short the render plans.
"""

import json
from unittest import mock

from constructive_media import conv
from constructive_media.shorts import cutlines, cutpage, edit

from .support import HAVE_FFMPEG
from .test_shorts_edit_page import HAVE_NUMPY, HAVE_PIL, Served

SCRIPT = """# a short about column names
@characters
ADA: { persona: ada }
GRACE: { persona: grace }
---
[source talk.mp4]
[output 9:16 size:1080x1920 loud:-14]
[captions pop highlight:#01a1ff font:"Example Black"]
[frame follow:faces]
ADA[start:1, end:5, follow:centre, zoom:1.2]: Where does the time really go?
[cut]
GRACE[start:10, end:14, follow:faces, zoom:1]: Into the {CVSS|C V S S} names, mostly.   # kept
[join dissolve for:0.4]
ADA[start:20, end:26, follow:centre, zoom:1]: And then <key zoom:1.3> into the tests.
"""
FIRST, SECOND, THIRD = 10, 12, 14

#: The words of the recording, as a words file keeps them: the first line's, said unevenly.
HEARD = [{"text": w, "start": a, "end": b} for w, a, b in (
    ("Where", 1.0, 1.2), ("does", 1.3, 1.5), ("the", 1.6, 1.7), ("time", 2.0, 2.6), ("really", 3.0, 3.5),
    ("go?", 4.0, 4.6), ("Then", 30.0, 30.4), ("it", 30.5, 30.7), ("stopped.", 31.0, 31.8))]


class Worded(Served):
    script_text = SCRIPT

    def setUp(self):
        patcher = mock.patch.object(cutpage, "pictured", side_effect=lambda file: (1920, 1080))
        patcher.start()
        self.addCleanup(patcher.stop)
        super().setUp()

    def piece(self, line, told=None):
        return next(piece for piece in (told or self.state())["pieces"] if piece["line"] == line)

    def heard(self):
        (self.cut / "talk.words.json").write_text(json.dumps({"words": HEARD}), encoding="utf-8")

    def clip(self, line):
        return next(clip for clip in edit.plan(self.script, words=False)["clips"] if clip["line"] == line)

    def box_at(self, frame, into):
        """The window `into` seconds into a piece, between the two readings either side, as the page draws it."""
        boxes = frame["boxes"]
        for (t0, b0), (t1, b1) in zip(boxes, boxes[1:]):
            if t0 <= into <= t1:
                share = (into - t0) / (t1 - t0) if t1 > t0 else 0.0
                return [a + (b - a) * share for a, b in zip(b0, b1)]
        return boxes[-1][1] if into > boxes[-1][0] else boxes[0][1]

    def near(self, box, other, places=3):
        for a, b in zip(box, other):
            self.assertAlmostEqual(a, b, places=places, msg=(box, other))

    def but(self, before, *changed):
        """Every line of the script but those named is as it was."""
        now = self.lines()
        was = before.split("\n")
        self.assertEqual(len(now), len(was))
        for n, (a, b) in enumerate(zip(was, now), start=1):
            if n not in changed:
                self.assertEqual(a, b, f"line {n}")


class TheWords(Worded):
    def test_a_piece_is_told_its_words_as_shown_and_as_said_with_when_each_is_said(self):
        text = self.piece(SECOND)["text"]
        self.assertIsNone(text["why_not"])
        self.assertEqual([(w["shown"], w["said"], w["word"], w["count"]) for w in text["words"]][:4],
                         [("Into", "Into", 0, 1), ("the", "the", 1, 1), ("CVSS", "C V S S", 2, 4), ("names,", "names,", 6, 1)])
        self.assertEqual(text["words"][0]["at"], 0.0)
        self.assertTrue(all(a["at"] < b["at"] for a, b in zip(text["words"], text["words"][1:])))
        self.assertEqual(text["style"], "pop")
        self.assertEqual(" ".join(said for _, _, said in text["captions"]), "Into the CVSS names, mostly. # kept")

    def test_the_words_are_timed_by_the_recordings_words_when_they_are_kept_beside_it(self):
        self.heard()
        words = self.piece(FIRST)["text"]["words"]
        self.assertEqual([(w["shown"], w["at"]) for w in words],
                         [("Where", 0.0), ("does", 0.3), ("the", 0.6), ("time", 1.0), ("really", 2.0), ("go?", 3.0)])

    def test_a_word_shown_another_way_is_said_and_timed_as_it_was(self):
        self.heard()
        before = self.script.read_text()
        was = edit.plan(self.script)["clips"][0]
        told = self.said("/api/words", {"line": FIRST, "first": 3, "shown": "TIME"})
        self.assertEqual(self.lines()[FIRST - 1],
                         "ADA[start:1, end:5, follow:centre, zoom:1.2]: Where does the {TIME|time} really go?")
        self.but(before, FIRST)
        now = edit.plan(self.script)["clips"][0]
        self.assertEqual((now["words"], now["timed"]), (was["words"], was["timed"]))
        self.assertEqual([w for w, _, _ in edit.captioned(now)], ["Where", "does", "the", "TIME", "really", "go?"])
        self.assertEqual([(a, b) for _, a, b in edit.captioned(now)], [(a, b) for _, a, b in edit.captioned(was)])
        self.assertEqual(self.piece(FIRST, told)["text"]["words"][3], {
            "said": "time", "shown": "TIME", "word": 3, "count": 1, "plain": True, "at": 1.0, "to": 1.6})
        # Shown as it is said again, the braces go, and the line is the line it was.
        self.said("/api/words", {"line": FIRST, "first": 3, "shown": "time"})
        self.assertEqual(self.script.read_text(), before)

    def test_words_hidden_have_no_caption_and_are_still_said(self):
        self.said("/api/words", {"line": FIRST, "first": 4, "shown": ""})
        self.assertIn("the time {|really} go?", self.lines()[FIRST - 1])
        clip = self.clip(FIRST)
        self.assertEqual(clip["words"], ["Where", "does", "the", "time", "really", "go?"])
        self.assertEqual([w for w, _, _ in edit.captioned(clip)], ["Where", "does", "the", "time", "go?"])
        self.assertEqual(self.piece(FIRST)["text"]["words"][4]["shown"], "")
        self.said("/api/undo")
        self.assertEqual(self.script.read_text(), SCRIPT)

    def test_several_words_are_shown_as_one_and_a_group_is_changed_whole(self):
        self.said("/api/words", {"line": FIRST, "first": 1, "last": 2, "shown": "did"})
        self.assertIn("Where {did|does the} time really go?", self.lines()[FIRST - 1])
        self.said("/api/words", {"line": SECOND, "first": 2, "shown": "C.V.S.S."})
        self.assertIn("Into the {C.V.S.S.|C V S S} names, mostly.   # kept", self.lines()[SECOND - 1])
        self.said("/api/words", {"line": SECOND, "first": 2, "shown": "C V S S"})
        self.assertIn("Into the C V S S names, mostly.", self.lines()[SECOND - 1])

    def test_a_key_stays_at_its_word_when_the_words_before_it_are_shown_otherwise(self):
        was = self.piece(THIRD)["text"]["keys"]
        self.assertEqual([(k["n"], k["kind"], k["word"], k["zoom"], k["ease"]) for k in was], [(0, "key", 2, 1.3, "in-out")])
        told = self.said("/api/words", {"line": THIRD, "first": 0, "last": 1, "shown": "And so then, well,"})
        self.assertEqual(self.lines()[THIRD - 1],
                         "ADA[start:20, end:26, follow:centre, zoom:1]: {And so then, well,|And then} <key zoom:1.3> into the tests.")
        self.assertEqual(self.piece(THIRD, told)["text"]["keys"], was)

    def test_what_the_format_would_read_another_way_is_refused_and_nothing_is_written(self):
        self.assertIn("takes no", self.refused("/api/words", {"line": FIRST, "first": 0, "shown": "a {b}"}))
        self.assertIn("takes no", self.refused("/api/words", {"line": FIRST, "first": 0, "shown": "<key zoom:2>"}))
        self.assertIn("cannot be written as it was asked", self.refused("/api/words", {"line": FIRST, "first": 0, "shown": "Note: where"}))
        self.assertIn("mark is written between", self.refused("/api/words", {"line": THIRD, "first": 1, "last": 2, "shown": "x"}))
        self.assertIn("one of the line's 6 words", self.refused("/api/words", {"line": FIRST, "first": 6, "shown": "x"}))
        self.assertIn("already", self.refused("/api/words", {"line": FIRST, "first": 0, "shown": "Where"}))
        self.assertIn("no piece", self.refused("/api/words", {"line": 11, "first": 0, "shown": "x"}))

    def test_a_line_with_a_span_of_its_own_is_left_to_the_file(self):
        self.script.write_text(SCRIPT.replace("And then <key", "And {whisper: then} <key"))
        text = self.piece(THIRD)["text"]
        self.assertEqual([w["plain"] for w in text["words"]][:3], [True, False, True])
        self.assertIn("settings of their own", self.refused("/api/words", {"line": THIRD, "first": 1, "shown": "x"}))


class TheKeys(Worded):
    def test_a_key_is_added_at_the_word_said_nearest_a_little_closer_than_the_picture_is(self):
        self.heard()
        before = self.script.read_text()
        told = self.said("/api/key", {"line": FIRST, "add": True, "at": 2.1})
        self.assertEqual(self.lines()[FIRST - 1],
                         "ADA[start:1, end:5, follow:centre, zoom:1.2]: Where does the time <key zoom:1.5> really go?")
        self.assertEqual((told["line"], told["key"]), (FIRST, 0))
        key = self.piece(FIRST, told)["text"]["keys"][0]
        self.assertEqual((key["word"], key["at"], key["zoom"], key["ease"]), (4, 2.0, 1.5, "in-out"))
        # The window is drawn where the render has it as the key falls, and the piece after it is framed as it was.
        frame = self.piece(FIRST, told)["frame"]
        self.near(self.box_at(frame, 2.0), cutpage.shown((1920, 1080), (1080, 1920), 1.5))
        self.near(self.box_at(frame, 0.0), cutpage.shown((1920, 1080), (1080, 1920), 1.2))
        self.but(before, FIRST)

    def test_a_key_is_moved_to_another_word_by_time_or_by_word(self):
        told = self.said("/api/key", {"line": THIRD, "n": 0, "word": 4})
        self.assertTrue(self.lines()[THIRD - 1].endswith(": And then into the <key zoom:1.3> tests."))
        self.assertEqual(self.piece(THIRD, told)["text"]["keys"][0]["word"], 4)
        at = self.piece(THIRD, told)["text"]["words"][1]["at"]
        self.said("/api/key", {"line": THIRD, "n": 0, "at": at + 0.01})
        self.assertTrue(self.lines()[THIRD - 1].endswith(": And <key zoom:1.3> then into the tests."))
        self.said("/api/key", {"line": THIRD, "n": 0, "at": 99})
        self.assertTrue(self.lines()[THIRD - 1].endswith(": And then into the tests. <key zoom:1.3>"))
        self.assertIn("so already", self.refused("/api/key", {"line": THIRD, "n": 0, "word": 5}))

    def test_a_key_is_given_a_window_numbers_an_ease_and_who_it_cuts_to(self):
        box = cutpage.shown((1920, 1080), (1080, 1920), 2.0, 0.5, 0.0)
        told = self.said("/api/key", {"line": THIRD, "n": 0, "box": box})
        # The line says what it begins with of what the key sets, so the move to the key starts with the line.
        self.assertEqual(self.lines()[THIRD - 1], "ADA[start:20, end:26, offset:0/0, follow:centre, zoom:1]: "
                                                  "And then <key zoom:2 offset:0.5/0> into the tests.")
        frame = self.piece(THIRD, told)["frame"]
        key = self.piece(THIRD, told)["text"]["keys"][0]
        self.near(self.box_at(frame, key["at"]), box)
        self.near(self.box_at(frame, 0.0), cutpage.shown((1920, 1080), (1080, 1920)))
        self.said("/api/key", {"line": THIRD, "n": 0, "zoom": 1.6})
        self.assertIn("<key zoom:1.6 offset:0.5/0>", self.lines()[THIRD - 1])
        self.said("/api/key", {"line": THIRD, "n": 0, "y": -0.25})
        self.assertIn("<key zoom:1.6 offset:0.5/-0.25>", self.lines()[THIRD - 1])
        self.said("/api/key", {"line": THIRD, "n": 0, "ease": "hold"})
        self.assertIn("<key zoom:1.6 offset:0.5/-0.25 ease:hold>", self.lines()[THIRD - 1])
        self.assertEqual(self.piece(THIRD)["text"]["keys"][0]["ease"], "hold")
        self.said("/api/key", {"line": THIRD, "n": 0, "ease": "in-out"})
        self.assertIn("<key zoom:1.6 offset:0.5/-0.25>", self.lines()[THIRD - 1])
        self.said("/api/key", {"line": THIRD, "n": 0, "follow": "GRACE"})
        self.assertIn("<key zoom:1.6 offset:0.5/-0.25 follow:GRACE>", self.lines()[THIRD - 1])
        self.assertEqual(self.piece(THIRD)["text"]["keys"][0]["follow"], "GRACE")
        self.said("/api/key", {"line": THIRD, "n": 0, "follow": None})
        self.assertIn("<key zoom:1.6 offset:0.5/-0.25>", self.lines()[THIRD - 1])
        edit.plan(self.script, words=False)

    def test_a_key_is_taken_away_and_undo_brings_it_back(self):
        told = self.said("/api/key", {"line": THIRD, "n": 0, "remove": True})
        self.assertEqual(self.lines()[THIRD - 1], "ADA[start:20, end:26, follow:centre, zoom:1]: And then into the tests.")
        self.assertEqual(self.piece(THIRD, told)["text"]["keys"], [])
        self.assertEqual(told["undo"], f"line {THIRD}: a key taken away")
        self.said("/api/undo")
        self.assertEqual(self.script.read_text(), SCRIPT)

    def test_what_a_key_cannot_be_is_refused(self):
        self.assertIn("1 key at its words", self.refused("/api/key", {"line": THIRD, "n": 3, "remove": True}))
        self.assertIn("from 1 to 8", self.refused("/api/key", {"line": THIRD, "n": 0, "zoom": 12}))
        self.assertIn("reached by one of", self.refused("/api/key", {"line": THIRD, "n": 0, "ease": "bounce"}))
        self.assertIn("cuts to", self.refused("/api/key", {"line": THIRD, "n": 0, "follow": "NOBODY"}))
        self.assertIn("is given", self.refused("/api/key", {"line": THIRD, "n": 0}))
        self.assertIn("in seconds", self.refused("/api/key", {"line": THIRD, "add": True}))
        # On a line the render frames itself a key's zoom is set in numbers, and its window is not dragged.
        self.said("/api/key", {"line": SECOND, "add": True, "at": 1.0, "zoom": 1.4})
        self.assertIn("frames this line itself", self.refused("/api/key", {"line": SECOND, "n": 0, "box": [0.1, 0.1, 0.2, 0.6]}))
        self.said("/api/key", {"line": SECOND, "n": 0, "zoom": 1.7})
        self.assertEqual(self.lines()[SECOND - 1], "GRACE[start:10, end:14, follow:faces, zoom:1]: "
                                                   "Into the <key zoom:1.7> {CVSS|C V S S} names, mostly.   # kept")

    def test_the_piece_after_a_key_is_framed_as_it_was(self):
        self.script.write_text(SCRIPT.replace("ADA[start:20, end:26, follow:centre, zoom:1]: And then <key zoom:1.3>",
                                              "ADA[start:20, end:26]: And then"))
        was = self.piece(THIRD)["frame"]["zoom"][0]
        self.said("/api/key", {"line": SECOND, "add": True, "at": 1.0, "zoom": 1.4})
        self.assertTrue(self.lines()[THIRD - 1].startswith("ADA[start:20, end:26, zoom:1]: And then"))
        self.assertEqual(self.piece(THIRD)["frame"]["zoom"][0], was)

    def test_a_frame_at_a_word_is_a_key_that_jumps(self):
        self.script.write_text(SCRIPT.replace("<key zoom:1.3>", "<frame zoom:1.6>"))
        key = self.piece(THIRD)["text"]["keys"][0]
        self.assertEqual((key["kind"], key["zoom"], key["ease"], key["plain"]), ("frame", 1.6, "hold", True))
        self.said("/api/key", {"line": THIRD, "n": 0, "zoom": 2})
        self.assertIn("<frame zoom:2>", self.lines()[THIRD - 1])
        self.assertIn("has no ease", self.refused("/api/key", {"line": THIRD, "n": 0, "ease": "linear"}))
        self.script.write_text(SCRIPT.replace("<key zoom:1.3>", "<frame zoom:1→1.6>"))
        self.assertFalse(self.piece(THIRD)["text"]["keys"][0]["plain"])
        self.assertIn("says more than a key", self.refused("/api/key", {"line": THIRD, "n": 0, "zoom": 2}))
        self.said("/api/key", {"line": THIRD, "n": 0, "remove": True})


class ThePieces(Worded):
    def test_a_piece_is_split_where_the_player_stands_its_words_and_keys_going_each_way(self):
        was = edit.plan(self.script, words=False)["seconds"]
        told = self.said("/api/split", {"line": THIRD, "at": 23.3})
        self.assertEqual(told["line"], THIRD + 1)
        self.assertEqual(self.lines()[THIRD - 1:THIRD + 1],
                         ["ADA[start:20, end:23.3, follow:centre, zoom:1]: And then <key zoom:1.3> into",
                          "ADA[start:23.3, end:26]: the tests."])
        made = edit.plan(self.script, words=False)
        self.assertEqual(made["seconds"], was)
        self.assertEqual([(c["a"], c["b"]) for c in made["clips"][2:]], [(20.0, 23.3), (23.3, 26.0)])
        self.assertEqual(told["undo"], f"line {THIRD} split at 23.3")
        self.said("/api/undo")
        self.assertEqual(self.script.read_text(), SCRIPT)

    def test_a_trimmed_line_keeps_its_trims_and_the_second_piece_is_framed_as_the_first_leaves_it(self):
        self.script.write_text(SCRIPT.replace("ADA[start:1, end:5, follow:centre, zoom:1.2]",
                                              "ADA[start:1, end:5, in:1.5, out:4.5, follow:centre, zoom:1.2, caption:chip]"))
        self.said("/api/split", {"line": FIRST, "at": 3})
        self.assertEqual(self.lines()[FIRST - 1:FIRST + 1],
                         ["ADA[start:1, end:3, in:1.5, follow:centre, zoom:1.2, caption:chip]: Where does the time",
                          "ADA[start:3, end:5, out:4.5, caption:chip]: really go?"])
        frames = [piece["frame"] for piece in self.state()["pieces"][:2]]
        self.assertEqual(frames[0]["boxes"][0][1], frames[1]["boxes"][0][1])

    def test_a_move_is_split_where_it_is_then(self):
        self.script.write_text(SCRIPT.replace("follow:centre, zoom:1.2]", "follow:centre, zoom:1->2, ease:linear]"))
        self.said("/api/split", {"line": FIRST, "at": 3})
        self.assertEqual(self.lines()[FIRST - 1:FIRST + 1],
                         ["ADA[start:1, end:3, follow:centre, zoom:1->1.5, offset:0/0, ease:linear]: Where does the time",
                          "ADA[start:3, end:5, zoom:1.5->2, offset:0/0, ease:linear]: really go?"])

    def test_a_split_that_would_leave_a_piece_no_words_or_no_time_is_refused(self):
        self.heard()
        self.assertIn("inside it", self.refused("/api/split", {"line": FIRST, "at": 1.0}))
        self.assertIn("inside it", self.refused("/api/split", {"line": FIRST, "at": 9}))
        self.assertIn("said after that moment", self.refused("/api/split", {"line": FIRST, "at": 4.9}))
        self.script.write_text(SCRIPT.replace("zoom:1.2]", "zoom:1@0 1.3@2]"))
        self.assertIn("keys at times of their own", self.refused("/api/split", {"line": FIRST, "at": 3}))

    def test_a_piece_is_written_again_after_itself(self):
        told = self.said("/api/duplicate", {"line": FIRST})
        self.assertEqual(told["line"], FIRST + 1)
        self.assertEqual(self.lines()[FIRST - 1], self.lines()[FIRST])
        self.assertEqual([p["line"] for p in told["pieces"]], [FIRST, FIRST + 1, SECOND + 1, THIRD + 1])
        self.assertEqual(self.lines()[FIRST + 1], "[cut]")
        edit.plan(self.script, words=False)

    def test_a_dropped_piece_is_taken_out_for_good_and_the_piece_chosen_is_followed(self):
        self.said("/api/drop", {"line": SECOND})
        told = self.said("/api/forget", {"line": SECOND, "selected": THIRD})
        self.assertEqual(told["line"], THIRD - 1)
        self.assertNotIn("dropped", self.script.read_text())
        self.assertEqual(len(told["pieces"]), 2)
        self.assertIn("not a dropped piece", self.refused("/api/forget", {"line": FIRST}))
        self.said("/api/undo")
        self.assertIn("# dropped: GRACE", self.script.read_text())

    def test_a_piece_is_added_from_a_recording_with_the_words_kept_beside_it(self):
        self.heard()
        told = self.state()
        self.assertEqual(told["sources"], [{"file": 0, "name": "talk.mp4", "shown": "talk.mp4", "words": True}])
        status, answer, _ = self.ask("/api/heard?i=0&a=29.5&b=32")
        self.assertEqual((status, json.loads(answer)), (200, {"known": True, "words": "Then it stopped."}))
        told = self.said("/api/insert", {"after": FIRST, "file": 0, "a": 29.5, "b": 32, "who": "GRACE"})
        self.assertEqual(told["line"], FIRST + 1)
        self.assertEqual(self.lines()[FIRST], "GRACE[start:29.5, end:32, follow:faces, zoom:1, offset:0/0]: Then it stopped.")
        self.assertEqual(self.lines()[FIRST + 1], "[cut]")
        # The piece after it began with what the first line left, and still does.
        self.assertEqual(self.lines()[SECOND], SCRIPT.split("\n")[SECOND - 1])
        made = edit.plan(self.script)
        self.assertEqual([c["line"] for c in made["clips"]], [FIRST, FIRST + 1, SECOND + 1, THIRD + 1])

    def test_a_piece_added_with_no_words_known_has_no_caption_until_it_is_given_words(self):
        told = self.said("/api/insert", {"file": 0, "a": 40, "b": 42.5})
        self.assertEqual(told["line"], THIRD + 1)
        self.assertEqual(self.lines()[THIRD], "ADA[start:40, end:42.5, follow:faces, zoom:1, offset:0/0, caption:off]: …")
        self.said("/api/insert", {"after": THIRD + 1, "file": 0, "a": 50, "b": 52, "words": "  And  that was it. "})
        self.assertEqual(self.lines()[THIRD + 1], "ADA[start:50, end:52]: And that was it.")
        edit.plan(self.script, words=False)

    def test_a_piece_from_another_recording_says_which_on_its_own_line(self):
        self.script.write_text(SCRIPT + "[cut]\n[source intro.mp4]\nGRACE[start:1, end:2]: Hello.\n")
        told = self.state()
        self.assertEqual([one["name"] for one in told["sources"]], ["talk.mp4", "intro.mp4"])
        self.said("/api/insert", {"after": FIRST, "file": 1, "a": 2, "b": 3, "words": "Welcome."})
        self.assertEqual(self.lines()[FIRST], "ADA[start:2, end:3, follow:faces, zoom:1, offset:0/0, source:intro.mp4]: Welcome.")
        self.assertEqual(edit.plan(self.script, words=False)["clips"][1]["source"], "intro.mp4")

    def test_what_cannot_be_added_is_refused(self):
        self.assertIn("no recording", self.refused("/api/insert", {"file": 7, "a": 1, "b": 2}))
        self.assertIn("where it starts and where it ends", self.refused("/api/insert", {"file": 0, "a": 2, "b": 2}))
        self.assertIn("speakers", self.refused("/api/insert", {"file": 0, "a": 1, "b": 2, "who": "NOBODY"}))
        self.assertIn("take no", self.refused("/api/insert", {"file": 0, "a": 1, "b": 2, "words": "a <key zoom:2> b"}))


class WhatALineSays(Worded):
    def test_a_line_is_given_a_caption_style_of_its_own_another_speaker_and_the_rest(self):
        before = self.script.read_text()
        told = self.said("/api/says", {"line": SECOND, "caption": "off"})
        self.assertIn("GRACE[start:10, end:14, caption:off, follow:faces, zoom:1]: Into", self.lines()[SECOND - 1])
        self.assertEqual((self.piece(SECOND, told)["says"], self.piece(SECOND, told)["text"]["captions"]), ({"caption": "off"}, []))
        self.said("/api/says", {"line": SECOND, "caption": None, "who": "ADA"})
        self.assertIn("ADA[start:10, end:14, follow:faces, zoom:1]: Into the {CVSS|C V S S} names, mostly.   # kept", self.lines()[SECOND - 1])
        self.said("/api/says", {"line": SECOND, "fit": "top", "settle": "auto", "grade": "off", "ease": "linear"})
        self.assertIn("ADA[start:10, end:14, grade:off, settle:auto, ease:linear, fit:top, follow:faces, zoom:1]:", self.lines()[SECOND - 1])
        self.assertEqual(self.piece(SECOND)["text"]["says"]["ease"], "linear")
        self.but(before, SECOND)
        edit.plan(self.script, words=False)

    def test_what_a_line_cannot_say_is_refused(self):
        self.assertIn("one of: pop", self.refused("/api/says", {"line": SECOND, "caption": "loud"}))
        self.assertIn("speakers: ADA, GRACE", self.refused("/api/says", {"line": SECOND, "who": "NOBODY"}))
        self.assertIn("says so already", self.refused("/api/says", {"line": SECOND, "who": "GRACE"}))


class TheJoins(Worded):
    def test_the_page_is_told_every_join_there_is_with_the_ways_each_may_go(self):
        from constructive_media.conv.edit import JOINS

        told = self.state()
        self.assertEqual(told["joins"], {kind: list(ways) for kind, ways in JOINS.items()})
        self.assertEqual(told["joins"]["dip"], ["black", "white"])
        self.assertEqual(told["joins"]["cut"], [])
        self.assertFalse(told["take"])

    def test_a_join_is_changed_where_it_is_written_and_what_is_not_said_is_kept(self):
        before = self.script.read_text()
        self.assertEqual(self.piece(THIRD)["join"], {"kind": "dissolve", "line": 13, "for": 0.4})
        told = self.said("/api/join", {"line": THIRD, "kind": "dip", "way": "white", "lead": 0.3})
        self.assertEqual(self.lines()[12], "[join dip:white for:0.4 lead:0.3]")
        self.assertEqual(told["line"], THIRD)
        self.said("/api/join", {"line": THIRD, "for": 0.8})
        self.assertEqual(self.lines()[12], "[join dip:white for:0.8 lead:0.3]")
        self.said("/api/join", {"line": THIRD, "kind": "cut", "settle": True})
        self.assertEqual(self.lines()[12], "[cut settle lead:0.3]")
        self.said("/api/join", {"line": THIRD, "lead": 0, "settle": False, "kind": "whip"})
        self.assertEqual(self.lines()[12], "[join whip:left for:0.5]")
        self.but(before, 13)
        self.assertEqual(edit.plan(self.script, words=False)["clips"][2]["join"], {"kind": "whip", "way": "left", "for": 0.5})

    def test_a_join_is_taken_away_and_written_where_there_was_none(self):
        told = self.said("/api/join", {"line": SECOND, "kind": None})
        self.assertEqual(told["line"], SECOND - 1)
        self.assertNotIn("[cut]", self.script.read_text())
        self.assertIsNone(self.piece(SECOND - 1, told)["join"])
        told = self.said("/api/join", {"line": SECOND - 1, "kind": "dissolve"})
        self.assertEqual((told["line"], self.lines()[SECOND - 2]), (SECOND, "[join dissolve for:0.5]"))
        self.said("/api/undo")
        self.said("/api/undo")
        self.assertEqual(self.script.read_text(), SCRIPT)

    def test_what_a_join_cannot_be_is_refused(self):
        self.assertIn("nothing before it", self.refused("/api/join", {"line": FIRST, "kind": "cut"}))
        self.assertIn("one of: cut", self.refused("/api/join", {"line": THIRD, "kind": "spin"}))
        self.assertIn("a whip goes left, right", self.refused("/api/join", {"line": THIRD, "kind": "whip", "way": "up"}))
        self.assertIn("up to 10", self.refused("/api/join", {"line": THIRD, "for": 30}))
        self.assertIn("so already", self.refused("/api/join", {"line": THIRD, "kind": "dissolve"}))


class TheLook(Worded):
    def test_the_page_is_told_how_the_short_looks(self):
        look = self.state()["look"]
        self.assertEqual({k: look["captions"][k] for k in ("style", "highlight", "font", "upper", "place")},
                         {"style": "pop", "highlight": "#01a1ff", "font": "Example Black", "upper": False, "place": 0.8})
        self.assertEqual((look["aspect"], look["loud"], look["grade"]), ("9:16", -14.0, {}))

    def test_the_captions_are_written_again_where_they_are_and_what_is_not_said_is_kept(self):
        before = self.script.read_text()
        told = self.said("/api/captions", {"style": "card", "accent": "#E4572E", "at": 0.6, "upper": False})
        self.assertEqual(self.lines()[7], '[captions card highlight:#e4572e font:"Example Black" at:0.6 upper:no]')
        self.but(before, 8)
        self.assertEqual({k: told["look"]["captions"][k] for k in ("style", "highlight", "upper", "place")},
                         {"style": "card", "highlight": "#e4572e", "upper": False, "place": 0.6})
        self.said("/api/captions", {"at": None, "upper": None, "size": 96, "shade": 0.4, "colour": "#ffffff", "box": "f4f1ea"})
        self.assertEqual(self.lines()[7], '[captions card highlight:#e4572e font:"Example Black" colour:#ffffff box:#f4f1ea size:96 shade:0.4]')
        self.said("/api/captions", {"font": "Other Sans", "style": "off"})
        self.assertEqual(self.lines()[7], '[captions off highlight:#e4572e font:"Other Sans" colour:#ffffff box:#f4f1ea size:96 shade:0.4]')
        self.assertEqual(edit.plan(self.script, words=False)["captions"]["font"], "Other Sans")

    def test_captions_are_written_before_the_first_line_when_the_script_has_none(self):
        self.script.write_text(SCRIPT.replace('[captions pop highlight:#01a1ff font:"Example Black"]\n', ""))
        told = self.said("/api/captions", {"style": "chip", "selected": SECOND - 1})
        self.assertEqual(self.lines()[8], "[captions chip]")
        self.assertEqual(told["line"], SECOND)
        self.assertEqual(edit.plan(self.script, words=False)["captions"]["style"], "chip")

    def test_what_captions_cannot_be_is_refused(self):
        self.assertIn("six hex digits", self.refused("/api/captions", {"accent": "blue"}))
        self.assertIn("one of: pop", self.refused("/api/captions", {"style": "big"}))
        self.assertIn("0 to 1", self.refused("/api/captions", {"at": 3}))
        self.assertIn("are given", self.refused("/api/captions", {}))
        self.assertIn("so already", self.refused("/api/captions", {"style": "pop"}))

    def test_the_shape_and_the_loudness_are_written_in_the_output(self):
        told = self.said("/api/output", {"aspect": "1:1"})
        self.assertEqual(self.lines()[6], "[output 1:1 size:1080x1080 loud:-14]")
        self.assertEqual((told["aspect"], told["window"]), ("1:1", [1080, 1080]))
        self.said("/api/output", {"loud": -16})
        self.assertEqual(self.lines()[6], "[output 1:1 size:1080x1080 loud:-16]")
        self.assertEqual(self.state()["look"]["loud"], -16.0)
        self.assertIn("one of: 9:16", self.refused("/api/output", {"aspect": "3:2"}))
        self.assertIn("-40 to -5", self.refused("/api/output", {"loud": 0}))
        self.script.write_text(SCRIPT.replace("[output 9:16 size:1080x1920 loud:-14]\n", ""))
        self.said("/api/output", {"aspect": "4:5"})
        self.assertIn("[output 4:5]\nADA[start:1", self.script.read_text())

    def test_the_grade_is_written_and_goes_when_nothing_is_left_of_it(self):
        told = self.said("/api/grade", {"log": True, "saturation": 1.2, "selected": FIRST})
        self.assertEqual((self.lines()[9], told["line"]), ("[grade log saturation:1.2]", FIRST + 1))
        self.assertEqual(told["look"]["grade"], {"log": True, "saturation": 1.2})
        self.said("/api/grade", {"warmth": 0.2, "saturation": 1})
        self.assertEqual(self.lines()[9], "[grade log warmth:0.2]")
        told = self.said("/api/grade", {"log": False, "warmth": 0, "selected": FIRST + 1})
        self.assertEqual((self.script.read_text(), told["line"]), (SCRIPT, FIRST))
        self.assertIn("from 0 to 3", self.refused("/api/grade", {"contrast": 9}))

    def test_a_name_card_is_written_before_its_piece_changed_and_taken_away(self):
        told = self.said("/api/name", {"line": SECOND, "title": "Grace Example", "subtitle": "Guest, Example Labs", "for": 3})
        self.assertEqual((told["line"], self.lines()[SECOND - 1]),
                         (SECOND + 1, '[name "Grace Example" | "Guest, Example Labs" for:3]'))
        self.assertEqual(self.piece(SECOND + 1, told)["name"],
                         {"line": SECOND, "title": "Grace Example", "subtitle": "Guest, Example Labs", "for": 3})
        self.said("/api/name", {"line": SECOND + 1, "title": "Grace O'Example", "subtitle": "", "at": "lower"})
        self.assertEqual(self.lines()[SECOND - 1], '[name "Grace O\'Example" for:3 at:lower]')
        self.assertEqual(edit.plan(self.script, words=False)["names"][0]["title"], "Grace O'Example")
        told = self.said("/api/name", {"line": SECOND + 1, "remove": True})
        self.assertEqual((told["line"], self.script.read_text()), (SECOND, SCRIPT))
        self.assertIn("says a name", self.refused("/api/name", {"line": SECOND, "title": " "}))
        self.assertIn("square brackets", self.refused("/api/name", {"line": SECOND, "title": "A [b]"}))
        self.assertIn("no name card", self.refused("/api/name", {"line": SECOND, "remove": True}))

    def test_a_name_cards_other_options_are_kept(self):
        self.script.write_text(SCRIPT.replace("[cut]\n", '[cut]\n[name Jo Example | Host accent:#2a6fdb font:"Example Black" upper:no]\n'))
        self.said("/api/name", {"line": SECOND + 1, "title": "Jo Sample"})
        self.assertEqual(self.lines()[SECOND - 1], '[name "Jo Sample" | "Host" accent:#2a6fdb font:"Example Black" upper:no]')
        self.assertEqual(edit.plan(self.script, words=False)["names"][0]["font"], "Example Black")


class AsText(Served):
    """The text functions on their own: a line is taken apart as the reader takes it apart."""

    def test_a_lines_words_are_the_readers_words(self):
        for words in ("So I turned it on.", "Our {CVSS|C V S S} score fell {19x|nineteen times}.",
                      "There were 1.5{M|} keys <key zoom:1.3> out {|um} there.", "one <break 0.5> two <name Jo for:2> three",
                      "a <b> c < d", "{whisper: come here} now."):
            item = conv.parse(f"[source a.mp4]\nA[start:1, end:9]: {words}\n")["items"][-1]
            told = cutlines.told(f"A[start:1, end:9]: {words}", item)
            self.assertIsNone(told["why_not"], words)
            self.assertEqual(" ".join(w["said"] for w in told["words"]).split(), cutlines.said_of(item), words)

    def test_a_mark_is_written_again_with_what_it_does_not_know_kept(self):
        self.assertEqual(cutlines.marked("  [captions pop, colour:#ffffff unknown:1]  ", "captions", keys={"colour": None, "at": "0.5"},
                                         bare=["chip"], known=("pop", "chip")), "  [captions chip unknown:1 at:0.5]  ")
        self.assertEqual(cutlines.marked(None, "output", bare=["1:1"], keys={"loud": "-16"}), "[output 1:1 loud:-16]")
        self.assertEqual(cutlines.quoted("Inter Black"), '"Inter Black"')
        self.assertEqual(cutlines.quoted("Inter"), "Inter")
        with self.assertRaises(cutlines.CutError):
            cutlines.quoted("a ] b")


@__import__("unittest").skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "needs ffmpeg, Pillow and numpy")
class KeyedForReal(Served):
    """A key set on the page is what the render shows from that word on."""

    script_text = ("[source talk.mp4]\n[output 9:16 size:180x320]\n[captions off]\n"
                   "A[start:1, end:5, follow:centre]: one two three four\n")

    def setUp(self):
        from constructive_media import ffmpeg

        super().setUp()
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
                   "-f", "lavfi", "-i", "nullsrc=s=640x360:r=24:d=6", "-f", "lavfi", "-i", "sine=f=440:d=6",
                   "-vf", "geq=lum='X/W*255':cb=128:cr='Y/H*255',format=yuv420p",
                   "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10", "-c:a", "aac", "-shortest", self.talk)

    def test_the_render_cuts_to_the_keys_window_as_its_word_is_said(self):
        import numpy as np

        from constructive_media import ffmpeg

        told = self.said("/api/key", {"line": 4, "add": True, "at": 2.0})
        key = told["pieces"][0]["text"]["keys"][0]
        box = [0.6, 0.5, 0.140625, 0.4444]                        # right of the middle, low
        told = self.said("/api/key", {"line": 4, "n": 0, "box": box})
        told = self.said("/api/key", {"line": 4, "n": 0, "ease": "hold"})
        frame = told["pieces"][0]["frame"]
        key = told["pieces"][0]["text"]["keys"][0]
        shown = next(b for t, b in frame["boxes"] if t == key["at"])
        made = edit.render(self.script, self.folder / "made.mp4", settings=self.settings, notes_file=False)

        def left_edge(at):
            raw = ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", str(at), "-i", made["output"], "-frames:v", "1",
                             "-f", "rawvideo", "-pix_fmt", "yuv444p", "-", binary=True).stdout
            return np.frombuffer(raw, dtype=np.uint8).reshape(3, 320, 180).astype(float)[0][:, :3].mean()

        rest = frame["boxes"][0][1]
        self.assertAlmostEqual(left_edge(key["at"] - 0.5), rest[0] * 255, delta=6)       # before the word: as it began
        self.assertAlmostEqual(left_edge(key["at"] + 0.5), shown[0] * 255, delta=6)      # from the word: the key's window
        self.assertGreater(shown[0] - rest[0], 0.1)
