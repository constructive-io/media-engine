"""Ums taken out of a short as it is made: the lines cut into pieces where something is taken out, the words, keys
and marks of each line going with their piece, the captions following, the script unchanged.

What is taken out is given by a stand-in for `fillers.pipeline.holes`, so nothing is listened to here.
"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import importlib.util

from .support import HAVE_FFMPEG

HAVE_NUMPY = importlib.util.find_spec("numpy") is not None
from .test_shorts_edit import HEAD, write, make_room


def clip(a, b, words, **more):
    """A line as `edit.plan` lays it out before it is placed: its words timed a second apart from `a`."""
    timed = [(a + k + 0.1, a + k + 0.6) for k in range(len(words))]
    return {"line": more.pop("line", 3), "who": "A", "recording": Path("talk.mp4"), "a": a, "b": b, "start": a,
            "end": b, "said_b": b, "words": list(words), "timed": timed, "keys": [], "inline": [], "overlays": [],
            "names": [], "join": {"kind": "cut"}, **more}


class Pieces(unittest.TestCase):
    def test_a_line_is_cut_where_something_is_taken_out_and_its_words_go_with_their_piece(self):
        from constructive_media.shorts.fillers import pieces

        line = clip(10.0, 15.0, ["so", "um", "the", "point", "is"],
                    keys=[{"property": "zoom", "value": 1.4, "at": {"word": 3}, "ease": "hold"},
                          {"property": "zoom", "value": 1.0, "at": {"seconds": 1.5}, "ease": "hold"},
                          {"property": "zoom", "value": 1.2, "at": {"end": True}, "ease": "linear"}],
                    inline=[(2, {"zoom": 2})], names=[(1, {"title": "Jo Example"})])
        made = pieces(line, [{"start": 11.05, "end": 11.7, "crossfade": 0.03}])
        self.assertEqual([(p["a"], p["b"]) for p in made], [(10.0, 11.05), (11.7, 15.0)])
        self.assertEqual([p["words"] for p in made], [["so"], ["the", "point", "is"]])   # the um is not shown
        self.assertEqual(made[1]["join"], {"kind": "cut", "crossfade": 0.03, "fillers": True})
        self.assertEqual(made[0]["join"], {"kind": "cut"})
        self.assertEqual(made[1]["timed"][0], (12.1, 12.6))
        # A key at a word goes with the piece that word is in, at its place there; one at seconds into the line
        # that fell in what was taken out goes at the start of the piece after it; one at the end, at the last.
        self.assertEqual([k["at"] for k in made[1]["keys"]], [{"word": 1}, {"seconds": 0.0}, {"end": True}])
        self.assertEqual(made[0]["keys"], [])
        self.assertEqual(made[1]["inline"], [(0, {"zoom": 2})])
        # A name card at the um, which is gone, shows from the next word kept.
        self.assertEqual(made[1]["names"], [(0, {"title": "Jo Example"})])

    def test_what_is_shown_follows_the_words_it_stands_for(self):
        from constructive_media.shorts.fillers import pieces

        line = clip(0.0, 4.0, ["we", "um", "grew", "fast"],
                    shown=[("We", (0, 1), ""), ("um", (1, 2), ""), ("grew", (2, 3), ""), ("10x", (3, 4), "x"),
                           ("!", None, "!")])
        made = pieces(line, [{"start": 1.0, "end": 1.8, "crossfade": 0.02}])
        self.assertEqual(made[0]["shown"], [("We", (0, 1), "")])
        self.assertEqual(made[1]["shown"], [("grew", (0, 1), ""), ("10x", (1, 2), "x"), ("!", None, "!")])

    def test_nothing_taken_leaves_the_line_and_a_sliver_left_is_taken_too(self):
        from constructive_media.shorts.fillers import pieces

        line = clip(0.0, 3.0, ["one", "two", "three"])
        self.assertEqual(pieces(line, []), [line])
        self.assertEqual(pieces(line, [{"start": 5.0, "end": 6.0}]), [line])
        made = pieces(line, [{"start": 0.0, "end": 0.95}, {"start": 2.97, "end": 3.4}])
        self.assertEqual([(p["a"], p["b"]) for p in made], [(0.95, 2.97)])
        self.assertEqual(made[0]["words"], ["two", "three"])
        self.assertEqual(pieces(line, [{"start": -1.0, "end": 4.0}]), [])

    def test_a_word_mostly_kept_is_still_shown(self):
        from constructive_media.shorts.fillers import pieces

        line = clip(0.0, 3.0, ["right", "so"])
        # The words heard said "right" ran on to 0.6 s; what was taken out starts at 0.5 s: it is still said.
        made = pieces(line, [{"start": 0.5, "end": 1.05}])
        self.assertEqual([p["words"] for p in made], [["right"], ["so"]])


class TakeOut(unittest.TestCase):
    def test_lines_that_run_on_are_heard_as_one_stretch_and_a_hole_across_them_trims_both(self):
        from constructive_media.shorts.fillers import take_out

        asked = []

        def holes(file, start, end):
            asked.append((file.name, start, end))
            return [{"start": 3.8, "end": 4.4, "crossfade": 0.02, "what": ["filler 'um'"]}]

        clips = [clip(0.0, 4.0, ["one", "two", "three"], line=3),
                 clip(4.0, 8.0, ["four", "five"], line=4),
                 clip(20.0, 22.0, ["six"], line=6, join={"kind": "dissolve", "for": 0.5})]
        made, moved, taken = take_out(clips, holes, aspect="4:5")
        self.assertEqual(asked, [("talk.mp4", 0.0, 8.0), ("talk.mp4", 20.0, 22.0)])
        self.assertEqual([(c["line"], c["a"], c["b"]) for c in made], [(3, 0.0, 3.8), (4, 4.4, 8.0), (6, 20.0, 22.0)])
        self.assertTrue(made[1]["join"]["fillers"])
        self.assertEqual(made[2]["join"], {"kind": "dissolve", "for": 0.5})
        self.assertEqual(len(taken), 1)
        self.assertEqual((taken[0]["line"], taken[0]["what"]), (3, ["filler 'um'"]))
        self.assertEqual([moved(k) for k in range(4)], [0, 1, 2, 3])
        self.assertFalse(any(c.get("punch") for c in made))                  # not 9:16: a plain cut

    def test_a_line_heard_through_a_file_of_its_own_is_not_listened_to(self):
        from constructive_media.shorts.fillers import runs

        clips = [clip(0.0, 4.0, ["a"]), clip(4.0, 8.0, ["b"], dubbed={"file": Path("voice.wav")}),
                 clip(8.0, 9.0, ["c"])]
        self.assertEqual(runs(clips), [[0], [2]])

    def test_in_a_tall_short_a_jump_is_hidden_as_a_change_of_framing_held_long_enough(self):
        from constructive_media.shorts.fillers import PUNCH, take_out

        line = clip(0.0, 12.0, ["w"] * 12)
        cut = [{"start": t, "end": t + 0.3, "crossfade": 0.02} for t in (2.0, 3.5, 8.0)]
        made, _, _ = take_out([line], lambda f, a, b: cut, aspect="9:16")
        self.assertEqual(len(made), 4)
        # In at the first jump, held through one that comes too soon, out at the next.
        self.assertEqual([c.get("punch") for c in made], [None, PUNCH, PUNCH, None])

    def test_a_punch_in_is_held_across_lines_that_run_on_and_ends_at_a_cut(self):
        from constructive_media.shorts.fillers import PUNCH, take_out

        clips = [clip(0.0, 4.0, ["w"] * 4, line=3), clip(4.0, 9.0, ["w"] * 5, line=4),
                 clip(30.0, 34.0, ["w"] * 4, line=6, join={"kind": "cut", "written": True})]
        made, _, _ = take_out(clips, lambda f, a, b: [{"start": 2.0, "end": 2.4}, {"start": 31.0, "end": 31.3}]
                              if a < 5 or a > 29 else [], aspect="9:16")
        self.assertEqual([(c["line"], c.get("punch")) for c in made],
                         [(3, None), (3, PUNCH), (4, PUNCH), (6, None), (6, None)])


class Planned(unittest.TestCase):
    def plan(self, body, holes, head=HEAD):
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            return edit.plan(write(folder, body, head), fillers=holes)

    def test_the_script_is_cut_round_what_is_taken_out_and_its_marks_keep_their_place(self):
        made = self.plan("[output 9:16]\nA[start:10, end:14]: one two three four\n"
                         "[name Jo Example | Host]\n[cut]\nB[start:20, end:22]: five six\n",
                         lambda file, a, b: [{"start": 11.0, "end": 11.5, "crossfade": 0.03}] if a < 11 else [])
        clips = made["clips"]
        self.assertEqual([(c["a"], c["b"]) for c in clips], [(10, 11.0), (11.5, 14), (20, 22)])
        self.assertEqual(made["seconds"], 5.5)
        self.assertEqual(made["names"][0]["from"], clips[2]["at"])          # still shown from B's line
        self.assertEqual(clips[1]["sound"]["fade_in"], 0.03)                 # crossfaded as the fillers' cut says
        self.assertEqual(len(made["fillers"]), 1)
        self.assertIn("fillers: 1 taken out", made["notes"][-1])
        from constructive_media.shorts.edit import caption_pieces

        shown = caption_pieces(made)
        self.assertTrue(all(b <= clips[1]["at"] + 1e-6 or a >= clips[1]["at"] - 1e-6 for a, b, _ in shown), shown)

    def test_what_a_render_took_out_lays_the_short_out_again_as_it_was_made(self):
        from constructive_media.shorts import checks, edit

        body = "[output 9:16]\nA[start:10, end:14]: one two three four\n[cut]\nB[start:20, end:22]: five six\n"
        with tempfile.TemporaryDirectory() as folder:
            script = write(folder, body)
            heard = edit.plan(script, fillers=lambda file, a, b: [{"start": 11.0, "end": 11.5, "crossfade": 0.03,
                                                                    "what": ["filler 'um'"]}] if a < 11 else [])
            again = edit.plan(script, fillers=heard["fillers"])
            (Path(folder) / "result.json").write_text('{"fillers": {"taken": %s}}' % __import__("json").dumps(
                heard["fillers"]))
            beside = checks.taken_beside(script)
        self.assertEqual([(c["a"], c["b"], c["at"], c.get("punch")) for c in heard["clips"]],
                         [(c["a"], c["b"], c["at"], c.get("punch")) for c in again["clips"]])
        self.assertEqual(beside, heard["fillers"])

    def test_with_nothing_taken_out_the_plan_is_as_without(self):
        from constructive_media.shorts import edit

        body = "A[start:10, end:14]: one two three four\n[cut]\nB[start:20, end:22]: five six\n"
        with tempfile.TemporaryDirectory() as folder:
            plain = edit.plan(write(folder, body))
            heard = edit.plan(write(folder, body), fillers=lambda file, a, b: [])
        self.assertEqual([(c["a"], c["b"], c["at"]) for c in plain["clips"]],
                         [(c["a"], c["b"], c["at"]) for c in heard["clips"]])
        self.assertEqual(heard["fillers"], [])


class Levels(unittest.TestCase):
    def test_a_level_is_checked_and_words_to_remove_need_one(self):
        from constructive_media.shorts import edit

        self.assertIsNone(edit._filler_holes(None, (), None, [], None))
        self.assertIsNone(edit._filler_holes("off", (), None, [], None))
        with self.assertRaisesRegex(edit.EditError, "not a level"):
            edit._filler_holes("loud", (), None, [], None)
        with self.assertRaisesRegex(edit.EditError, "give a level"):
            edit._filler_holes(None, ("basically",), None, [], None)

    @unittest.skipUnless(HAVE_NUMPY, "needs numpy")
    def test_fillers_that_cannot_be_listened_for_are_left_in_and_said_once(self):
        from constructive_media.shorts import edit

        notes = []
        holes = edit._filler_holes("standard", ("you know",), None, notes, None)
        with mock.patch("constructive_media.fillers.pipeline.holes", side_effect=RuntimeError("no acoustic model")):
            self.assertEqual(holes(Path("talk.mp4"), 0.0, 4.0), [])
            self.assertEqual(holes(Path("talk.mp4"), 5.0, 9.0), [])
        self.assertEqual(len(notes), 1)
        self.assertIn("no acoustic model", notes[0])
        notes.clear()
        holes = edit._filler_holes("standard", (), None, notes, None)
        with mock.patch("constructive_media.fillers.pipeline.holes", side_effect=SystemExit("no whisper.cpp model")):
            self.assertEqual(holes(Path("talk.mp4"), 0.0, 4.0), [])
        self.assertIn("no whisper.cpp model", notes[0])


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "needs ffmpeg and numpy")
class Made(unittest.TestCase):
    def test_a_short_is_made_without_what_was_taken_out_and_says_so(self):
        import numpy as np

        from constructive_media import ffmpeg
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            make_room(root / "talk.mp4")
            # The room's tone is 440 Hz to 5 s, 880 Hz after: take out 4.5 to 5.5 s, and 4.4 s in, the next is high.
            with mock.patch("constructive_media.fillers.pipeline.holes",
                            lambda file, a, b, work, **how: [{"start": 4.5, "end": 5.5, "crossfade": 0.02,
                                                              "what": ["filler 'uh'"]}]):
                told = edit.render(write(root, "[output 9:16 size:180x320]\n[captions off]\n"
                                               "A[start:3, end:8]: one two three\n"),
                                   root / "short.mp4", fillers="standard")
            self.assertAlmostEqual(told["seconds"], 4.0, places=2)
            self.assertEqual(told["fillers"]["level"], "standard")
            self.assertEqual(told["fillers"]["punched"], 1)
            self.assertEqual(len(told["fillers"]["taken"]), 1)
            self.assertIn("A[start:3, end:8]", (root / "short.conv").read_text())     # the script as it was
            pcm = np.frombuffer(ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-i", told["output"], "-ac", "1", "-ar",
                                           "16000", "-f", "f32le", "-", binary=True).stdout, dtype=np.float32)

            def pitch(at):
                piece = pcm[int(at * 16000):int((at + 0.15) * 16000)]
                return np.sum(np.abs(np.diff(np.sign(piece))) > 0) / 2 / 0.15

            self.assertAlmostEqual(pitch(1.2), 440, delta=40)
            self.assertAlmostEqual(pitch(1.7), 880, delta=60)


class Scored(unittest.TestCase):
    def test_a_stretch_thick_with_fillers_scores_lower(self):
        from constructive_media.shorts import score

        clean = [{"who": "A", "start": 0.0, "end": 10.0,
                  "text": "The first version shipped in a week and nobody used it at all."}]
        halting = [{"who": "A", "start": 0.0, "end": 10.0,
                    "text": "The, um, first version, uh, shipped in, um, a week and uh nobody used it."}]
        plain, _ = score(clean, aim=10)
        filled, why = score(halting, aim=10)
        self.assertLess(filled, plain - 1.0)
        self.assertIn("4 fillers (um, uh)", why)


class Verbatim(unittest.TestCase):
    def test_word_for_word_shows_the_sentence_of_fillers_first_and_is_heard_apart(self):
        from constructive_media.transcription import whispercpp

        self.assertIsNone(whispercpp.what_is_shown(None))
        self.assertEqual(whispercpp.what_is_shown("Example Labs"), "Glossary: Example Labs.")
        said = whispercpp.what_is_shown("Example Labs", verbatim=True)
        self.assertTrue(said.startswith(whispercpp.VERBATIM) and said.endswith("Glossary: Example Labs."))
        plain = whispercpp.WhisperCpp(model="large-v3-turbo")
        self.assertEqual(plain.heard_with, {"speech_only": True})            # hearings kept before still found
        self.assertEqual(whispercpp.WhisperCpp(model="large-v3-turbo", verbatim=True).heard_with,
                         {"speech_only": True, "verbatim": True})

    def test_the_sentence_of_fillers_read_back_is_not_kept(self):
        from constructive_media.conv.written import _echoes_fillers

        self.assertTrue(_echoes_fillers("Um, so, uh, I was like, you know, uh, we started."))
        self.assertFalse(_echoes_fillers("Um, so, we started the company in a garage."))
        self.assertFalse(_echoes_fillers("Um, okay."))


if __name__ == "__main__":
    unittest.main()
