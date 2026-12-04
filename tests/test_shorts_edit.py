"""A short as a script: what a script asks for, worked out, and shorts made from scripts and measured.

The recording the shorts are made from says where in it you are: its brightness runs from black at the left
to white at the right, its colour turns from green to purple at 5 s, and its tone goes from 440 Hz to 880 Hz
at 5 s. So a frame of a short says where its window was, and how wide; and its sound says when it was cut.
"""

import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from .support import HAVE_FFMPEG

HAVE_PIL = importlib.util.find_spec("PIL") is not None
HAVE_NUMPY = importlib.util.find_spec("numpy") is not None

HEAD = "@characters\nA: { persona: a }\nB: { persona: b }\n---\n[source talk.mp4]\n"


def write(folder, body, head=HEAD):
    script = Path(folder) / "short.conv"
    script.write_text(head + body, encoding="utf-8")
    return script


class Plans(unittest.TestCase):
    def plan(self, body, head=HEAD):
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            return edit.plan(write(folder, body, head))

    def test_lines_play_in_the_order_written_trimmed_and_short_pauses_kept(self):
        made = self.plan("A[start:10, end:14, in:11]: one two three\n"
                         "B[start:14.5, end:16]: four five\n"
                         "A[start:2, end:4, out:3.5]: six seven\n")
        clips = made["clips"]
        self.assertEqual([(c["a"], c["b"]) for c in clips], [(11, 14.5), (14.5, 16), (2, 3.5)])  # a pause played
        self.assertEqual([c["at"] for c in clips], [0.0, 3.5, 5.0])
        self.assertEqual(made["seconds"], 6.5)
        self.assertEqual((made["aspect"], made["loud"], made["captions"]["style"]), ("9:16", -14.0, "pop"))

    def test_leads_and_trails_never_cross(self):
        made = self.plan("A[start:0, end:1]: one\n[cut trail:0.75]\nB[start:10, end:11]: two\n"
                         "[cut lead:0.75]\nA[start:20, end:21]: three\n")
        sounds = [c["sound"] for c in made["clips"]]
        self.assertTrue(all(s["seconds"] > 0 for s in sounds), sounds)
        self.assertTrue(all(a["at"] <= b["at"] for a, b in zip(sounds, sounds[1:])), sounds)

    def test_sound_keeps_with_its_picture_when_a_lead_reaches_before_the_recording(self):
        made = self.plan("A[start:10, end:12]: one\n[cut lead:0.4]\nB[start:0, end:2]: two\n")
        sound = made["clips"][1]["sound"]
        self.assertEqual(sound["from"], 0.0)
        self.assertAlmostEqual(sound["at"], 2.0, places=2)            # the picture's own start: none to lead with

    def test_ordered_edit_points_are_left_where_they_are(self):
        made = self.plan("A[start:0, end:0.01]: a\n[cut]\nB[start:10, end:10.01]: b\n[cut]\nA[start:20, end:21]: c\n")
        third = made["clips"][2]
        self.assertAlmostEqual(third["sound"]["from"] - 20, third["sound"]["at"] - third["at"], places=3)
        self.assertLess(third["sound"]["from"], 20.0)

    def test_expressions_stay_shallow_however_many_steps(self):
        from constructive_media.shorts import edit

        made = edit.steps([(n * 0.25, n % 7 / 10) for n in range(400)], "t", 0.5)
        depth = most = 0
        for ch in made:
            depth += ch == "("
            depth -= ch == ")"
            most = max(most, depth)
        self.assertLess(most, 40)
        keys = [{"property": "zoom", "value": 1 + n % 5 / 10, "at": n * 0.1, "ease": "linear"} for n in range(300)]
        self.assertLess(edit.expression(keys, "zoom", 0.0, 30.0, "t").count("if("), 300)

    def test_a_pause_plays_unless_it_is_cut(self):
        made = self.plan("A[start:10, end:14]: one\nB[start:17, end:21]: two\n[cut]\nA[start:23, end:25]: three\n")
        self.assertEqual([(c["a"], c["b"]) for c in made["clips"]], [(10, 17), (17, 21), (23, 25)])
        self.assertEqual(made["seconds"], 13.0)
        self.assertEqual([c["join"] for c in made["clips"][1:]], [{"kind": "cut"}, {"kind": "cut"}])

    def test_a_transition_overlaps_two_pictures_and_a_j_cut_moves_the_sound(self):
        made = self.plan("A[start:10, end:14]: one\n[join dissolve for:0.5]\nB[start:20, end:24]: two\n"
                         "[cut lead:0.4]\nA[start:30, end:33]: three\n")
        a, b, c = made["clips"]
        self.assertEqual((b["at"], b["overlap"]), (3.5, 0.5))           # the dissolve starts 0.5 s early
        self.assertEqual(c["at"], 7.5)
        self.assertAlmostEqual(a["sound"]["at"] + a["sound"]["seconds"], 3.75 + 0.25, places=3)
        self.assertAlmostEqual(c["sound"]["at"], 7.5 - 0.4 - 0.04, places=3)    # heard 0.4 s before it is seen
        self.assertAlmostEqual(c["sound"]["from"], 30 - 0.44, places=3)
        self.assertEqual(made["seconds"], 10.5)

    def test_keys_on_one_timeline_from_lines_words_and_frames(self):
        from constructive_media.shorts import edit

        keys = self.plan("[frame 9:16 centre zoom:1->1.4]\nA[start:0, end:4]: aa\nB[start:10, end:14]: bb\n")["keys"]
        zooms = [(k["at"], k["value"], k["ease"]) for k in keys if k["property"] == "zoom"]
        self.assertEqual(zooms, [(0.0, 1, "hold"), (8.0, 1.4, "in-out")])          # a frame moves until the end
        self.assertAlmostEqual(edit.value_at(keys, "zoom", 4.0), 1.2, places=6)
        self.assertEqual(edit.value_at(keys, "follow", 1.0), "centre")
        # Words take the line's time by their letters: "one " is 4 of the 19 letters of four seconds.
        keys = self.plan("B[start:10, end:14, offset:-0.5/0->0.5/0]: one <key zoom:2> two <frame zoom:3> three "
                         "four\n")["keys"]
        zooms = [(k["at"], k["value"], k["ease"]) for k in keys if k["property"] == "zoom"]
        self.assertEqual(zooms, [(round(4 * 4 / 19, 4), 2, "in-out"), (round(4 * 8 / 19, 4), 3, "hold")])
        self.assertAlmostEqual(edit.value_at(keys, "x", 2.0), 0.0, places=6)        # half way through the pan
        self.assertAlmostEqual(edit.value_at(keys, "zoom", 1.0), 2.0)               # eased to by "two", held
        self.assertAlmostEqual(edit.value_at(keys, "zoom", 1.8), 3.0)               # punched in at "three"

    def test_a_first_key_later_than_the_start_is_eased_to_and_a_value_holds_across_lines(self):
        from constructive_media.shorts import edit

        made = self.plan("A[start:0, end:4, zoom:2@2, ease:linear]: one\nB[start:10, end:12]: two\n")
        self.assertAlmostEqual(edit.value_at(made["keys"], "zoom", 1.0), 1.5)
        self.assertAlmostEqual(edit.value_at(made["keys"], "zoom", 5.0), 2.0)       # held into the next line

    def test_a_zoom_carried_into_a_new_framing_is_warned_of_once(self):
        from constructive_media.shorts import edit

        made = self.plan("A[start:90, end:101, follow:centre, zoom:2, offset:0.2/0.6]: one two\n[cut]\n"
                         "B[start:514, end:518, follow:fit]: three four\n[cut]\n"
                         "B[start:871, end:881, follow:centre, zoom:2, offset:0.2/0.6]: five six\n[cut]\n"
                         "B[start:1508, end:1519, follow:faces]: seven eight\nB[start:1519, end:1525]: nine\n")
        warned = edit.carried(made)
        self.assertEqual(len(warned), 1, warned)                   # a line shown whole is not warned of; nor twice
        self.assertIn("line 12 (B) keeps zoom 2 and offset 0.2/0.6 from line 10", warned[0])
        self.assertIn("it follows faces, where the key was written it followed centre", warned[0])
        self.assertIn("write zoom:1 and offset:0/0 on it", warned[0])

    def test_a_zoom_held_through_one_shot_or_written_anew_is_not_warned_of(self):
        from constructive_media.shorts import edit

        # Played through from one line to the next, following the same: one camera move, as meant.
        self.assertEqual(edit.carried(self.plan("A[start:0, end:4, follow:centre, zoom:2]: one\n"
                                                "B[start:4, end:8]: two\n")), [])
        # Written again on the line, or by a [frame] mark just before it.
        self.assertEqual(edit.carried(self.plan("A[start:0, end:4, follow:centre, zoom:2]: one\n[cut]\n"
                                                "B[start:30, end:34, follow:faces, zoom:1.1]: two\n")), [])
        self.assertEqual(edit.carried(self.plan("A[start:0, end:4, follow:centre, zoom:2]: one\n"
                                                "[frame follow:faces zoom:1]\nB[start:30, end:34]: two\n")), [])
        # A small zoom is not worth a warning.
        self.assertEqual(edit.carried(self.plan("A[start:0, end:4, follow:centre, zoom:1.1]: one\n[cut]\n"
                                                "B[start:30, end:34, follow:faces]: two\n")), [])

    def test_a_cut_to_another_moment_under_a_held_offset_is_warned_of(self):
        from constructive_media.shorts import edit

        warned = edit.carried(self.plan("[frame follow:centre]\nA[start:0, end:4, offset:-0.7/0]: one\n[cut]\n"
                                        "B[start:40, end:44]: two\n"))
        self.assertEqual(len(warned), 1, warned)
        self.assertIn("offset -0.7/0 from line 7", warned[0])
        self.assertIn("another moment of the recording", warned[0])
        self.assertIn("write offset:0/0", warned[0])

    def test_eases(self):
        from constructive_media.shorts import edit

        self.assertEqual([round(edit.ease(e, 0.5), 3) for e in ("linear", "in", "out", "in-out")],
                         [0.5, 0.25, 0.75, 0.5])
        self.assertLess(edit.ease("in-out", 0.1), 0.1)

    def test_what_cannot_be_made_is_said(self):
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            for body, said in (("A: no time\n", "start:"), ("[frame zoom:9]\nA[start:0, end:1]: x\n", "out of range"),
                               ("", "no line")):
                with self.subTest(body=body), self.assertRaisesRegex(edit.EditError, said):
                    edit.plan(write(folder, body))
            with self.assertRaisesRegex(edit.EditError, "no such video"):
                edit.render(write(folder, "A[start:0, end:1]: x\n"), Path(folder) / "out.mp4")


class Looks(unittest.TestCase):
    """Name cards, caption options and words timed by when they were said, worked out from a script."""

    def plan(self, body, **how):
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            return edit.plan(write(folder, body), **how)

    def test_name_cards_show_from_where_they_are_written(self):
        made = self.plan("[name Jo Example | Host, Example Studio for:3.2 accent:#285ac8 at:upper]\n"
                         "A[start:1, end:3]: one two three\n[cut]\n"
                         "[name Sam Sample]\n"
                         "B[start:6, end:8]: four <name Late Arrival for:1> five six\n")
        names = made["names"]
        self.assertEqual([n["title"] for n in names], ["Jo Example", "Sam Sample", "Late Arrival"])
        self.assertEqual(names[0], {"title": "Jo Example", "subtitle": "Host, Example Studio", "for": 3.2,
                                    "accent": "#285ac8", "at": "upper", "from": 0.0})
        self.assertEqual(names[1]["from"], 2.0)                  # the start of the line it comes before
        self.assertAlmostEqual(names[2]["from"], 2.0 + 2 * 5 / 14, places=3)   # at "five", by the letters

    def test_a_name_card_takes_a_box_colour(self):
        made = self.plan("[names box:#141414]\n[name Jo Example | Host accent:#d0f060]\nA[start:1, end:3]: one two\n")
        self.assertEqual((made["names"][0]["box"], made["names"][0]["accent"]), ("#141414", "#d0f060"))
        from constructive_media.shorts import edit
        with self.assertRaises(edit.EditError):
            self.plan("[name Jo box:dark]\nA[start:1, end:3]: one two\n")

    def test_caption_options_reach_the_plan(self):
        made = self.plan("[captions card accent:#285ac8 box:#faf5e6 upper:no at:0.72 shade:0.4]\n"
                         "A[start:1, end:3]: one two\n")
        self.assertEqual(made["captions"], {"style": "card", "highlight": "#285ac8", "box": "#faf5e6",
                                            "upper": False, "at": 0.72, "shade": 0.4})
        self.assertEqual(made["timed_by"], "letters")

    def test_words_are_timed_by_when_they_were_said_and_the_rest_by_their_letters(self):
        from constructive_media.shorts import edit

        heard = [{"start": 10.0, "end": 10.2, "text": "So"}, {"start": 11.0, "end": 11.5, "text": "the"},
                 {"start": 11.6, "end": 12.4, "text": "databse"},              # misheard; mended in the script
                 {"start": 12.5, "end": 13.0, "text": "grows."}, {"start": 30.0, "end": 31.0, "text": "elsewhere"}]
        said = edit.timed(["So", "the", "database", "grows."], 10.0, 13.0, heard)
        self.assertEqual(said[0], (10.0, 10.2))
        self.assertEqual(said[1], (11.0, 11.5))
        self.assertEqual(said[3], (12.5, 13.0))
        self.assertEqual(said[2], (11.5, 12.5))                  # between its neighbours
        # With nothing heard: the line's time over its letters, as before.
        spread = edit.timed(["one", "three"], 0.0, 10.0)
        self.assertEqual(spread, [(0.0, 4.0), (4.0, 10.0)])
        made = self.plan("A[start:10, end:13]: So the database grows.\n"
                         "A[start:12.5, end:13]: <key zoom:2> grows.\n", words=heard)
        self.assertEqual(made["timed_by"], "words")
        self.assertEqual(made["clips"][0]["timed"][1], (11.0, 11.5))
        # A piece of a caption starts when its first word is said, and covers a short pause.
        made = self.plan("[captions pop]\nA[start:10, end:13]: So the database grows.\n", words=heard)
        from constructive_media.shorts.edit import caption_pieces

        pieces = caption_pieces(made)
        self.assertEqual(pieces[0], (0.0, 2.5, "So the database"))
        self.assertEqual(pieces[1], (2.5, 3.0, "grows."))

    def test_a_word_between_words_heard_over_each_other_is_still_shown(self):
        from constructive_media.shorts import edit

        heard = [{"start": 1.0, "end": 1.5, "text": "alpha"}, {"start": 1.4, "end": 1.8, "text": "gamma"}]
        said = edit.timed(["alpha", "beta", "gamma"], 0.5, 2.0, heard)
        self.assertGreaterEqual(said[1][1] - said[1][0], edit.MIN_WORD - 1e-9)
        self.assertTrue(said[0][0] <= said[1][0] <= said[2][0])
        made = self.plan("[captions card]\nA[start:0.5, end:2]: alpha beta gamma\n", words=heard)
        from constructive_media.shorts.edit import caption_words

        self.assertIn("BETA", [c.lines[0][c.said[1]] for c in caption_words(made)])
        # Two words heard at one time: each word still starts after the one before, and is shown.
        same = [{"start": 1.0, "end": 1.5, "text": "alpha"}, {"start": 1.0, "end": 1.8, "text": "omega"}]
        said = edit.timed(["alpha", "correctedword", "omega"], 0.5, 2.0, same)
        self.assertTrue(all(b[0] >= a[0] + edit.NEXT_WORD - 1e-9 for a, b in zip(said, said[1:])), said)
        made = self.plan("[captions card]\nA[start:0.5, end:2]: alpha correctedword omega\n", words=same)
        shown = [c.lines[0][c.said[1]] for c in caption_words(made)]
        self.assertEqual(shown, ["ALPHA", "CORRECTEDWORD", "OMEGA"])
        # ... and all at the very end of the line: each still has time before it ends.
        late = [{"start": 1.98, "end": 2.02, "text": "alpha"}, {"start": 1.98, "end": 2.02, "text": "omega"}]
        said = edit.timed(["alpha", "correctedword", "omega"], 0.5, 2.0, late)
        self.assertTrue(all(a < b <= 2.0 for a, b in said), said)
        self.assertTrue(all(b[0] >= a[0] + edit.NEXT_WORD - 1e-9 for a, b in zip(said, said[1:])), said)
        made = self.plan("[captions card]\nA[start:0.5, end:2]: alpha correctedword omega\n", words=late)
        self.assertEqual([c.lines[0][c.said[1]] for c in caption_words(made)], ["ALPHA", "CORRECTEDWORD", "OMEGA"])

    def test_the_words_are_asked_for_the_recording_the_script_names(self):
        asked = []
        made = self.plan("A[start:1, end:2]: one\n", words=lambda recording: asked.append(recording) or None)
        self.assertEqual([p.name for p in asked], ["talk.mp4"])
        self.assertEqual(made["timed_by"], "letters")

    def test_a_key_at_a_word_falls_when_the_word_was_said(self):
        heard = [{"start": 0.0, "end": 0.1, "text": "a"}, {"start": 1.6, "end": 1.9, "text": "b"}]
        by_letters = self.plan("A[start:0, end:2]: a <key zoom:2> b\n")
        by_words = self.plan("A[start:0, end:2]: a <key zoom:2> b\n", words=heard)
        zoom = [k["at"] for k in by_letters["keys"] if k["property"] == "zoom"]
        self.assertEqual(zoom, [1.0])
        zoom = [k["at"] for k in by_words["keys"] if k["property"] == "zoom"]
        self.assertEqual(zoom, [1.6])

    def test_card_captions_a_few_words_at_a_time_in_capitals_with_the_said_word(self):
        from constructive_media.shorts.edit import caption_words

        made = self.plan("[captions card]\nA[start:1, end:5, in:2]: we built a remarkably small engine today\n")
        shown = caption_words(made)
        self.assertTrue(shown)
        self.assertTrue(all(len(c.lines[0]) <= 3 and len(" ".join(c.lines[0])) <= 18 for c in shown))
        self.assertTrue(all(w.isupper() for c in shown for w in c.lines[0]))
        self.assertNotIn("WE", [w for c in shown for w in c.lines[0]])   # trimmed off by in:
        self.assertTrue(all(0 <= c.start < c.end <= made["seconds"] for c in shown))
        self.assertEqual([c.said for c in shown[:2]], [(0, 0), (0, 1)])
        chip = caption_words(self.plan("[captions chip]\nA[start:1, end:5]: we built it\n"))
        self.assertEqual(chip[0].lines, (("we", "built", "it"),))


class Writing(unittest.TestCase):
    def test_a_short_that_follows_whoever_talks_follows_each_lines_speaker(self):
        from constructive_media.shorts import edit

        chosen = {"title": "Talk", "lines": [{"who": "HOST", "start": 1.0, "end": 3.0, "text": "Why?"},
                                             {"who": "GUEST", "start": 3.2, "end": 6.0, "text": "Because."}]}
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "talk.mp4").write_bytes(b"")
            script = edit.write(Path(folder) / "s.conv", video=Path(folder) / "talk.mp4", chosen=chosen, characters={},
                                aspect="9:16", size=(1080, 1920), loud=-14, captions=False, framing="speaker")
            made = edit.plan(script)
        follows = [(k["value"], k["at"]) for k in made["keys"] if k["property"] == "follow"]
        self.assertEqual(follows[-2:], [("HOST", 0.0), ("GUEST", 2.2)])

    def test_the_script_of_a_short_reads_back_as_the_same_cut(self):
        from constructive_media.shorts import edit

        chosen = {"title": "Postgres", "lines": [
            {"who": "HOST", "start": 6.2, "end": 14.0, "text": "Postgres [was] built <at> Berkeley."},
            {"who": "GUEST", "start": 8.0, "end": 9.0, "text": "Right."},
            {"who": "GUEST", "start": 13.5, "end": 20.0, "text": "Because it was."}]}
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "talk [1].mp4").write_bytes(b"")
            out = Path(folder) / "shorts"
            out.mkdir()
            (Path(folder) / "brand font.ttf").write_bytes(b"")
            script = edit.write(out / "short-01.conv", video=Path(folder) / "talk [1].mp4", chosen=chosen,
                                characters={"HOST": {"persona": "dan"}}, aspect="9:16", size=(1080, 1920), loud=-14,
                                captions=True, framing="group", font=Path(folder) / "brand font.ttf")
            text = script.read_text()
            made = edit.plan(script)
        self.assertIn("[source ../talk %5B1%5D.mp4]", text)
        self.assertIn("HOST: { persona: dan }", text)
        self.assertIn("[frame follow:group]", text)
        self.assertEqual(made["captions"]["font"], str((Path(folder) / "brand font.ttf").resolve()))
        self.assertIn("# GUEST, said over the line before", text)
        self.assertEqual([(c["who"], c["a"], c["b"]) for c in made["clips"]], [("HOST", 6.2, 14.0), ("GUEST", 14.0, 20.0)])
        self.assertEqual(made["clips"][0]["words"], "Postgres (was) built (at) Berkeley.".split())
        self.assertTrue(made["video"].endswith("talk [1].mp4"))
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "talk.mp4").write_bytes(b"")
            script = Path(folder) / "s.conv"
            script.write_text("# edited by hand\n")
            edit.write(script, video=Path(folder) / "talk.mp4", chosen=chosen, characters={}, aspect="9:16",
                       size=(1080, 1920), loud=-14, captions=False, framing="face")
            self.assertEqual((Path(folder) / "s.before.conv").read_text(), "# edited by hand\n")


def make_room(path: Path, seconds: float = 10.0) -> Path:
    """The recording: brightness left to right, green then purple at 5 s, 440 Hz then 880 Hz at 5 s."""
    from constructive_media import ffmpeg

    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
               "-f", "lavfi", "-i", f"nullsrc=s=640x360:r=24:d={seconds}",
               "-f", "lavfi", "-i", f"aevalsrc='0.5*sin(2*PI*if(lt(t,5),440,880)*t)':s=48000:d={seconds}",
               "-vf", "geq=lum='X/W*255':cb='if(lt(T,5),60,200)':cr=128,format=yuv420p",
               "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-c:a", "aac", "-shortest", path)
    return path


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class Made(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        make_room(self.root / "talk.mp4")

    def frame(self, video, at):
        import numpy as np

        from constructive_media import ffmpeg

        raw = ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", f"{at}", "-i", video, "-frames:v", "1",
                         "-f", "rawvideo", "-pix_fmt", "yuv444p", "-", binary=True).stdout
        found = ffmpeg.probe(video)
        return np.frombuffer(raw, dtype=np.uint8).reshape(3, found.height, found.width).astype(float)

    def where(self, video, at):
        """Where the window was, from a frame: the middle's place in the room and how much of it is seen."""
        y = self.frame(video, at)[0]
        middle = y.shape[0] // 2
        row = y[middle, 4:-4]
        return row[len(row) // 2] / 255, (row[-1] - row[0]) / 255 * len(y[middle]) / len(row)

    def render(self, body, **how):
        from constructive_media.shorts import edit

        return edit.render(write(self.root, body), self.root / "short.mp4", **how)

    def test_a_push_in_and_a_pan_are_seen_in_the_frames(self):
        told = self.render("[output 1:1 size:360x360]\n[captions off]\n[frame centre]\n"
                           "A[start:1, end:3, zoom:1->2]: one two three\n[cut]\n"
                           "B[start:6, end:9, zoom:2, offset:-1/0->1/0, ease:linear]: four five six\n")
        self.assertEqual((told["size"], told["seconds"]), ([360, 360], 5.0))
        middle, seen = self.where(told["output"], 0.05)
        self.assertAlmostEqual(seen, 360 / 640, delta=0.04)               # zoom 1: a square as tall as the room
        self.assertAlmostEqual(middle, 0.5, delta=0.03)
        _, seen = self.where(told["output"], 1.95)
        self.assertAlmostEqual(seen, 180 / 640, delta=0.03)               # zoom 2: half as wide
        left, _ = self.where(told["output"], 2.1)
        right, _ = self.where(told["output"], 4.9)
        self.assertAlmostEqual(left, 90 / 640 + 0.03 * 0.72, delta=0.05)  # from the left of the room ...
        self.assertAlmostEqual(right, 550 / 640, delta=0.05)              # ... to the right, linearly

    def test_word_keys_push_in_hold_and_punch(self):
        told = self.render("[output 1:1 size:360x360]\n[captions off]\n[frame centre]\n"
                           "A[start:0, end:4]: aaa <key zoom:1.5 ease:linear> bbb ccc <key zoom:3 ease:hold> ddd\n")
        seen = [self.where(told["output"], t)[1] * 640 / 360 for t in (0.04, 0.5, 1.5, 2.9, 3.1)]
        self.assertAlmostEqual(1 / seen[0], 1.0, delta=0.05)
        self.assertAlmostEqual(1 / seen[1], 1.25, delta=0.08)    # half way to "bbb"
        self.assertAlmostEqual(1 / seen[2], 1.5, delta=0.06)     # held
        self.assertAlmostEqual(1 / seen[3], 1.5, delta=0.06)
        self.assertAlmostEqual(1 / seen[4], 3.0, delta=0.2)      # punched at "ddd"

    def test_a_dissolve_blends_and_a_j_cut_is_heard_first(self):
        import numpy as np

        from constructive_media import ffmpeg

        told = self.render("[output 1:1 size:360x360]\n[captions off]\n"
                           "A[start:1, end:3]: one\n[cut lead:0.4]\nB[start:6, end:8]: two\n"
                           "[join dissolve for:0.6]\nA[start:1, end:3]: three\n")
        self.assertEqual(told["joins"], [{"kind": "cut", "lead": 0.4}, {"kind": "dissolve", "for": 0.6}])
        colour = lambda at: self.frame(told["output"], at)[1].mean()  # noqa: E731
        self.assertLess(colour(1.0), 90)                                  # green
        self.assertGreater(colour(3.0), 170)                              # purple
        self.assertTrue(100 < colour(3.7) < 160, colour(3.7))             # half way through the dissolve
        pcm = np.frombuffer(ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-i", told["output"], "-ac", "1", "-ar", "16000",
                                       "-f", "f32le", "-", binary=True).stdout, dtype=np.float32)

        def pitch(at):
            piece = pcm[int(at * 16000):int((at + 0.15) * 16000)]
            return np.sum(np.abs(np.diff(np.sign(piece))) > 0) / 2 / 0.15

        self.assertAlmostEqual(pitch(1.2), 440, delta=40)
        self.assertAlmostEqual(pitch(1.75), 880, delta=60)                 # B is heard before it is seen at 2 s
        self.assertAlmostEqual(pitch(2.5), 880, delta=60)

    def test_a_face_is_followed_and_a_named_person_needs_to_be_told_from_the_others(self):
        from .test_shorts import Finder

        told = self.render("[output 9:16 size:360x640]\n[captions off]\n[frame follow:faces]\n"
                           "A[start:1, end:3]: one\n[cut]\nB[start:6, end:8, follow:B]: two\n", finder=Finder())
        middle, _ = self.where(told["output"], 1.0)
        self.assertAlmostEqual(middle, 0.68, delta=0.04)                   # on the stand-in's face
        self.assertEqual(len(told["notes"]), 1)
        self.assertIn("B followed by the faces", told["notes"][0])

        asked = []

        def look(source, first, seconds, rate, width, height, finder, detector, settings):
            asked.append(finder)
            seen = types.SimpleNamespace(x=0.15, y=0.3, w=0.1, h=0.2, track=7, cx=0.2)
            return [[seen] for _ in range(int(seconds * rate))]

        reframe = types.SimpleNamespace(_look=look, _tracks=lambda looks: None, _mouths=lambda looks: None,
                                        _voices=lambda looks, said, rate: {"B": [7]})
        with mock.patch.dict(sys.modules, {"constructive_media.reframe": reframe}):
            told = self.render("[output 9:16 size:360x640]\n[captions off]\n"
                               "A[start:1, end:3]: one\n[cut]\nB[start:6, end:8, follow:B]: two\n", finder=Finder())
        self.assertEqual(told["notes"], [])
        self.assertIsInstance(asked[0], Finder)                           # the caller's finder, passed on
        middle, _ = self.where(told["output"], 3.0)
        self.assertAlmostEqual(middle, 0.2, delta=0.05)                    # on B's face, told by their voice

    def test_too_big_is_refused_and_a_failed_render_leaves_the_last_one(self):
        from constructive_media.shorts import edit

        with self.assertRaisesRegex(edit.EditError, "at most 4096"):
            self.render("[output size:8000x8000]\nA[start:1, end:2]: one\n")
        (self.root / "short.mp4").write_bytes(b"the last one")
        with mock.patch.object(edit, "_graph_file", lambda script: ["-filter_complex", "nonsense["]), \
                self.assertRaises(Exception):
            self.render("[captions off]\nA[start:1, end:2]: one\n")
        self.assertEqual((self.root / "short.mp4").read_bytes(), b"the last one")
        self.assertEqual(list(self.root.glob(".*part*")), [])

    def test_captions_and_what_was_made_are_told(self):
        told = self.render("[output 1:1 size:360x360]\n[captions pop colour:#ffff00 size:40]\n"
                           "A[start:1, end:3]: hello there friend\n")
        y = self.frame(told["output"], 0.5)
        self.assertGreater(((y[0] > 200) & (y[1] < 100)).sum(), 200)       # yellow words
        self.assertEqual(told["lines"], 1)
        json.dumps(told)


class Hears:
    """A stand-in transcriber: says when each word was said, and counts how often it was asked."""

    name, model = "stand-in", "stand-in-1"

    def __init__(self, fails=False):
        self.asked, self.fails = 0, fails

    def transcribe(self, audio, *, language="en", prompt=None):
        from constructive_media.transcription import Segment, Word

        self.asked += 1
        if self.fails:
            raise RuntimeError("no transcription here")
        said = (("hello", 1.0, 1.2), ("there", 2.4, 2.6), ("friend", 2.7, 2.9))
        return [Segment(1.0, 2.9, "hello there friend", tuple(Word(s, e, " " + t, 0.9) for t, s, e in said))]


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class MadeWithLooks(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        make_room(self.root / "talk.mp4")

    def rgb(self, video, at):
        import numpy as np

        from constructive_media import ffmpeg

        raw = ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", f"{at}", "-i", video, "-frames:v", "1",
                         "-f", "rawvideo", "-pix_fmt", "rgb24", "-", binary=True).stdout
        found = ffmpeg.probe(video)
        return np.frombuffer(raw, dtype=np.uint8).reshape(found.height, found.width, 3).astype(int)

    @staticmethod
    def near(picture, rgb, rows=None, within=40):
        """How many pixels are close to a colour, in some rows of the picture."""
        import numpy as np

        part = picture if rows is None else picture[rows[0]:rows[1]]
        return int((np.abs(part - np.array(rgb)).max(axis=2) < within).sum())

    def render(self, body, **how):
        from constructive_media.shorts import edit

        return edit.render(write(self.root, body), self.root / "short.mp4", **how)

    def test_a_card_and_a_name_card_are_laid_over_in_one_pass(self):
        told = self.render("[output 9:16 size:360x640]\n[captions card accent:#c83228 box:#faf5e6]\n"
                           "[name Jo Example | Host for:1 accent:#285ac8]\n[frame centre]\n"
                           "A[start:1, end:3]: hello there friend\n")
        self.assertEqual((told["captions"], told["names"], told["timed_by"]), ("card", 1, "letters"))
        early, late = self.rgb(told["output"], 0.5), self.rgb(told["output"], 1.5)
        upper, lower = (60, 145), (400, 500)                 # the name card's rows, and the captions'
        self.assertGreater(self.near(early, (40, 90, 200), upper), 500)       # the name card's bar
        self.assertLess(self.near(late, (40, 90, 200), upper), 50)            # gone after for:1
        self.assertGreater(self.near(early, (250, 245, 230), lower), 2000)    # the card's box
        self.assertGreater(self.near(early, (200, 50, 40), lower), 300)       # its accent block and said word

    def test_chip_shades_the_bottom_and_off_leaves_only_the_name(self):
        shaded = self.render("[output 9:16 size:360x640]\n[captions chip]\n[frame centre]\n"
                             "A[start:1, end:3]: hello there friend\n")
        dark = self.rgb(shaded["output"], 1.0)
        plain = self.render("[output 9:16 size:360x640]\n[captions off]\n[name Jo]\n[frame centre]\n"
                            "A[start:1, end:3]: hello there friend\n")
        light = self.rgb(plain["output"], 1.0)
        self.assertLess(dark[600:630].mean(), light[600:630].mean() - 40)     # the bottom, shaded
        self.assertAlmostEqual(dark[20:60].mean(), light[20:60].mean(), delta=6)   # the top, not
        self.assertEqual(plain["names"], 1)
        self.assertGreater(self.near(light, (0xFF, 0xD6, 0x0A), (60, 145)), 300)  # the plain accent

    def test_a_words_file_beside_the_recording_times_the_captions(self):
        from constructive_media import captions
        from constructive_media.shorts import edit

        body = "[output 1:1 size:360x360]\n[captions pop]\n[frame centre]\nA[start:1, end:3]: hello there friend\n"
        self.assertEqual(edit.words_file(self.root / "talk.mp4"), self.root / "talk.words.json")
        self.assertEqual(self.render(body)["timed_by"], "letters")
        hears = Hears()
        with mock.patch.object(edit, "plan", wraps=edit.plan) as planned:
            told = self.render(body, transcribe=True, transcriber=hears)
        self.assertEqual(planned.call_count, 1)        # the script is read once: its words are its recording's
        self.assertEqual((told["timed_by"], hears.asked), ("words", 1))
        self.assertEqual([w["text"] for w in captions.load_words(self.root / "talk.words.json")],
                         ["hello", "there", "friend"])
        told = self.render(body, transcribe=True, transcriber=hears)      # kept: not heard again
        self.assertEqual((told["timed_by"], hears.asked), ("words", 1))
        self.assertEqual(self.render(body, words=False)["timed_by"], "letters")
        (self.root / "talk.words.json").unlink()
        failing = Hears(fails=True)
        told = self.render(body, transcribe=True, transcriber=failing)
        self.assertEqual(told["timed_by"], "letters")
        self.assertTrue(any("could not be heard" in note for note in told["notes"]))
        with self.assertRaises(edit.EditError):
            self.render(body, words=self.root / "no-such.words.json")

    def test_the_words_are_found_beside_a_linked_recording_where_it_is_named(self):
        from constructive_media import captions

        held = self.root / "held"
        held.mkdir()
        (self.root / "talk.mp4").rename(held / "real.mp4")
        (self.root / "talk.mp4").symlink_to(held / "real.mp4")
        captions.save_words([{"start": 1.0, "end": 1.4, "text": "hello"}, {"start": 1.5, "end": 2.0, "text": "there"},
                             {"start": 2.1, "end": 2.9, "text": "friend"}], self.root / "talk.words.json")
        body = "[output 1:1 size:360x360]\n[captions pop]\n[frame centre]\nA[start:1, end:3]: hello there friend\n"
        self.assertEqual(self.render(body)["timed_by"], "words")


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL, "ffmpeg and Pillow are needed")
class FromShorts(unittest.TestCase):
    def test_each_short_has_its_script_and_it_makes_the_short_again(self):
        from constructive_media import ffmpeg, shorts
        from constructive_media.shorts import edit

        from .test_shorts import TALK, Finder
        from .support import make_video

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video = make_video(root / "talk.mp4", colours=("0x305080",), seconds=66.0, size="640x360")
            script = root / "talk.conv"
            script.write_text("@characters\nHOST: { persona: host }\nGUEST: { persona: guest }\n---\n"
                              "[source talk.mp4]\n" + "\n".join(
                                  f"{l['who']}[start:{l['start']:.2f}, end:{l['end']:.2f}]: {l['text']}" for l in TALK)
                              + "\n")
            told = shorts.make(video, root / "out", script=script, count=1, shortest=10, longest=20, finder=Finder())
            first = told["shorts"][0]
            written = Path(first["script"])
            self.assertEqual(written, Path(first["file"]).with_suffix(".conv"))
            text = written.read_text()
            self.assertIn("[source ../talk.mp4]", text)
            self.assertIn("[frame follow:faces]", text)
            self.assertIn("HOST: { persona: host }", text)
            again = edit.render(written, root / "again.mp4", finder=Finder())
            self.assertAlmostEqual(again["seconds"], first["seconds"], delta=0.3)
            self.assertEqual(ffmpeg.probe(again["output"]).width, 1080)

    def test_the_graph_is_read_from_a_file_as_this_ffmpeg_reads_one(self):
        from constructive_media.shorts import edit

        for said, flag in (("-filter_complex_script <filename>  read complex filtergraph description from a file",
                            "-filter_complex_script"),
                           ("-filter_complex_script <filename>  deprecated, use -/filter_complex instead",
                            "-/filter_complex"),
                           ("-filter_complex <graph_description>  create a complex filtergraph", "-/filter_complex")):
            done = mock.Mock(stdout=said)
            with self.subTest(said=said), mock.patch("subprocess.run", return_value=done):
                self.assertEqual(edit._graph_file(Path("g.txt"))[0], flag)

    def test_the_command(self):
        from .test_cli import run

        with tempfile.TemporaryDirectory() as folder:
            make_room(Path(folder) / "talk.mp4")
            script = write(folder, "[output 1:1 size:360x360]\n[captions off]\n[frame centre]\n"
                                   "A[start:1, end:3]: one\n[join whip:right]\nB[start:6, end:8]: two\n")
            status, out, err = run("shorts", "render", str(script), str(Path(folder) / "out.mp4"))
            self.assertEqual(status, 0, err)
            self.assertIn("joins: whip", out)
            from constructive_media import captions

            heard = captions.save_words([{"start": 1.1, "end": 1.5, "text": "one"}], Path(folder) / "heard.json")
            script = write(folder, "[output 1:1 size:360x360]\n[captions chip]\n[frame centre]\nA[start:1, end:3]: one\n")
            status, out, err = run("shorts", "render", str(script), str(Path(folder) / "out.mp4"), "--words", str(heard))
            self.assertEqual(status, 0, err)
            self.assertIn("captions chip, timed by when each word was said", out)
            status, out, err = run("shorts", "render", str(script))           # beside the script, by its name
            self.assertEqual(status, 0, err)
            self.assertTrue(out.startswith(str(script.with_suffix(".mp4"))), out)


if __name__ == "__main__":
    unittest.main()
