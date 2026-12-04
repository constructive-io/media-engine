"""Framing shot by shot: each shot of an edited recording framed on its own, held, and written into the script.

The faces are made up. The recording is made on the spot: its brightness runs from black at the left to white
at the right, and its colour turns from green to purple at 4 s, which is a cut. A stand-in face finder sees no
one in the green shot (a slide) and one small face in the purple one (a wide shot of a stage).
"""

import importlib.util
import math
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from .support import HAVE_FFMPEG

HAVE_PIL = importlib.util.find_spec("PIL") is not None
HAVE_NUMPY = importlib.util.find_spec("numpy") is not None

HD, HD_WINDOW = (1920, 1080), (607.5, 1080)


def seen(x, h=0.2, y=0.3, track=0, mouth=0.0, w=None):
    from constructive_media.reframe import Seen

    return Seen(x - (w or h / 2) / 2, y, w or h / 2, h, track=track, mouth=mouth, patch=object())


def evaluate(expression, t):
    """An ffmpeg expression of `t`, worked out here."""
    said = expression.replace("\\,", ",").replace("if(", "when(")
    return eval(said, {"when": lambda c, a, b: a if c else b, "lt": lambda a, b: a < b,
                       "clip": lambda v, lo, hi: min(max(v, lo), hi), "pow": pow, "t": t})


@unittest.skipUnless(HAVE_NUMPY, "numpy is needed")
class Plans(unittest.TestCase):
    def plan(self, looks, shots=((0.0, 10.0),), picture=HD, window=HD_WINDOW, **how):
        from constructive_media.shorts import shots as shooting

        return shooting.plan(looks, 4.0, list(shots), picture, window, **how)

    def test_no_face_or_only_specks_is_the_whole_picture(self):
        empty = self.plan([[] for _ in range(40)])[0]
        self.assertEqual((empty.how, empty.why), ("fit", "no face"))
        # A slide's picture-in-picture: faces a thirtieth of the height, too small even zoomed in.
        specks = self.plan([[seen(0.8, h=0.03), seen(0.85, h=0.03, track=1)] for _ in range(40)])[0]
        self.assertEqual(specks.how, "fit")
        self.assertIn("too small", specks.why)

    def test_a_small_face_is_zoomed_to_but_no_further_than_the_recording_bears(self):
        from constructive_media.shorts import shots as shooting

        wide = self.plan([[seen(0.6, h=0.08)] for _ in range(40)])[0]
        self.assertEqual((wide.how, wide.zoom), ("closer", 1.8))             # 0.15 / 0.08, in tenths
        self.assertIn("zoomed 1.8x", wide.why)
        self.assertEqual(shooting.most_zoom(HD_WINDOW), 2.25)                 # 1080 lines: 480 of them left
        smaller = self.plan([[seen(0.6, h=0.05)] for _ in range(40)])[0]
        self.assertEqual(smaller.zoom, 2.2)                                   # wants 3, may have 2.25
        lower = self.plan([[seen(0.6, h=0.08)] for _ in range(40)], picture=(1280, 720), window=(405, 720))[0]
        self.assertEqual(lower.zoom, 1.5)                                     # 720 lines bear 1.5x
        close = self.plan([[seen(0.6, h=0.2)] for _ in range(40)])[0]
        self.assertEqual((close.how, close.zoom), ("face", 1.0))

    def test_a_face_is_held_for_the_shot_and_moved_to_only_when_it_walks_out(self):
        swaying = self.plan([[seen(0.5 + (0.03 if k % 2 else -0.03))] for k in range(40)])[0]
        self.assertEqual(len(swaying.path), 1)                                # a sway does not move the frame
        self.assertAlmostEqual(swaying.path[0][1], 0.5, delta=0.035)
        walking = self.plan([[seen(0.3 if k < 20 else 0.7)] for k in range(40)])[0]
        self.assertEqual(len(walking.path), 2)
        self.assertAlmostEqual(walking.path[0][1], 0.3, delta=0.01)
        self.assertAlmostEqual(walking.path[1][1], 0.7, delta=0.01)
        self.assertAlmostEqual(walking.path[1][0], 5.0, delta=0.3)            # once they have gone, not before
        patient = self.plan([[seen(0.3 if k < 20 else 0.7)] for k in range(40)], hold=3.0)[0]
        self.assertAlmostEqual(patient.path[1][0], 5.0, delta=0.3)            # where they were first gone

    def test_the_face_talking_is_framed_rather_than_the_biggest(self):
        looks = [[seen(0.3, h=0.21, track=0, mouth=0.2), seen(0.7, h=0.2, track=1, mouth=0.9)] for _ in range(40)]
        shot = self.plan(looks)[0]
        self.assertAlmostEqual(shot.path[0][1], 0.7, delta=0.01)
        self.assertEqual(shot.why, "the one talking")
        still = [[seen(0.3, h=0.21, track=0, mouth=0.5), seen(0.7, h=0.2, track=1, mouth=0.5)] for _ in range(40)]
        shot = self.plan(still)[0]
        self.assertAlmostEqual(shot.path[0][1], 0.3, delta=0.01)
        self.assertIn("the biggest face", shot.why)
        # A microphone hides both mouths; the one talking moves their head and hands, the listener does not.
        stirring = []
        for _ in range(40):
            quiet, busy = seen(0.3, h=0.21, track=0, mouth=0.5), seen(0.7, h=0.2, track=1, mouth=0.5)
            quiet.stir, busy.stir = 3.0, 9.0
            stirring.append([quiet, busy])
        shot = self.plan(stirring)[0]
        self.assertAlmostEqual(shot.path[0][1], 0.7, delta=0.01)
        self.assertEqual(shot.why, "the one talking")
        # The first look of a shot is the cut, not anyone moving: it does not say who is talking.
        cut = [[seen(0.3, h=0.21, track=0, mouth=0.5), seen(0.7, h=0.2, track=1, mouth=0.5)] for _ in range(6)]
        cut[0][1].stir, cut[0][0].stir = 90.0, 3.0
        for quiet, other in cut[1:]:
            quiet.stir, other.stir = 3.0, 3.0
        self.assertIn("the biggest face", self.plan(cut, shots=((0.0, 1.5),))[0].why)
        # Not asked to follow whoever talks: the biggest.
        self.assertAlmostEqual(self.plan(looks, talker=False)[0].path[0][1], 0.3, delta=0.01)
        followed = self.plan(looks, subject=[0])[0]
        self.assertAlmostEqual(followed.path[0][1], 0.3, delta=0.01)          # a person by name, talking or not

    def test_two_faces_that_fit_are_framed_together(self):
        looks = [[seen(0.45, h=0.2, w=0.05, track=0), seen(0.55, h=0.18, w=0.05, track=1)] for _ in range(40)]
        shot = self.plan(looks)[0]
        self.assertAlmostEqual(shot.path[0][1], 0.5, delta=0.01)
        self.assertIn("1 more beside", shot.why)

    def test_each_shot_is_framed_on_its_own_and_flashes_are_not_shots(self):
        from constructive_media.shorts import shots as shooting

        self.assertEqual(shooting.edges([0.2, 3.0, 3.3, 9.8], 10.0), [(0.0, 3.0), (3.0, 10.0)])
        looks = [[] for _ in range(12)] + [[seen(0.7, h=0.08)] for _ in range(28)]
        planned = self.plan(looks, shots=shooting.edges([3.0], 10.0))
        self.assertEqual([(s.how, s.start, s.end) for s in planned], [("fit", 0.0, 3.0), ("closer", 3.0, 10.0)])
        self.assertEqual(planned[1].path[0][0], 3.0)                          # set at the cut, for free
        self.assertEqual(shooting.told(planned, 60.0), "fit 1:00.00-1:03.00; closer 1.8x 1:03.00-1:10.00")

    def test_a_shot_written_in_plain_numbers_frames_the_same_face(self):
        from constructive_media.shorts import shots as shooting

        shot = self.plan([[seen(0.7, h=0.08, y=0.45)] for _ in range(40)])[0]
        written = shooting.literal(shot, HD, HD_WINDOW)
        self.assertEqual((written["follow"], written["zoom"]), ("centre", 1.8))
        # As the render places a frame that follows the centre: across the room it has, by x and y.
        wr, hr = HD_WINDOW[0] / 1.8, HD_WINDOW[1] / 1.8
        cx = HD[0] / 2 + written["x"] * (HD[0] - wr) / 2
        cy = HD[1] / 2 + written["y"] * (HD[1] - hr) / 2
        self.assertAlmostEqual(cx / HD[0], 0.7, delta=0.01)
        self.assertAlmostEqual((cy - shooting.RAISE * hr) / HD[1], 0.45 + 0.04, delta=0.01)
        self.assertEqual(shooting.literal(self.plan([[] for _ in range(4)])[0], HD, HD_WINDOW), {"follow": "fit"})


class Glides(unittest.TestCase):
    def test_a_value_is_held_jumped_to_at_a_cut_and_eased_to_inside_a_shot(self):
        from constructive_media.shorts import edit

        made = edit.glide([(0.0, 0.3, False), (2.0, 0.7, False), (5.0, 0.5, True)], "t", 0.5, over=1.0)
        at = lambda t: evaluate(made, t)  # noqa: E731
        self.assertAlmostEqual(at(1.9), 0.3)
        self.assertAlmostEqual(at(2.01), 0.7)                                 # a cut: at once
        self.assertAlmostEqual(at(4.9), 0.7)
        self.assertAlmostEqual(at(5.5), 0.6, delta=0.001)                     # half way, eased in and out
        self.assertAlmostEqual(at(6.2), 0.5)
        self.assertEqual(edit.glide([], "t", 0.5), "0.5")
        self.assertEqual(edit._within([(0.0, 0.3, False), (2.0, 0.7, True), (5.0, 0.5, True)], 3.0, 9.0),
                         [(3.0, 0.7, False), (5.0, 0.5, True)])


def chosen(*lines, title="Talk"):
    told = [{"who": who, "start": a, "end": b, "text": text} for who, a, b, text in lines]
    return {"title": title, "start": told[0]["start"], "end": max(l["end"] for l in told), "lines": told}


class Writing(unittest.TestCase):
    def write(self, picked, planned, heard=None):
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "talk.mp4").write_bytes(b"")
            script = edit.write(Path(folder) / "s.conv", video=Path(folder) / "talk.mp4", chosen=picked,
                                characters={}, aspect="9:16", size=(1080, 1920), loud=-14, captions=False,
                                framing="shots", shots=planned, picture=HD, window=HD_WINDOW, heard=heard)
            return script.read_text(), edit.plan(script)

    def shots(self, *made):
        from constructive_media.shorts.shots import Shot

        return [Shot(*m) for m in made]

    def test_a_line_is_split_at_the_cut_and_each_part_framed_in_plain_numbers(self):
        planned = self.shots((0.0, 5.0, "fit"), (5.0, 10.0, "closer", 1.8, [(5.0, 0.7, 0.45)], 0.08, "the only face"))
        text, made = self.write(chosen(("A", 10.0, 20.0, "one two three four five six seven eight nine ten")),
                                planned)
        self.assertNotIn("[frame", text)
        lines = [l for l in text.splitlines() if l.startswith("A[")]
        self.assertEqual(lines[0], "A[start:10.00, end:15.00, follow:fit]: one two three four five")
        self.assertTrue(lines[1].startswith("A[start:15.00, end:20.00, follow:centre, zoom:1.8, offset:0.49/0.19]"),
                        lines[1])
        self.assertIn("# shot 1 of 2 (10.00-15.00): the whole picture (no face)", text)
        self.assertIn("# shot 2 of 2 (15.00-20.00): the only face", text)
        self.assertEqual([(c["a"], c["b"]) for c in made["clips"]], [(10.0, 15.0), (15.0, 20.0)])
        follows = [(k["value"], k["at"]) for k in made["keys"] if k["property"] == "follow"]
        self.assertEqual(follows, [("fit", 0.0), ("centre", 5.0)])

    def test_a_cut_between_words_moves_a_line_rather_than_splitting_a_word(self):
        heard = [{"start": 10.2, "end": 13.8, "text": "one"}, {"start": 14.6, "end": 15.0, "text": "alpha"},
                 {"start": 15.1, "end": 19.5, "text": "beta"}]
        planned = self.shots((0.0, 4.2, "fit"), (4.2, 10.0, "face", 1.0, [(4.2, 0.4, 0.3)], 0.2, "the only face"))
        # The cut at 14.2 falls before the second line's first word: the first line runs to it.
        text, made = self.write(chosen(("A", 10.0, 14.0, "One."), ("B", 14.0, 20.0, "Alpha beta.")), planned, heard)
        self.assertIn("A[start:10.00, end:14.20, follow:fit]: One.", text)
        self.assertIn("B[start:14.20, end:20.00, follow:centre, zoom:1, offset:-0.29/0]: Alpha beta.", text)
        # A cut in the pause between two lines: the next line starts at it.
        text, _ = self.write(chosen(("A", 10.0, 14.0, "One."), ("B", 14.5, 20.0, "Alpha beta.")),
                             self.shots((0.0, 4.3, "fit"), (4.3, 10.0, "fit")), heard)
        self.assertIn("B[start:14.30, end:20.00, follow:fit]", text)

    def test_a_walk_out_of_frame_is_written_as_keys_into_the_line(self):
        planned = self.shots((0.0, 10.0, "face", 1.0, [(0.0, 0.3, 0.3), (4.0, 0.7, 0.3)], 0.2, "the only face"))
        text, made = self.write(chosen(("A", 10.0, 20.0, "Here and there.")), planned)
        self.assertIn("offset:-0.59/0@0 -0.59/0@4 0.59/0@5", text)
        xs = [(k["value"], k["at"], k["ease"]) for k in made["keys"] if k["property"] == "x"]
        self.assertEqual(xs, [(-0.59, 0.0, "hold"), (-0.59, 4.0, "in-out"), (0.59, 5.0, "in-out")])

    def test_a_move_in_a_pause_played_through_is_kept(self):
        planned = self.shots((0.0, 10.0, "face", 1.0, [(0.0, 0.3, 0.3), (3.0, 0.7, 0.3)], 0.2, "the only face"))
        text, made = self.write(chosen(("A", 10.0, 12.0, "Here."), ("A", 15.0, 20.0, "There.")), planned)
        self.assertIn("A[start:10.00, end:15.00, follow:centre, zoom:1, offset:-0.59/0@0 -0.59/0@3 0.59/0@4]", text)
        self.assertEqual([(c["a"], c["b"]) for c in made["clips"]], [(10.0, 15.0), (15.0, 20.0)])

    def test_a_line_said_over_another_stays_a_note(self):
        planned = self.shots((0.0, 3.0, "fit"), (3.0, 12.0, "fit"))
        text, made = self.write(chosen(("A", 10.0, 16.0, "One two three four."), ("B", 11.0, 12.0, "Yes."),
                                       ("B", 15.0, 22.0, "Five six seven eight.")), planned)
        self.assertIn("# B, said over the line before", text)
        self.assertEqual([(c["a"], c["b"]) for c in made["clips"]], [(10.0, 13.0), (13.0, 16.0), (16.0, 22.0)])


def make_stage(path, size="1280x720", seconds=8.0, cut=4.0):
    """The recording: brightness left to right; green, then a cut to purple at `cut`; a steady tone."""
    from constructive_media import ffmpeg

    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
               "-f", "lavfi", "-i", f"nullsrc=s={size}:r=24:d={seconds}",
               "-f", "lavfi", "-i", f"aevalsrc='0.5*sin(2*PI*440*t)':s=48000:d={seconds}",
               "-vf", f"geq=lum='X/W*255':cb='if(lt(T,{cut}),60,200)':cr=128,format=yuv420p",
               "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-c:a", "aac", "-shortest", path)
    return path


class ByColour:
    """A stand-in face finder: no one in a green frame, one small face right of the middle in a purple one."""

    name, model = "stand-in", "by-colour"

    def __init__(self, x=0.62, h=0.08):
        self.x, self.h = x, h

    def find(self, images, confidence=0.6):
        from PIL import Image

        from constructive_media.faces import Face

        found = []
        for image in images:
            r, g, b = Image.open(image).convert("RGB").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
            found.append([Face(x=self.x, y=0.4, w=self.h * 0.75, h=self.h, score=0.9)] if b > g else [])
        return found


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class Made(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.video = make_stage(self.root / "talk.mp4")

    def where(self, video, at):
        """Where the frame was, from a frame of the short: the middle's place in the room and how much is seen."""
        import numpy as np

        from constructive_media import ffmpeg

        raw = ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", f"{at}", "-i", video, "-frames:v", "1",
                         "-f", "rawvideo", "-pix_fmt", "yuv444p", "-", binary=True).stdout
        found = ffmpeg.probe(video)
        y = np.frombuffer(raw, dtype=np.uint8).reshape(3, found.height, found.width)[0].astype(float)
        row = y[found.height // 2, 4:-4]
        return row[len(row) // 2] / 255, (row[-1] - row[0]) / 255 * found.width / len(row)

    def render(self, body, **how):
        from constructive_media.shorts import edit

        script = self.root / "short.conv"
        script.write_text("@characters\nA: { persona: a }\nB: { persona: b }\n---\n[source talk.mp4]\n" + body)
        return edit.render(script, self.root / "short.mp4", **how)

    def test_following_the_faces_frames_each_shot_on_its_own(self):
        told = self.render("[output 9:16 size:360x640]\n[captions off]\n[frame follow:faces]\n"
                           "A[start:2, end:6]: one two three four\n", finder=ByColour())
        middle, seen = self.where(told["output"], 1.0)                      # the slide: all of it, over a blur
        self.assertAlmostEqual(seen, 1.0, delta=0.06)
        middle, seen = self.where(told["output"], 3.0)                      # the stage: zoomed in on the face
        self.assertAlmostEqual(seen, 405 / 1280 / 1.5, delta=0.03)          # 720 lines bear 1.5x
        self.assertAlmostEqual(middle, 0.65, delta=0.03)

    def test_without_what_framing_shot_by_shot_needs_the_faces_are_framed_as_before(self):
        from constructive_media.shorts import shots as shooting

        def missing(*_, **__):
            raise ImportError("No module named 'numpy'")

        with mock.patch.object(shooting, "look", missing):
            told = self.render("[output 9:16 size:360x640]\n[captions off]\n[frame follow:faces]\n"
                               "A[start:5, end:7]: one two\n", finder=ByColour(h=0.2))
        self.assertIn("not shot by shot", told["notes"][0])
        middle, _ = self.where(told["output"], 1.0)
        self.assertAlmostEqual(middle, 0.69, delta=0.05)                     # on the face, as before

    def test_a_person_followed_by_name_is_held_through_a_shot(self):
        # Their face sways from look to look, well inside the frame: the frame stays put.
        def look(source, first, seconds, rate, width, height, finder, detector, settings):
            return [[types.SimpleNamespace(x=0.6 + (0.06 if k % 2 else 0.0), y=0.3, w=0.1, h=0.2, track=7,
                                           cx=0.65 + (0.06 if k % 2 else 0.0))]
                    for k in range(int(seconds * rate))]

        import numpy  # noqa: F401 - imported before the stand-in, which takes away what is imported under it

        from constructive_media.video import cuts, pixels  # noqa: F401

        reframe = types.SimpleNamespace(_look=look, _tracks=lambda looks: None, _mouths=lambda looks: None,
                                        _voices=lambda looks, said, rate: {"A": [7]})
        with mock.patch.dict(sys.modules, {"constructive_media.reframe": reframe}):
            told = self.render("[output 9:16 size:360x640]\n[captions off]\n"
                               "A[start:4.5, end:7.5, follow:A]: one two three\n", finder=ByColour())
        self.assertEqual(told["notes"], [])
        middles = [self.where(told["output"], t)[0] for t in (0.2, 0.9, 1.4, 2.1, 2.6)]
        self.assertLess(max(middles) - min(middles), 0.01, middles)          # no jolt inside the shot
        self.assertAlmostEqual(sum(middles) / len(middles), 0.68, delta=0.04)

    def test_the_picker_writes_each_shots_framing_into_the_short_script(self):
        from constructive_media import ffmpeg, shorts
        from constructive_media.shorts import edit

        script = self.root / "talk.conv"
        script.write_text("@characters\nHOST: { persona: host }\n---\n[source talk.mp4]\n"
                          "HOST[start:1.00, end:7.00]: The first version shipped with a slide and then a stage "
                          "and it never had a test suite at all.\n")
        told = shorts.make(self.video, self.root / "out", script=script, count=1, shortest=5, longest=8,
                           finder=ByColour(), captions=False)
        short = told["shorts"][0]
        self.assertTrue(short["framed"].startswith("shot by shot (fit 0:01.00-0:04.00; closer 1.5x"), short["framed"])
        self.assertEqual([s["how"] for s in short["shots"]], ["fit", "closer"])
        text = Path(short["script"]).read_text()
        self.assertIn("# shot 1 of 2 (1.00-4.00): the whole picture (no face)", text)
        self.assertRegex(text, r"HOST\[start:1\.00, end:4\.00, follow:fit\]: The first version")
        self.assertRegex(text, r"HOST\[start:4\.00, end:7\.00, follow:centre, zoom:1\.5, offset:0\.\d+/[-\d.]+\]")
        self.assertEqual(ffmpeg.probe(short["file"]).width, 1080)
        _, seen = self.where(short["file"], 4.5)
        self.assertAlmostEqual(seen, 405 / 1280 / 1.5, delta=0.03)
        # Edited by hand: the stage shot shown whole too, and made again.
        Path(short["script"]).write_text(re.sub(r"follow:centre, zoom:1\.5, offset:[^\]]+", "follow:fit", text))
        again = edit.render(short["script"], self.root / "again.mp4")
        _, seen = self.where(again["output"], 4.5)
        self.assertAlmostEqual(seen, 1.0, delta=0.06)


if __name__ == "__main__":
    unittest.main()
