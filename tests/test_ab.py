"""Old, beep, new: one moment of two recordings, back to back, matched in loudness."""

import json
import tempfile
import unittest
from pathlib import Path

from constructive_media import ffmpeg

from .support import needs_ffmpeg
from .test_cli import run


def tone(path: Path, seconds: float, frequency: int, db: float) -> Path:
    """A steady tone, `db` louder than ffmpeg's own, which is an eighth of full scale."""
    path.parent.mkdir(parents=True, exist_ok=True)
    ffmpeg.run("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi",
               "-i", f"sine=frequency={frequency}:duration={seconds}:sample_rate=48000",
               "-af", f"volume={db}dB", path)
    return path


def peak(file, start, seconds):
    """The loudest sample between two times, in dB under full scale."""
    import re

    said = ffmpeg.run("ffmpeg", "-hide_banner", "-nostats", "-ss", str(start), "-t", str(seconds), "-i", file,
                      "-af", "volumedetect", "-f", "null", "-").stderr
    return float(re.search(r"max_volume: (-?[\d.]+|-inf) dB", said).group(1).replace("-inf", "-200"))


@needs_ffmpeg
class Slice(unittest.TestCase):
    def setUp(self):
        from constructive_media.audio import ab, scene

        self.ab, self.scene = ab, scene
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.here = Path(scratch.name)
        self.old = tone(self.here / "old.wav", 8.0, 440, 12)        # loud
        self.new = tone(self.here / "new.wav", 10.0, 660, -12)      # much quieter

    def loudness(self, file, start, seconds):
        return self.scene.metered(file, start=start, seconds=seconds)["loudness"]

    def test_old_beep_new_each_side_at_one_loudness(self):
        done = self.ab.make(self.old, self.new, self.here / "out" / "the-tone.mp3", at=2.0)
        made = ffmpeg.probe(done["output"])
        self.assertAlmostEqual(made.duration_s, 9.6, delta=0.1)
        self.assertEqual(done["seconds"], 9.6)
        self.assertEqual([side["at"] for side in done["sides"]], [2.0, 2.0])
        # The loud side was turned down and the quiet one up, to the same loudness.
        old, new = done["sides"]
        self.assertLess(old["gain"], 0)
        self.assertGreater(new["gain"], 0)
        first, second = self.loudness(done["output"], 0.5, 3.5), self.loudness(done["output"], 5.6, 3.5)
        self.assertAlmostEqual(first, second, delta=0.7)
        self.assertAlmostEqual(first, done["loudness"], delta=1.0)
        # Between them, a beep well under both.
        self.assertLess(peak(done["output"], 4.72, 0.16), -12)
        self.assertLess(peak(done["output"], 4.52, 0.16), -80)       # the quiet before it

    def test_two_recordings_not_on_one_clock_each_start_at_their_own_time(self):
        done = self.ab.make(self.old, self.new, self.here / "pause.wav", at=(1.0, 4.25), seconds=3)
        self.assertEqual([side["at"] for side in done["sides"]], [1.0, 4.25])
        self.assertAlmostEqual(ffmpeg.probe(done["output"]).duration_s, 6.6, delta=0.05)

    def test_a_side_near_the_end_of_its_recording_makes_both_sides_shorter(self):
        done = self.ab.make(self.old, self.new, self.here / "end.flac", at=6.0)
        self.assertEqual([side["seconds"] for side in done["sides"]], [2.0, 2.0])
        self.assertAlmostEqual(ffmpeg.probe(done["output"]).duration_s, 4.6, delta=0.05)

    def test_a_loudness_the_peaks_have_no_room_for_is_lowered_for_both(self):
        done = self.ab.make(self.old, self.new, self.here / "loud.wav", at=1.0, loudness=-2)
        self.assertLess(done["loudness"], -2)
        first, second = self.loudness(done["output"], 0.5, 3.5), self.loudness(done["output"], 5.6, 3.5)
        self.assertAlmostEqual(first, second, delta=0.7)

    def test_what_cannot_be_made_is_said(self):
        for asked, said in (
            ({"at": 1.0, "seconds": 6}, "10 seconds at most"),
            ({"at": 1.0, "seconds": 0.2}, "0.5 seconds at least"),
            ({"at": 7.8}, "nothing is left of it at 7.8"),
            ({"at": -1.0}, "not -1"),
            ({"at": (1.0, 2.0, 3.0)}, "one for each"),
        ):
            with self.subTest(asked=asked), self.assertRaisesRegex(self.ab.SliceError, said):
                self.ab.make(self.old, self.new, self.here / "x.mp3", **asked)
        with self.assertRaisesRegex(self.ab.SliceError, "written as .mp3"):
            self.ab.make(self.old, self.new, self.here / "x.ogg", at=1.0)
        with self.assertRaisesRegex(self.ab.SliceError, "no such file"):
            self.ab.make(self.here / "none.wav", self.new, self.here / "x.mp3", at=1.0)

    def test_a_slice_is_named_for_what_to_listen_for(self):
        self.assertEqual(self.ab.named('The "s" in the name'), "the-s-in-the-name")
        self.assertEqual(self.ab.named("!!!"), "slice")
        self.assertEqual(self.ab.longest_side(), 4.7)


@needs_ffmpeg
class Command(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.here = Path(scratch.name)
        self.old = tone(self.here / "old.wav", 8.0, 440, 12)
        self.new = tone(self.here / "new.wav", 8.0, 660, -2)

    def test_the_file_is_named_for_what_to_listen_for(self):
        status, out, err = run("ab", str(self.old), str(self.new), "--at", "0:02", "--for", "3",
                               "--name", "The s in the name", "--out", str(self.here / "slices"))
        self.assertEqual((status, err), (0, ""))
        made = self.here / "slices" / "the-s-in-the-name.mp3"
        self.assertTrue(made.is_file())
        self.assertIn("old  old.wav from 2.00 s", out)
        self.assertIn(f"old, beep, new: 6.6 seconds, both at -18.0 LUFS: {made.resolve()}", out)

    def test_two_times_a_file_of_its_own_and_json(self):
        target = self.here / "pick.wav"
        status, out, _ = run("ab", str(self.old), str(self.new), "--at", "1", "2.5", "--out", str(target), "--json")
        self.assertEqual(status, 0)
        done = json.loads(out)
        self.assertEqual((done["output"], [side["at"] for side in done["sides"]]), (str(target.resolve()), [1.0, 2.5]))

    def test_what_is_asked_wrong_is_said(self):
        for asked, said in ((["--at", "1", "2", "3"], "one time for both"), (["--at", "soon"], "m:ss"),
                            (["--at", "1", "--for", "5"], "10 seconds at most")):
            with self.subTest(asked=asked):
                status, _, err = run("ab", str(self.old), str(self.new), *asked, "--out", str(self.here))
                self.assertEqual(status, 2)
                self.assertIn(said, err)
