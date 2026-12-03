"""Reframing: a made-up video of two coloured squares for faces, read by a stand-in face finder.

The red square and the blue square are two people; a band across the bottom of each flickers when that
person "talks". The stand-in finds each square by its colour, so these run anywhere ffmpeg does.
"""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from .support import HAVE_FFMPEG, HAVE_NUMPY

W, H, FPS = 640, 360, 12


def made(path: Path, *, seconds=6, red_x=lambda t: 40 + 60 * t, blue_x=lambda t: 520,
         talk=(lambda t: t < 3, lambda t: t >= 3), background=(128, 128, 128)):
    """A video of a red and a blue square on `background`, each where its `_x` says at each second; each one's
    mouth (a band along its bottom) flickers while its `talk` is true. Drawn here, frame by frame."""
    import subprocess

    import numpy as np

    from constructive_media import ffmpeg

    encoder = subprocess.Popen(
        [ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-f", "lavfi", "-i", f"sine=f=220:d={seconds}",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)],
        stdin=subprocess.PIPE)
    for n in range(seconds * FPS):
        t = n / FPS
        frame = np.zeros((H, W, 3), np.uint8)
        frame[:] = background
        for place, colour, talking in ((red_x, (230, 20, 20), talk[0]), (blue_x, (20, 20, 230), talk[1])):
            x = int(place(t))
            if x >= W:
                continue
            frame[120:180, max(0, x):min(W, x + 60)] = colour
            if talking(t) and n % 3 == 0:   # every third frame, so looks a few frames apart still see it change
                frame[165:173, max(0, x + 10):min(W, x + 50)] = (255, 255, 255)
        encoder.stdin.write(frame.tobytes())
    encoder.stdin.close()
    encoder.wait()
    return path


class Squares:
    """A stand-in face finder: a face for each red or blue square, its mouth along its bottom edge."""

    name = "squares"
    model = "squares-1"

    def faces(self, picture):
        import numpy as np

        from constructive_media.faces import Face

        frame = np.asarray(picture).astype(int)
        height, width = frame.shape[:2]
        found = []
        for colour, numbers in (((200, 0, 0), [1.0, 0.0]), ((0, 0, 200), [0.0, 1.0])):
            red, green, blue = frame[..., 0], frame[..., 1], frame[..., 2]
            mask = ((red > 150) & (green < 80) & (blue < 80)) if colour[0] else ((blue > 150) & (red < 80) & (green < 80))
            ys, xs = np.nonzero(mask)
            if len(xs) < 20:
                continue
            x0, x1, y0, y1 = xs.min(), xs.max() + 1, ys.min(), ys.max() + 1
            mouth_y = (y0 + (y1 - y0) * 0.85) / height
            found.append(Face(x=x0 / width, y=y0 / height, w=(x1 - x0) / width, h=(y1 - y0) / height, score=0.99,
                              landmarks=(x0 / width, y0 / height, x1 / width, y0 / height, (x0 + x1) / 2 / width,
                                         (y0 + y1) / 2 / height, (x0 + 10) / width, mouth_y, (x1 - 10) / width,
                                         mouth_y),
                              embedding=np.array(numbers, dtype=np.float32)))
        return found


class Nobody:
    name, model = "nobody", "nobody-1"

    def faces(self, picture):
        return []


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
class Reframed(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def run_it(self, video, **how):
        from constructive_media import reframe

        return reframe.reframe(video, self.root / "tall.mp4", finder=how.pop("finder", Squares()),
                               detector=how.pop("detector", None), rate=how.pop("rate", 6.0), **how)

    def frames(self):
        """Every frame of the tall video, as pictures."""
        from constructive_media import ffmpeg

        from constructive_media.video import pixels

        probe = ffmpeg.probe(self.root / "tall.mp4")
        frames = [pixels.image(raw, probe.width, probe.height)
                  for raw in ffmpeg.frames(self.root / "tall.mp4", fps=FPS, size=(probe.width, probe.height))]
        return frames

    def colour_seen(self, frame):
        red = ((frame[..., 0] > 150) & (frame[..., 1] < 80) & (frame[..., 2] < 80)).sum()
        blue = ((frame[..., 2] > 150) & (frame[..., 0] < 80) & (frame[..., 1] < 80)).sum()
        return "red" if red > blue else "blue" if blue > red else None

    def test_a_tall_window_with_the_sound(self):
        from constructive_media import ffmpeg

        video = made(self.root / "wide.mp4")
        told = self.run_it(video, follow="faces")
        found = ffmpeg.probe(self.root / "tall.mp4")
        self.assertEqual((found.width, found.height), (202, 360))
        self.assertTrue(found.has_audio)
        self.assertAlmostEqual(found.duration_s, 6.0, delta=0.2)
        self.assertEqual(told["window"], [202, 360])
        self.assertEqual(len(told["people"]), 2)

    def test_the_window_follows_who_is_talking_by_their_words(self):
        # Blue talks for the first three seconds and red for the last three, as the words say.
        video = made(self.root / "wide.mp4", red_x=lambda t: 40, talk=(lambda t: t >= 3, lambda t: t < 3))
        words = [{"start": 0, "end": 3, "speaker": "BLUE"}, {"start": 3, "end": 6, "speaker": "RED"}]
        told = self.run_it(video, follow="speaker", words=words)
        self.assertEqual(sorted(told["voices"]), ["BLUE", "RED"])
        frames = self.frames()
        self.assertEqual(self.colour_seen(frames[6]), "blue")
        self.assertEqual(self.colour_seen(frames[-3]), "red")
        self.assertTrue(any(m["why"] == "a new subject, far off" for m in told["moves"]))

    def test_a_plan_writes_nothing_and_is_drawn_after(self):
        from constructive_media import ffmpeg, reframe

        video = made(self.root / "wide.mp4", red_x=lambda t: 40, talk=(lambda t: t >= 3, lambda t: t < 3))
        words = [{"start": 0, "end": 3, "speaker": "BLUE"}, {"start": 3, "end": 6, "speaker": "RED"}]
        planned = reframe.plan(video, follow="speaker", words=words, finder=Squares(), rate=6.0)
        self.assertEqual(list(self.root.glob("*.mp4")), [video])
        self.assertEqual(len(planned["lefts"]), len(planned["tops"]))
        self.assertAlmostEqual(len(planned["lefts"]) / planned["fps"], 6.0, delta=0.1)
        self.assertNotEqual(planned["lefts"][6], planned["lefts"][-3])        # blue, then red
        told = reframe.draw(planned, self.root / "tall.mp4")
        self.assertEqual(told["size"], [202, 360])
        self.assertNotIn("lefts", told)
        self.assertEqual(self.colour_seen(self.frames()[-3]), "red")
        self.assertIsNotNone(ffmpeg.probe(self.root / "tall.mp4"))

    def test_without_words_the_mouth_that_moves_is_followed(self):
        video = made(self.root / "wide.mp4", red_x=lambda t: 40, talk=(lambda t: False, lambda t: True))
        self.run_it(video, follow="speaker")
        frames = self.frames()
        self.assertEqual(self.colour_seen(frames[len(frames) // 2]), "blue")

    def test_a_moving_subject_is_followed_smoothly(self):
        video = made(self.root / "wide.mp4", blue_x=lambda t: 900)
        told = self.run_it(video, follow="faces")
        self.assertEqual(told["moves"], [])          # no cuts: it panned
        frames = self.frames()
        self.assertEqual(self.colour_seen(frames[2]), "red")
        self.assertEqual(self.colour_seen(frames[-2]), "red")

    def test_people_who_fit_together_are_kept_together(self):
        video = made(self.root / "wide.mp4", red_x=lambda t: 300, blue_x=lambda t: 380)
        self.run_it(video, follow="speaker", words=[{"start": 0, "end": 6, "speaker": "A"}])
        frame = self.frames()[30]
        self.assertGreater(((frame[..., 0] > 150) & (frame[..., 1] < 80)).sum(), 100)
        self.assertGreater(((frame[..., 2] > 150) & (frame[..., 0] < 80)).sum(), 100)

    def test_across_a_cut_the_window_jumps(self):
        from constructive_media import ffmpeg

        first = made(self.root / "a.mp4", seconds=3, red_x=lambda t: 40, blue_x=lambda t: 900)
        second = made(self.root / "b.mp4", seconds=3, red_x=lambda t: 560, blue_x=lambda t: 900, background=(40, 160, 60))
        joined = self.root / "joined.mp4"
        listing = self.root / "list.txt"
        listing.write_text(f"file '{first}'\nfile '{second}'\n")
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0",
                   "-i", listing, "-c", "copy", joined)
        told = self.run_it(joined, follow="faces")
        self.assertTrue(told["cuts"])
        self.assertTrue(any(m["why"] == "the shot changed" for m in told["moves"]))
        frames = self.frames()
        self.assertEqual(self.colour_seen(frames[int(3.4 * FPS)]), "red")

    def test_the_middle_and_nobody_found(self):
        video = made(self.root / "wide.mp4")
        told = self.run_it(video, follow="centre")
        self.assertEqual(told["looks"], 0)
        told = self.run_it(video, follow="faces", finder=Nobody())
        self.assertIn("nobody was found", told["note"])

    def test_words_from_a_file_and_a_stretch(self):
        video = made(self.root / "wide.mp4", red_x=lambda t: 40)
        held = self.root / "words.json"
        held.write_text(json.dumps([{"start": 2, "end": 6, "speaker": "RED", "word": "hi"}]))
        told = self.run_it(video, follow="speaker", words=held, start=2.0, end=5.0)
        self.assertEqual((told["start"], told["end"]), (2.0, 5.0))

    def test_what_cannot_be_reframed_is_told(self):
        from constructive_media.reframe import ReframeError

        video = made(self.root / "wide.mp4")
        for how in ({"aspect": "2:3"}, {"follow": "dogs"}, {"zoom": 0.5}, {"start": 9.0},
                    {"words": self.root / "none.json"}, {"words": [{"start": 0}]}):
            with self.subTest(how=how), self.assertRaises(ReframeError):
                self.run_it(video, **how)
        with self.assertRaises(ReframeError):
            self.run_it(self.root / "none.mp4")


class Decisions(unittest.TestCase):
    """The window's choices, given what was seen, without a video."""

    def seen(self, track, x, mouth=0.0, y=0.3):
        from constructive_media.reframe import Seen

        return Seen(x, y, 0.08, 0.15, track=track, mouth=mouth)

    def test_a_voice_the_transcript_names_is_followed_at_once(self):
        from constructive_media import reframe

        looks = [[self.seen(0, 0.1), self.seen(1, 0.8)] for _ in range(12)]
        said = [{"start": k * 0.4, "end": (k + 1) * 0.4, "speaker": "A" if k % 2 == 0 else "B"} for k in range(5)]
        _, subjects = reframe._wanted(looks, "speaker", said, {"A": [0], "B": [1]}, 6.0, 0.3, 0.1, [])
        self.assertEqual(subjects[:6], [0, 0, 0, 1, 1, 0])

    def test_a_voice_with_no_face_matched_falls_back_to_the_moving_mouth(self):
        from constructive_media import reframe

        looks = [[self.seen(0, 0.1, mouth=0.0), self.seen(1, 0.8, mouth=0.9)] for _ in range(12)]
        said = [{"start": 0, "end": 2, "speaker": "B"}]
        _, subjects = reframe._wanted(looks, "speaker", said, {"A": [0]}, 6.0, 0.3, 0.1, [])
        self.assertEqual(subjects[-1], 1)

    def test_a_face_found_later_in_a_shot_is_eased_to(self):
        from constructive_media import reframe

        looks = [[]] * 6 + [[self.seen(0, 0.4, y=0.1)]] * 6
        tops = reframe._ys(looks, [-1] * 6 + [0] * 6, 6.0, 30.0, 2.0, 1000, 600, 1.5, [])
        self.assertEqual(tops[29], 200)
        self.assertGreater(tops[31], 150)          # eased from the middle, not jumped to 0

    def test_at_a_cut_the_window_goes_where_the_new_shot_puts_its_subject(self):
        from constructive_media import reframe

        wanted = [0.2] * 7 + [0.8] * 5          # the same person, moved across between shots at 1.1 s
        subjects = [0] * 12
        lefts, _ = reframe._path(wanted, subjects, [1.1], 6.0, 30.0, 2.0, 1000, 200, 0.6)
        at_cut = int(round(1.1 * 30))
        self.assertEqual(lefts[at_cut], 700)       # straight there
        self.assertEqual(lefts[at_cut + 5], 700)   # and no pan after

    def test_the_middle_is_the_middle_up_and_down_too(self):
        from constructive_media import reframe

        self.assertEqual(set(reframe._ys([], [], 6.0, 30.0, 1.0, 960, 720, 1.0)), {120})

    def test_with_zoom_the_height_is_set_again_across_a_cut(self):
        from constructive_media import reframe

        looks = [[self.seen(0, 0.4, y=0.1)]] * 6 + [[self.seen(0, 0.4, y=0.6)]] * 6
        tops = reframe._ys(looks, [0] * 12, 6.0, 30.0, 2.0, 1000, 600, 1.5, [1.0])
        goal = round((0.6 + 0.15 * 0.4) * 1000 - 600 / 3)
        self.assertEqual(tops[30], min(goal, 400))


class Loading(unittest.TestCase):
    def test_the_onnx_finder_loads_its_models_for_one_picture_too(self):
        from unittest import mock

        from constructive_media.faces.onnx import OnnxFaces

        class Loaded(Exception):
            pass

        finder = OnnxFaces(device="cpu")
        with mock.patch.object(OnnxFaces, "_load", side_effect=Loaded), self.assertRaises(Loaded):
            finder.faces(object())


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
class Command(unittest.TestCase):
    def test_bad_options_are_told(self):
        from constructive_media.cli import main

        with tempfile.TemporaryDirectory() as folder:
            out, err = io.StringIO(), io.StringIO()
            with redirect_stdout(out), redirect_stderr(err):
                try:
                    code = main(["reframe", f"{folder}/none.mp4", f"{folder}/tall.mp4"])
                except SystemExit as stopped:
                    code = stopped.code
            self.assertNotEqual(code, 0)
            self.assertIn("no such video", err.getvalue())
