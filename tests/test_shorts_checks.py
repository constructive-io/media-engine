"""`media shorts check` and `media shorts report`: a finished cut looked over by machine, and a run's numbers.

The cuts are made here by ffmpeg from its test sources. No model runs: the face finder and the transcriber are
stand-ins that answer what a test tells them to, and a slot with nothing set is named so it is not looked for.
"""

import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from constructive_media import cli, ffmpeg
from constructive_media.shorts import checks, report, review, run
from constructive_media.transcription import Segment, Word

from .support import make_video, needs_ffmpeg
from .test_shorts_review import job, make_run

SCRIPT = """@characters
ADA: { persona: ada }
---
[source talk.mp4]
[output 16:9 size:160x90 loud:-14]
[captions pop]
[frame follow:centre]
ADA[start:0:01.0, end:0:03.0]: Where does all of the time go?
[cut]
ADA[start:0:04.0, end:0:05.5]: Into the column names, mostly, I would say.
"""


def face(x, y, w, h):
    return SimpleNamespace(x=x, y=y, w=w, h=h, score=0.9)


class Faces:
    """A face finder that answers the same faces for every frame, or each frame's own."""

    name, model = "stand-in", "stand-in"

    def __init__(self, *each):
        self.each, self.asked = list(each), 0

    def find(self, images, confidence=0.6):
        out = []
        for _ in images:
            out.append(self.each[min(self.asked, len(self.each) - 1)])
            self.asked += 1
        return out


class Hears:
    """A transcriber that hears what it is told to; nothing is kept of it."""

    name, model = "stand-in", "stand-in"

    def __init__(self, text):
        self.text, self.asked = text, 0

    def transcribe(self, audio, *, language="en", prompt=None):
        self.asked += 1
        words = self.text.split()
        return [Segment(0.0, len(words) * 0.3, self.text,
                        tuple(Word(k * 0.3, k * 0.3 + 0.25, w) for k, w in enumerate(words)))]


def sound(*parts):
    """Levels every hundredth of a second: (seconds, dB) after (seconds, dB)."""
    return [db for seconds, db in parts for _ in range(round(seconds * 100))]


def nothing_set():
    """No face finder and no transcriber set: neither is looked for on this machine."""
    return mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_ADAPTER_FACES": "none-here",
                                        "CONSTRUCTIVE_MEDIA_ADAPTER_TRANSCRIPTION": "none-here"})


class TheSound(unittest.TestCase):
    def test_silence_is_a_stretch_under_the_floor_long_enough(self):
        heard = sound((2, -20), (3.5, -70), (1, -20), (1, -70), (1, -20))
        self.assertEqual(checks.silences(heard), [(2.0, 5.5)])
        self.assertEqual(checks.silences(heard, 0.5), [(2.0, 5.5), (6.5, 7.5)])

    def test_no_sound_or_none_heard_holds_a_cut_back(self):
        none = checks.sound_findings([], None, -14)
        quiet = checks.sound_findings(sound((5, -80)), None, -14)
        self.assertEqual([(f["check"], f.get("hold")) for f in none + quiet], [("silent", True)] * 2)

    def test_a_hole_and_a_loudness_off_are_findings_and_a_little_off_is_not(self):
        heard = sound((2, -20), (4, -70), (2, -20))
        found = checks.sound_findings(heard, -18.2, -14)
        self.assertEqual([(f["check"], f["at"]) for f in found], [("silent", 2.0), ("loudness", 0.0)])
        self.assertIn("4.2 LU under the -14 asked for", found[1]["why"])
        self.assertFalse(any(f.get("hold") for f in found))
        self.assertEqual(checks.sound_findings(sound((5, -20)), -15.5, -14), [])
        self.assertEqual(checks.sound_findings(sound((5, -20)), None, -14), [])

    def test_speech_right_at_a_cut_point_is_told_from_a_pause_there(self):
        heard = sound((0.1, -60), (2, -20), (0.2, -60), (2, -22))
        self.assertFalse(checks.loud_at(heard, 0.0, after=True))        # starts on a breath
        self.assertTrue(checks.loud_at(heard, 0.5, after=True))
        self.assertTrue(checks.loud_at(heard, 2.1, after=False))         # speech right up to it
        self.assertFalse(checks.loud_at(heard, 2.3, after=False))        # a pause before it
        self.assertFalse(checks.loud_at(sound((3, -80)), 1.0, after=True))


class CutPoints(unittest.TestCase):
    def clips(self):
        return [{"a": 10.0, "b": 12.0, "at": 0.0, "seconds": 2.0, "recording": "talk"},
                {"a": 12.0, "b": 14.0, "at": 2.0, "seconds": 2.0, "recording": "talk"},      # plays through
                {"a": 30.0, "b": 31.0, "at": 4.0, "seconds": 1.0, "recording": "talk"}]

    def test_a_short_cuts_at_its_start_its_end_and_each_jump(self):
        points = checks.cut_points(self.clips())
        self.assertEqual([(p["what"], p["source"], p["at"], p["into"]) for p in points],
                         [("starts", 10.0, 0.0, True), ("cuts away", 14.0, 4.0, False), ("cuts in", 30.0, 4.0, True),
                          ("ends", 31.0, 5.0, False)])

    def test_inside_a_word_is_away_from_both_its_ends(self):
        words = [{"start": 9.7, "end": 10.3, "text": "general,"}, {"start": 10.3, "end": 10.44, "text": "so"}]
        self.assertEqual(checks.inside_word(words, 10.0)["text"], "general,")
        self.assertIsNone(checks.inside_word(words, 10.25))          # the recogniser's slack at a word's end
        self.assertIsNone(checks.inside_word(words, 10.37))          # a word too short to be inside of
        self.assertIsNone(checks.inside_word(words, 11.0))
        # A word heard as two seconds long was timed across a pause: it says nothing of where it was said.
        self.assertIsNone(checks.inside_word([{"start": 9.0, "end": 11.0, "text": "enterprise"}], 10.0))

    def test_mid_word_needs_the_words_and_the_sound_to_agree(self):
        points = checks.cut_points(self.clips())
        words = [{"start": 9.7, "end": 10.3, "text": "general,"}, {"start": 30.6, "end": 31.4, "text": "anyway"}]
        loud = sound((5, -20))
        found, told = checks.mid_word(points, lambda clip: words, loud)
        self.assertEqual(told, 4)
        self.assertEqual([(f["check"], f["at"]) for f in found], [("mid-word", 0.0), ("mid-word", 5.0)])
        self.assertIn('starts inside "general,"', found[0]["why"])
        self.assertIn('ends inside "anyway"', found[1]["why"])
        # The same words over a cut that starts and ends on a pause: the recogniser's times were out.
        paused = sound((0.2, -70), (4.6, -20), (0.2, -70))
        self.assertEqual(checks.mid_word(points, lambda clip: words, paused)[0], [])
        # No words kept: nothing is said of it, and none was told by words.
        self.assertEqual(checks.mid_word(points, lambda clip: None, loud), ([], 0))


class TheFaces(unittest.TestCase):
    def test_a_face_at_the_frames_edge_is_cut_off(self):
        whole, top, small = face(0.3, 0.2, 0.3, 0.3), face(0.4, 0.0, 0.3, 0.2), face(0.0, 0.4, 0.05, 0.06)
        found = checks.face_findings([(1.0, [whole]), (5.0, [top]), (9.0, [whole, small]), (12.0, [face(0.8, 0.3, 0.2, 0.2)])])
        self.assertEqual([(f["check"], f["at"]) for f in found], [("face cut off", 5.0)])
        self.assertIn("top edge in 2 of the 4 frames looked at: 0:05.0, 0:12.0", found[0]["why"])

    def test_a_frame_with_no_face_in_a_cut_of_faces_has_lost_who_it_followed(self):
        whole = face(0.3, 0.2, 0.3, 0.3)
        found = checks.face_findings([(1.0, [whole]), (5.0, []), (9.0, [whole]), (12.0, [whole])])
        self.assertEqual([(f["check"], f["at"]) for f in found], [("no face", 5.0)])
        # A cut that mostly shows no face (slides, a screen) is not a cut that lost one.
        self.assertEqual(checks.face_findings([(1.0, []), (5.0, []), (9.0, [whole])]), [])
        self.assertEqual(checks.face_findings([(1.0, []), (5.0, [])]), [])
        self.assertEqual(checks.face_findings([]), [])

    def test_a_frame_is_looked_at_in_the_middle_of_each_line(self):
        clips = [{"at": 0.0, "seconds": 2.0}, {"at": 2.0, "seconds": 0.2}, {"at": 2.2, "seconds": 4.0}]
        self.assertEqual(checks.frame_times(clips, 6.2), [1.0, 4.2])
        many = [{"at": float(k), "seconds": 1.0} for k in range(30)]
        times = checks.frame_times(many, 30.0)
        self.assertEqual((len(times), times[0], times[-1]), (checks.FRAMES, 0.5, 29.5))
        self.assertEqual(len(checks.frame_times(None, 40.0)), checks.FRAMES)


class TheCaptions(unittest.TestCase):
    def shown(self, text):
        return [(word, k * 0.5) for k, word in enumerate(text.split())]

    def heard(self, text):
        return [{"start": k * 0.5, "end": k * 0.5 + 0.4, "text": word} for k, word in enumerate(text.split())]

    def test_captions_that_are_what_is_heard_are_fine_whatever_the_punctuation(self):
        shown = self.shown("Where does all of the time go? Into the column names, mostly.")
        self.assertEqual(checks.caption_findings(shown, self.heard("where does all of the time go into the column "
                                                                   "names mostly")), [])
        # One word heard another way is not a finding.
        self.assertEqual(checks.caption_findings(shown, self.heard("where does all of the time go into the column "
                                                                   "name mostly")), [])

    def test_captions_of_something_else_are_a_finding_at_the_longest_stretch_that_differs(self):
        shown = self.shown("Where does all of the time go? Into the column names, mostly, I would say.")
        found = checks.caption_findings(shown, self.heard("where does all of the time go and then we went home "
                                                          "for the day"))
        self.assertEqual([(f["check"], f["at"]) for f in found], [("captions", 4.5)])
        self.assertIn("were not heard", found[0]["why"])
        self.assertIn('at 0:04.5 it shows "column names, mostly, I would say."', found[0]["why"])
        self.assertNotIn("hold", found[0])
        other = checks.caption_findings(shown, self.heard("a wholly different thing is said here by someone else"))
        self.assertTrue(other[0]["hold"])                               # another moment's captions: held back
        self.assertTrue(checks.caption_findings(shown, [])[0]["hold"])

    def test_too_few_words_are_not_compared(self):
        self.assertEqual(checks.caption_findings(self.shown("Yes. No. Not at all, no."), self.heard("maybe")), [])


class WhatTheyCost(unittest.TestCase):
    def test_each_kind_of_finding_takes_from_the_score_once(self):
        found = [checks.finding("mid-word", 0, "x"), checks.finding("mid-word", 9, "y"),
                 checks.finding("silent", 0, "z", hold=True)]
        self.assertEqual(checks.penalty(found), (checks.COSTS["mid-word"] + checks.COSTS["silent"],
                                                 ["mid-word x2", "silent"]))
        self.assertEqual(checks.penalty(None), (0, []))
        self.assertTrue(checks.held(found))
        self.assertFalse(checks.held(found[:2]))
        self.assertEqual(checks.lines(found)[1:], ["0:09.0 mid-word: y", "0:00.0 silent: z (held back)"])

    def test_a_runs_score_counts_them_beside_the_engines_warnings(self):
        judged = {"kind": "file", "judge": {"score": 8}, "pick": {"picked_by": "made-up-editor (a text model)"}}
        made = {"seconds": 30, "notes": ["warning: line 3's zoom 1.3 is carried into a new framing"],
                "findings": [checks.finding("face cut off", 4, "a face reaches the frame's top edge")]}
        self.assertEqual(run.score(judged, made), (83 - 8 - 8, ["carried zoom", "face cut off"]))
        self.assertEqual(run.score(judged, {"seconds": 30, "notes": []}), (83, []))


@needs_ffmpeg
class OneCut(unittest.TestCase):
    def cut(self, folder, *, colours=("0x305080", "0x805030"), seconds=2.75, words=None, script=SCRIPT):
        root = Path(folder)
        video = make_video(root / "short.mp4", colours=colours, seconds=seconds)
        (root / "short.conv").write_text(script, encoding="utf-8")
        if words is not None:
            (root / "talk.words.json").write_text(json.dumps({"words": words}), encoding="utf-8")
        return root / "short.conv", video

    def test_a_clean_cut_has_no_finding_and_says_what_no_model_was_set_for(self):
        with tempfile.TemporaryDirectory() as folder, nothing_set():
            script, video = self.cut(folder)
            told = checks.check(script, video)
        self.assertEqual([f["check"] for f in told["findings"]], ["loudness"])      # a bare tone, never made loud
        self.assertEqual(len(told["not_checked"]), 3, told)
        self.assertIn("mid-word: the words of the recording are not kept", told["not_checked"][0])
        self.assertIn("faces: no face finder is set", told["not_checked"][1])
        self.assertIn("captions: the cut could not be heard", told["not_checked"][2])
        self.assertAlmostEqual(told["seconds"], 5.5, delta=0.2)

    def test_stand_in_models_find_a_face_at_the_edge_and_captions_of_something_else(self):
        finder = Faces([face(0.3, 0.0, 0.3, 0.3)])
        hears = Hears("we never said any of this at all today or any other day")
        with tempfile.TemporaryDirectory() as folder, nothing_set():
            script, video = self.cut(folder)
            told = checks.check(script, video, finder=finder, transcriber=hears)
            again = checks.check(script, video, finder=Faces([face(0.3, 0.3, 0.3, 0.3)]),
                                 transcriber=Hears("Where does all of the time go into the column names mostly I "
                                                   "would say"))
            quick = checks.check(script, video, models=False)
            unheard = checks.check(script, video, finder=Faces([]), hear=False)
        kinds = [f["check"] for f in told["findings"]]
        self.assertIn("face cut off", kinds)
        self.assertIn("captions", kinds)
        self.assertEqual(finder.asked, 2)                                # a frame in the middle of each line
        self.assertEqual(hears.asked, 1)
        self.assertTrue(checks.held(told["findings"]))                   # the captions are another moment's
        self.assertEqual([f["check"] for f in again["findings"]], ["loudness"])
        self.assertIn("faces, captions: asked not to use a model", quick["not_checked"])
        self.assertIn("captions: asked not to hear the cut", unheard["not_checked"])

    def test_a_cut_point_inside_a_word_with_sound_there_is_mid_word(self):
        words = [{"start": 0.6, "end": 1.4, "text": "Elsewhere"}, {"start": 1.4, "end": 2.9, "text": "does"},
                 {"start": 5.3, "end": 5.9, "text": "saying"}]
        with tempfile.TemporaryDirectory() as folder, nothing_set():
            script, video = self.cut(folder, words=words)
            told = checks.check(script, video, models=False)
        found = [f for f in told["findings"] if f["check"] == "mid-word"]
        self.assertEqual([f["at"] for f in found], [0.0, 3.5])
        self.assertIn('starts inside "Elsewhere"', found[0]["why"])
        self.assertIn('ends inside "saying"', found[1]["why"])
        self.assertFalse(any("mid-word" in line for line in told["not_checked"]))

    def test_no_sound_and_black_frames_are_found_with_no_script_at_all(self):
        with tempfile.TemporaryDirectory() as folder, nothing_set():
            video = Path(folder) / "reel.mp4"
            ffmpeg.encode("-f", "lavfi", "-i", "color=c=0x305080:s=160x90:r=25:d=1", "-f", "lavfi", "-i",
                          "color=c=black:s=160x90:r=25:d=1", "-filter_complex", "[0:v][1:v]concat=n=2:v=1[v]",
                          "-map", "[v]", "-c:v", "{vcodec}", "-pix_fmt", "yuv420p", video)
            told = checks.check(None, video)
            with self.assertRaises(checks.CheckError):
                checks.check(None, Path(folder) / "not-there.mp4")
        self.assertEqual([(f["check"], f.get("hold", False)) for f in told["findings"]],
                         [("silent", True), ("dark", False)])
        self.assertAlmostEqual(told["findings"][1]["at"], 1.0, delta=0.1)
        self.assertEqual(told["not_checked"], [])

    def test_the_command_prints_each_finding_and_what_was_not_checked(self):
        with tempfile.TemporaryDirectory() as folder, nothing_set():
            script, video = self.cut(folder)
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli.main(["shorts", "check", str(script)]), 0)      # the video beside it
                self.assertEqual(cli.main(["shorts", "check", str(script), str(video), "--no-model", "--json"]), 0)
            (Path(folder) / "alone.conv").write_text(SCRIPT, encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()) as err:
                self.assertNotEqual(cli.main(["shorts", "check", str(Path(folder) / "alone.conv")]), 0)
        said = out.getvalue()
        self.assertIn("short.mp4 (5.5 s): 1 finding", said)
        self.assertIn("0:00.0 loudness:", said)
        self.assertIn("not checked, faces: no face finder is set", said)
        self.assertIn('"not_checked"', said)
        self.assertIn("no video made from it is beside it", err.getvalue())


@needs_ffmpeg
class AsARunMakesIt(unittest.TestCase):
    def plan(self, folder, said=""):
        path = Path(folder) / "plan.toml"
        path.write_text(f"seed = 1\n[run]\nworkers = 1\n{said}\n", encoding="utf-8")
        return SimpleNamespace(path=path, lock=None, local_only=True, camera_sound="refuse")

    def test_a_cut_is_checked_where_it_is_made_and_heard_after_by_the_run(self):
        with tempfile.TemporaryDirectory() as folder, nothing_set():
            root = Path(folder)
            video = make_video(root / "c1.small.mp4", colours=("0x305080", "0x805030"), seconds=2.75)
            (root / "c1.conv").write_text(SCRIPT, encoding="utf-8")
            result = {"conv": str(root / "c1.conv"), "small": str(video)}
            told = checks.for_run(self.plan(folder), {"id": "c1", "kind": "file"}, result)
            self.assertEqual([f["check"] for f in told["findings"]], ["loudness"])
            self.assertEqual(told["shown"][0], ["Where", 0.0])                     # left for the run to hear by
            self.assertFalse(any(line.startswith("captions") for line in told["not_checked"]))
            quick = checks.for_run(self.plan(folder, 'checks = "quick"'), {"id": "c1", "kind": "file"}, result)
            self.assertNotIn("shown", quick)
            self.assertIn("captions: asked not to hear the cut", quick["not_checked"])
            self.assertEqual(checks.for_run(self.plan(folder, 'checks = "off"'), {"id": "c1"}, result), {})
            self.assertEqual(checks.mode(self.plan(folder, 'checks = "sometimes"')), "all")

            # The run hears it: holding its lock, and the findings are added to the cut's.
            held = []

            @contextlib.contextmanager
            def lock():
                held.append("taken")
                yield True
                held.append("freed")

            made = {**result, **told}
            checks.heard_for_run(made, lock, transcriber=Hears("none of these words were ever on the screen at all"))
            self.assertEqual(held, ["taken", "freed"])
            self.assertNotIn("shown", made)
            self.assertEqual([f["check"] for f in made["findings"]], ["loudness", "captions"])
            self.assertEqual(run.score({"kind": "conv"}, {**made, "seconds": 5.5, "notes": []}),
                             (50 - checks.COSTS["captions"] - checks.COSTS["loudness"], ["loudness", "captions"]))

            # A lock not had (the run is stopping) and no transcriber set are said, and nothing fails.
            @contextlib.contextmanager
            def stopping():
                yield False

            unheard = {**result, **told}
            checks.heard_for_run(unheard, stopping, transcriber=Hears("anything"))
            self.assertIn("captions: the cut was not heard (the lock was not had)", unheard["not_checked"])
            unset = {**result, **told}
            checks.heard_for_run(unset, lock)
            self.assertTrue(unset["not_checked"][-1].startswith("captions: the cut could not be heard"))
            nothing = {"small": str(video)}
            checks.heard_for_run(nothing, lock)
            self.assertEqual(nothing, {"small": str(video)})


@needs_ffmpeg
class ARunsCuts(unittest.TestCase):
    def a_run(self, folder):
        """Three cuts with small copies that play: one fine, one with no sound, one never checked by the run."""
        jobs = [job("c00001", "talk", 80), job("c00002", "talk", 60), job("c00003", "panel", 40)]
        jobs[2]["made"]["findings"] = [checks.finding("no face", 3.0, "no face in the frame at 0:03.0")]
        where = make_run(folder, jobs)
        for each in jobs:
            small = where / "cuts" / each["id"] / f"{each['id']}-cut.small.mp4"
            if each["id"] == "c00002":
                ffmpeg.encode("-f", "lavfi", "-i", "color=c=0x305080:s=160x90:r=25:d=2", "-c:v", "{vcodec}",
                              "-pix_fmt", "yuv420p", small)
            else:
                make_video(small, colours=("0x305080",), seconds=2.0)
        return where

    def test_cuts_not_checked_yet_are_checked_and_kept_in_a_file_of_their_own(self):
        with tempfile.TemporaryDirectory() as folder, nothing_set():
            where = self.a_run(folder)
            before = (where / "jobs.json").read_bytes()
            said = []
            told = checks.of_run(where, models=False, say=said.append)
            self.assertEqual((told["cuts"], told["checked"], told["flagged"], told["left"]), (3, 2, 2, 0))
            self.assertEqual((where / "jobs.json").read_bytes(), before)             # the run's files are only read
            kept = checks.kept(where)
            self.assertEqual(sorted(kept), ["c00001", "c00002"])                     # the third was checked by the run
            self.assertEqual([f["check"] for f in kept["c00002"]["findings"]], ["silent"])
            self.assertTrue(any(line.startswith("c00002: 0:00.0 silent") for line in said))
            self.assertEqual(checks.of_run(where, models=False)["checked"], 0)       # nothing left to check
            elsewhere = Path(folder) / "elsewhere" / "found.jsonl"
            again = checks.of_run(where, models=False, again=True, count=1, file=elsewhere)
            self.assertEqual((again["checked"], len(elsewhere.read_text(encoding="utf-8").splitlines())), (1, 1))

            # The review ranks by what was found, shows it, and keeps a cut held back out of the top.
            every = review.cuts(where)
            by_id = {c["id"]: c for c in every}
            self.assertEqual(by_id["c00002"]["score"], 60 - checks.COSTS["silent"])
            self.assertEqual([c["id"] for c in every][-1], "c00002")
            self.assertTrue(by_id["c00002"]["held"])
            self.assertIn("held back", by_id["c00002"]["checks"])
            self.assertTrue(by_id["c00002"]["notes"][0].startswith("0:00.0 silent:"))
            self.assertEqual(by_id["c00003"]["notes"][0], "0:03.0 no face: no face in the frame at 0:03.0")
            shown = review.choose(every, set(), 2, seed=1)
            self.assertNotIn("c00002", [c["id"] for c in shown if c["sample"] == "top"])

    def test_the_commands_check_a_run_and_report_on_it(self):
        with tempfile.TemporaryDirectory() as folder, nothing_set():
            where = self.a_run(folder)
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(cli.main(["shorts", "check", str(where), "--no-model", "--workers", "2"]), 0)
                self.assertEqual(cli.main(["shorts", "report", str(where)]), 0)
        said = out.getvalue()
        self.assertIn("2 cuts checked, 2 with a finding; kept in", said)
        self.assertIn("3 cuts made (3 file), of 4 drawn", said)
        self.assertIn("1 not made: 1 skipped, nothing to pick", said)
        self.assertIn("checks: 3 of 3 cuts checked have a finding", said)
        self.assertIn("1 held back", said)
        self.assertIn("judged: none yet", said)


class Reasons(unittest.TestCase):
    def test_alike_reasons_count_together(self):
        same = {report.reason(why) for why in (
            "model-a:20b answered nothing usable for 12:01.0-13:00.2; nothing model-a:20b chose could be used",
            "model-b answered nothing usable for -1:02.5--0:10.0")}
        self.assertEqual(same, {"the editor answered nothing usable"})
        self.assertEqual(report.reason('model-a:20b\'s "A $5k giveaway" not used: it runs -3 s, under the 20 asked'),
                         "the editor's pick not used: it runs N s, under the N asked")
        self.assertEqual(report.reason("62% the same as c00412"), "N% the same as another cut")
        self.assertEqual(report.reason("the same reel as c00007"), "the same reel as another cut")
        self.assertEqual(report.reason("not there: /somewhere/far/talk.mp4"), "not there")
        self.assertEqual(report.reason(None), "no reason kept")


class Numbers(unittest.TestCase):
    def jobs(self):
        made = []
        for k in range(20):
            each = job(f"c{k:05d}", "talk" if k % 2 else "panel", k * 5, kind="take" if k % 4 == 0 else "file")
            each["made"]["checks"] = ["money"] if k == 3 else []
            each["made"]["findings"] = ([checks.finding("mid-word", 0, "starts inside a word")] if k % 5 == 0 else []) \
                + ([checks.finding("silent", 0, "no sound", hold=True)] if k == 1 else [])
            each["made"]["not_checked"] = ["captions: the cut could not be heard (the `transcription` slot): none set"]
            made.append(each)
        made[19]["made"].pop("findings")                                  # never checked
        others = [{"id": f"c9{k:04d}", "status": "skipped", "why": f"model-a answered nothing usable for 1:0{k}.0-2:00.0"}
                  for k in range(5)]
        others += [{"id": "c95000", "status": "duplicate", "why": "70% the same as c00001"},
                   {"id": "c95001", "status": "failed", "error": "ffmpeg failed: no such file"},
                   {"id": "c95002", "status": "picked"}]
        return made + others

    def said(self):
        def verdict(ident, answer, reason=None):
            return {"type": "cut", "cut": ident, "verdict": answer, "reason": reason}
        return [verdict("c00000", "kill", "cut mid-word"), verdict("c00005", "kill"), verdict("c00010", "keep"),
                verdict("c00018", "keep"), verdict("c00017", "kill", "cut mid-word"), verdict("c00016", "maybe"),
                verdict("c00018", "kill"), verdict("c00018", "keep"),          # answered again: the last counts
                verdict("c00019", "keep")]                                      # never checked: not in the agreement

    def test_what_was_made_and_not_and_what_the_checks_found(self):
        told = report.of(self.jobs(), {"spent_s": 7200})
        self.assertEqual((told["jobs"], told["made"], told["an_hour"]), (28, 20, 10.0))
        self.assertEqual(told["by_kind"], {"file": 15, "take": 5})
        self.assertEqual(told["not_made"][0], {"status": "skipped", "why": "the editor answered nothing usable", "jobs": 5})
        self.assertEqual({(r["status"], r["jobs"]) for r in told["not_made"][1:]}, {("duplicate", 1), ("failed", 1)})
        # A job the run kept a reason with is counted by it, whatever else its line says.
        kept = [{"id": f"c{k}", "status": "skipped", "why": f"not asked: {k}.5 s to cut from in 2 sentences",
                 "reason": "too little left to ask about"} for k in range(3)]
        self.assertEqual(report.of(kept)["not_made"],
                         [{"status": "skipped", "why": "too little left to ask about", "jobs": 3}])
        found = told["checks"]
        self.assertEqual((found["checked"], found["flagged"], found["held"]), (19, 5, 1))
        self.assertEqual(found["by_kind"], {"silent": 1, "mid-word": 4})
        self.assertEqual(found["engine"], {"money": 1})
        self.assertEqual(found["not_checked"], [{"check": "captions", "cuts": 19,
                                                 "why": "the cut could not be heard"}])
        spread = told["scores"]
        self.assertEqual((spread["lowest"], spread["middle"], spread["highest"]), (0, 47.5, 95))
        self.assertEqual((spread["at_least_70"], spread["at_least_80"]), (6, 4))
        self.assertEqual(sum(spread["by_tens"].values()), 20)
        self.assertEqual(told["verdicts"]["judged"], 0)

    def test_answers_give_the_rates_and_how_the_checks_agree(self):
        told = report.of(self.jobs(), {}, said=self.said(), top=5)
        said = told["verdicts"]
        self.assertEqual((said["judged"], said["keep"], said["maybe"], said["kill"]), (7, 3, 1, 3))
        self.assertEqual(said["top"], {"of": 5, "judged": 4, "keep_rate": 0.5})    # c00019, 18, 17 and 16
        agreed = told["agreement"]
        self.assertEqual(agreed["judged_and_checked"], 6)
        self.assertEqual(agreed["flagged"], {"judged": 3, "keep_rate": 0.333})     # c00000, c00005, c00010
        self.assertEqual(agreed["clean"], {"judged": 3, "keep_rate": 0.333})
        self.assertEqual(agreed["checks"], [{"check": "mid-word", "flagged": 3, "kept": 1, "not_kept": 2,
                                             "not_kept_rate": 0.667, "not_kept_rate_without": 0.667}])
        self.assertEqual(agreed["reasons"], [{"reason": "cut mid-word", "given": 2, "flagged": 1, "missed": 1}])

    def test_the_lines_are_few_and_say_each_number(self):
        lines = report.lines(report.of(self.jobs(), {"spent_s": 7200}, said=self.said()))
        text = "\n".join(lines)
        self.assertIn("20 cuts made (15 file, 5 take) in 2 h, 10 an hour, of 28 drawn", lines[0])
        self.assertIn("7 not made: 5 skipped, the editor answered nothing usable", lines[1])
        self.assertIn("checks: 5 of 19 cuts checked have a finding (1 silent, 4 mid-word); 1 held back", text)
        self.assertIn("warned of when made: 1 money", text)
        self.assertIn("not checked, captions: 19 cuts, the cut could not be heard", text)
        self.assertIn("scores: 0 to 95", text)
        self.assertIn("judged: 7 cuts, 43% kept, 43% killed", text)
        self.assertIn("mid-word: 2 of 3 flagged were not kept (67%; 67% of those without it)", text)
        self.assertIn('"cut mid-word" said of 2: the checks had flagged 1, missed 1', text)
        self.assertLessEqual(len(lines), 12)
        none = report.lines(report.of([], {}))
        self.assertEqual(none, ["0 cuts made, of 0 drawn"])

    def test_cuts_checked_after_the_run_count_by_what_was_found_then(self):
        jobs = [job("c00001", "talk", 80), job("c00002", "talk", 70)]
        later = {"c00001": {"cut": "c00001", "findings": [checks.finding("captions", 2, "x", hold=True)],
                            "not_checked": []}}
        told = report.of(jobs, {}, later=later)
        self.assertEqual(told["checks"]["by_kind"], {"captions": 1})
        self.assertEqual((told["checks"]["checked"], told["checks"]["held"]), (1, 1))
        self.assertEqual(told["scores"]["lowest"], 80 - checks.COSTS["captions"])
        # Checked again after the run had checked it: the later findings stand in for the run's.
        jobs[1]["made"]["findings"] = [checks.finding("mid-word", 0, "y")]
        clean = {"c00002": {"cut": "c00002", "findings": [], "not_checked": []}}
        self.assertEqual(checks.score_of(jobs[1], clean), 70 + checks.COSTS["mid-word"])
        self.assertEqual(checks.score_of(jobs[1], {}), 70)

    def test_a_runs_page_has_them_as_a_section(self):
        md, page = report.section(self.jobs(), {"spent_s": 3600})
        self.assertEqual(md[0], "## Numbers")
        self.assertIn("<h2>Numbers</h2><ul><li class=meta>20 cuts made", page)
        self.assertEqual(report.section([{"status": "done", "made": "not a cut"}], None), (["## Numbers", "",
                         "- 0 cuts made, of 1 drawn", ""], "<h2>Numbers</h2><ul><li class=meta>0 cuts made, of 1 "
                         "drawn</li></ul>"))

    def test_a_folder_that_is_no_run_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(review.ReviewError):
                report.numbers(folder)


if __name__ == "__main__":
    unittest.main()
