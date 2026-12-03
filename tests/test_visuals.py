"""Visuals: a made-up recording heard as channels, and a stand-in that draws them."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from .support import HAVE_FFMPEG, HAVE_NUMPY

RATE = 44_100


def write_sound(path: Path, parts) -> Path:
    """`parts` are (seconds, Hz, loudness): a tone at each, one after another, 0 Hz being silence."""
    import numpy as np

    from constructive_media.audio import pcm

    pieces = []
    for seconds, pitch, level in parts:
        t = np.arange(int(seconds * RATE)) / RATE
        pieces.append((level * np.sin(2 * np.pi * pitch * t)).astype(np.float32) if pitch else
                      np.zeros(len(t), np.float32))
    return pcm.write(path, np.concatenate(pieces), RATE)


class Painter:
    """A stand-in visualizer: a frame a value, as grey as the loudness."""

    name = "painter"
    model = "grey-1"

    def __init__(self):
        self.given = None

    def draw(self, channels, target, *, fps, width, height, scene=None):
        from constructive_media import ffmpeg

        self.given = {"channels": channels, "fps": fps, "size": (width, height), "scene": scene}
        frames = len(channels["loudness"])
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                   f"color=c=gray:s={width}x{height}:r={fps}", "-frames:v", str(frames), "-pix_fmt", "yuv420p",
                   target)
        return target


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
class Channels(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        # A second of quiet, a second of low hum, a second of high whistle.
        self.sound = write_sound(self.root / "song.wav", [(1.0, 0, 0), (1.0, 80, 0.5), (1.0, 5000, 0.5)])

    def test_a_value_a_frame_in_every_channel(self):
        from constructive_media import visuals

        heard = visuals.channels(self.sound, fps=25)
        self.assertEqual(list(heard), list(visuals.CHANNELS))
        self.assertTrue(all(len(values) == 75 for values in heard.values()))

    def test_low_is_bass_high_is_treble_and_quiet_is_nothing(self):
        from constructive_media import visuals

        heard = visuals.channels(self.sound, fps=30)
        quiet, low, high = slice(5, 25), slice(40, 55), slice(70, 85)
        mean = lambda name, part: sum(heard[name][part]) / len(heard[name][part])  # noqa: E731
        self.assertLess(mean("loudness", quiet), 0.05)
        self.assertGreater(mean("bass", low), 0.8)
        self.assertLess(mean("treble", low), 0.3)
        self.assertGreater(mean("treble", high), 0.8)
        self.assertLess(mean("bass", high), 0.3)
        # Travel stands still in the quiet and climbs while there is sound.
        self.assertAlmostEqual(heard["travel"][20], heard["travel"][5], places=2)
        self.assertGreater(heard["travel"][-1], heard["travel"][45] + 0.5)
        # A new sound starts at one second.
        self.assertGreater(max(heard["onset"][29:34]), 0.5)

    def test_a_steady_tone_is_all_there_and_silence_is_nothing(self):
        from constructive_media import visuals

        steady = write_sound(self.root / "steady.wav", [(2.0, 441, 0.5)])
        heard = visuals.channels(steady, fps=30, attack=0.0)
        self.assertGreater(min(heard["loudness"][5:-5]), 0.9)
        self.assertGreater(heard["travel"][-1], 1.5)
        from constructive_media.visuals import _scaled
        import numpy as np

        self.assertEqual(list(_scaled(np.array([1e-6] + [1.0] * 100), 50.0)[:2]), [0.0, 1.0])
        # A short stretch 40 dB under a steady peak sits a fifth of the way up, not at the top.
        self.assertAlmostEqual(float(_scaled(np.array([1e-4] + [1.0] * 100), 50.0)[0]), 0.2, places=3)
        silent = write_sound(self.root / "silent.wav", [(1.0, 0, 0)])
        self.assertEqual(max(visuals.channels(silent)["loudness"]), 0.0)

    def test_a_long_recording_is_heard_in_batches_alike(self):
        from unittest import mock

        from constructive_media import visuals

        whole = visuals.channels(self.sound, fps=30)
        with mock.patch.object(visuals, "BATCH", 7):
            batched = visuals.channels(self.sound, fps=30)
        for name in visuals.CHANNELS:
            self.assertEqual(len(batched[name]), len(whole[name]))
            self.assertTrue(all(abs(a - b) < 1e-3 for a, b in zip(batched[name], whole[name])), name)

    def test_a_stretch_and_the_settings(self):
        from constructive_media import visuals

        heard = visuals.channels(self.sound, fps=10, start=1.0, end=2.0)
        self.assertEqual(len(heard["loudness"]), 10)
        slow = visuals.channels(self.sound, fps=30, attack=1.0)
        quick = visuals.channels(self.sound, fps=30, attack=0.0)
        self.assertLess(slow["bass"][33], quick["bass"][33])
        for wrong in ({"fps": 0}, {"floor": 0}, {"attack": -1}, {"bands": (2000, 250)}, {"bands": (250,)}):
            with self.subTest(wrong=wrong), self.assertRaises(visuals.VisualsError):
                visuals.channels(self.sound, **wrong)


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
class Visualized(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.sound = write_sound(self.root / "song.wav", [(1.0, 0, 0), (2.0, 80, 0.5)])

    def test_the_picture_with_the_recording_under_it(self):
        from constructive_media import ffmpeg, visuals

        painter = Painter()
        scene = self.root / "stage.vim3d"
        scene.write_text("add sphere\n")
        told = visuals.visualize(self.sound, self.root / "out" / "song.mp4", visualizer=painter, scene=scene,
                                 width=320, height=180, fps=20, features=self.root / "song.json")
        self.assertEqual(told["frames"], 60)
        self.assertEqual(painter.given["fps"], 20)
        self.assertEqual(painter.given["size"], (320, 180))
        self.assertEqual(painter.given["scene"], scene)
        written = ffmpeg.probe(self.root / "out" / "song.mp4")
        self.assertEqual(written.medium, "video")
        self.assertTrue(written.has_audio)
        self.assertAlmostEqual(written.duration_s, 3.0, delta=0.15)
        self.assertEqual((told["adapter"], told["model"]), ("painter", "grey-1"))
        kept = json.loads((self.root / "song.json").read_text())
        self.assertEqual(len(kept["channels"]["bass"]), 60)

    def test_a_stretch_is_drawn_and_heard_from_where_it_starts(self):
        from constructive_media import ffmpeg, visuals

        told = visuals.visualize(self.sound, self.root / "part.mp4", visualizer=Painter(), width=160, height=90,
                                 start=1.0, end=2.5)
        self.assertEqual(told["frames"], 45)
        self.assertAlmostEqual(ffmpeg.probe(self.root / "part.mp4").duration_s, 1.5, delta=0.15)

    def test_what_cannot_be_drawn_is_refused(self):
        from constructive_media import visuals

        for given, how in (
            (self.root / "none.wav", {}),
            (self.sound, {"output": self.root / "song.gif"}),
            (self.sound, {"scene": self.root / "none.vim3d"}),
            (self.sound, {"width": 321}),
            (self.sound, {"start": 5.0}),
            (self.sound, {"features": self.sound}),
            (self.sound, {"features": self.root / "x.mp4"}),
        ):
            with self.subTest(how=how), self.assertRaises(visuals.VisualsError):
                output = how.pop("output", self.root / "x.mp4")
                visuals.visualize(given, output, visualizer=Painter(), **how)


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
class ByRenderer(unittest.TestCase):
    """`renderer=` hands the scene and the channels to a renderer of the render slot."""

    def test_a_renderer_draws_it_and_the_recording_goes_under(self):
        from unittest import mock

        from constructive_media import ffmpeg, render, visuals

        from .test_scene_render import Painter

        painter = Painter(own=(0, 0))
        painter.kinds = (".vim3d",)
        painter.limits = render.Limits()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            sound = write_sound(root / "song.wav", [(1.0, 80, 0.5)])
            scene = root / "stage.vim3d"
            scene.write_text("add sphere\n")
            with mock.patch.object(render, "renderer", lambda *a, **k: painter):
                told = visuals.visualize(sound, root / "song.mp4", scene=scene, renderer="painter", width=64,
                                         height=36, fps=10, samples=4, keep=root / "job")
            self.assertEqual((told["adapter"], told["frames"]), ("painter", 10))
            self.assertEqual(painter.asked[0]["frames"], (0, 9))
            self.assertTrue(ffmpeg.probe(root / "song.mp4").has_audio)
            result = json.loads((root / "job" / "result.json").read_text())
            self.assertEqual(result["settings"]["samples"], 4)
            # A kept folder that would write over the video being made is refused before anything is drawn.
            with mock.patch.object(render, "renderer", lambda *a, **k: painter), \
                    self.assertRaisesRegex(visuals.VisualsError, "over the video being made"):
                visuals.visualize(sound, root / "kept" / "video.mp4", scene=scene, renderer="painter", width=64,
                                  height=36, fps=10, keep=root / "kept")
            with mock.patch.object(render, "renderer", lambda *a, **k: painter), \
                    self.assertRaisesRegex(visuals.VisualsError, "channels' file"):
                visuals.visualize(sound, root / "other.mp4", scene=scene, renderer="painter", width=64, height=36,
                                  fps=10, keep=root / "kept2", features=root / "kept2" / "result.json")
            painter.fails = 3
            with mock.patch.object(render, "renderer", lambda *a, **k: painter), \
                    self.assertRaisesRegex(visuals.VisualsError, "painter: renderer: it fell over"):
                visuals.visualize(sound, root / "again.mp4", scene=scene, renderer="painter", width=64, height=36,
                                  fps=10)


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
class Command(unittest.TestCase):
    def run_cli(self, *args):
        from constructive_media.cli import main

        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            try:
                code = main(list(args))
            except SystemExit as stopped:
                code = stopped.code
        return code, out.getvalue(), err.getvalue()

    def test_the_slot_is_known_and_bad_options_are_told(self):
        from constructive_media import adapters

        self.assertIn("visuals", adapters.SLOTS)
        with tempfile.TemporaryDirectory() as folder:
            sound = write_sound(Path(folder) / "a.wav", [(0.5, 200, 0.5)])
            code, _, err = self.run_cli("visualize", str(sound), f"{folder}/a.mp4", "--size", "big")
            self.assertEqual(code, 2)
            self.assertIn("--size", err)
            code, _, err = self.run_cli("visualize", str(sound), f"{folder}/a.mp4", "--bands", "low,high")
            self.assertEqual(code, 2)
            self.assertIn("--bands", err)
