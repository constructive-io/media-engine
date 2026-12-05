"""A short heard through a file of sound on its recording's timeline: `[sound FILE under:DB]`."""

import importlib.util
import tempfile
import unittest
from pathlib import Path

from .support import HAVE_FFMPEG

HAVE_NUMPY = importlib.util.find_spec("numpy") is not None

HEAD = "@characters\nA: { persona: a }\n---\n[source talk.mp4]\n[output 1:1 size:240x240]\n[captions off]\n"


def plan(body, files=(), **how):
    from constructive_media.shorts import edit

    with tempfile.TemporaryDirectory() as folder:
        for name in files:
            (Path(folder) / name).parent.mkdir(parents=True, exist_ok=True)
            (Path(folder) / name).write_bytes(b"")
        script = Path(folder) / "short.conv"
        script.write_text(HEAD + body, encoding="utf-8")
        made = edit.plan(script, **how)
        return [(Path(c["dubbed"]["file"]).name, c["dubbed"]["under"]) if c["dubbed"] else None for c in made["clips"]]


class Planned(unittest.TestCase):
    def test_a_file_of_sound_holds_until_the_recordings_own_again(self):
        heard = plan("[sound voices/mix.wav under:-14]\nA[start:0, end:1]: one\n[sound stem.wav]\nA[start:1, end:2]: two\n"
                     "[sound best]\nA[start:2, end:3]: three\n[sound stem.wav]\n[source talk.mp4]\nA[start:3, end:4]: four\n",
                     files=("voices/mix.wav", "stem.wav"))
        self.assertEqual(heard, [("mix.wav", -14), ("stem.wav", None), None, None])

    def test_a_take_after_a_file_of_sound_is_heard_through_its_own(self):
        from constructive_media.shorts import edit

        from .test_shorts_take import shoot

        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "mix.wav").write_bytes(b"")
            script = Path(folder) / "short.conv"
            script.write_text(HEAD + "[sound mix.wav]\n[source take:panel-01]\nA[start:5, end:6]: two\n",
                              encoding="utf-8")
            made = edit.plan(script, shoot=shoot())
        self.assertEqual(made["clips"][0]["heard_as"], "best")

    def test_at_says_where_the_file_starts_on_the_recordings_timeline(self):
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "desk.wav").write_bytes(b"")
            script = Path(folder) / "short.conv"
            script.write_text(HEAD + "[sound desk.wav at:1:02.5 under:-18]\nA[start:63, end:64]: one\n"
                              "[sound desk.wav]\nA[start:64, end:65]: two\n", encoding="utf-8")
            made = edit.plan(script, words=False)
        self.assertEqual([c["dubbed"]["at"] for c in made["clips"]], [62.5, 0.0])

    def test_in_a_take_a_file_of_sound_is_told_from_a_recording(self):
        from constructive_media.shorts import edit

        from .test_shorts_take import shoot

        with tempfile.TemporaryDirectory() as folder:
            for name in ("mix.wav", "stem.wav"):
                (Path(folder) / name).write_bytes(b"")
            script = Path(folder) / "short.conv"
            script.write_text(HEAD.replace("[source talk.mp4]", "[source take:panel-01]")
                              + "[sound mix.wav under:-12 at:-1]\nA[start:5, end:6]: one\n[sound LAV2]\n"
                              "A[start:6, end:7]: two\n[sound stem.wav]\nA[start:7, end:8]: three\n"
                              "A[start:7.5, end:8, sound:LAV2]: own\n[sound best]\nA[start:8, end:9]: four\n", encoding="utf-8")
            made = edit.plan(script, shoot=shoot())
        one, two, three, owned, four = made["clips"]
        self.assertIsNone(owned["dubbed"])                                       # a line's own sound: wins
        self.assertEqual((Path(one["dubbed"]["file"]).name, one["dubbed"]["under"], one["dubbed"]["at"], one["heard_as"]),
                         ("mix.wav", -12, -1.0, "best"))
        self.assertEqual((two["dubbed"], two["heard"]["recording"].label), (None, "LAV2"))
        self.assertEqual(Path(three["dubbed"]["file"]).name, "stem.wav")       # beside the script, and named so
        self.assertIsNone(four["dubbed"])

    def test_a_file_of_sound_that_is_not_there_names_its_line(self):
        from constructive_media.shorts.edit import EditError

        with self.assertRaisesRegex(EditError, r"short.conv, line 7: \[sound gone.wav\]: no such file of sound"):
            plan("[sound gone.wav]\nA[start:0, end:1]: one\n")


def tone(path: Path, hertz: int, seconds: float, *, picture: bool = False) -> Path:
    from constructive_media import ffmpeg

    inputs = ["-f", "lavfi", "-i", f"sine=frequency={hertz}:duration={seconds}:sample_rate=48000"]
    if picture:
        inputs = ["-f", "lavfi", "-i", f"color=c=gray:s=320x240:r=25:d={seconds}", *inputs]
    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", *inputs,
               *(["-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac"] if picture else []),
               "-shortest" if picture else "-y", path)
    return path


def strength(video: Path, hertz: int) -> float:
    """How strong one pitch is in a video's sound, from the middle second of it."""
    import numpy as np

    from constructive_media import ffmpeg

    raw = ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", "0.5", "-t", "1", "-i", video, "-ac", "1", "-ar", "48000",
                     "-f", "f32le", "-", binary=True).stdout
    samples = np.frombuffer(raw, dtype=np.float32)
    spectrum = np.abs(np.fft.rfft(samples * np.hanning(len(samples))))
    bins = np.fft.rfftfreq(len(samples), 1 / 48000)
    return float(spectrum[np.abs(bins - hertz) < 15].max())


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
class Made(unittest.TestCase):
    def test_the_file_is_heard_and_the_recordings_own_sound_under_it(self):
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            tone(root / "talk.mp4", 440, 3, picture=True)      # the room, as recorded
            tone(root / "mix.wav", 1000, 3)                     # the voices made again
            alone, under, own = root / "alone.conv", root / "under.conv", root / "own.conv"
            alone.write_text(HEAD + "[sound mix.wav]\nA[start:0, end:2]: one\n", encoding="utf-8")
            under.write_text(HEAD + "[sound mix.wav under:-12]\nA[start:0, end:2]: one\n", encoding="utf-8")
            own.write_text(HEAD + "A[start:0, end:2]: one\n", encoding="utf-8")
            told = edit.render(under, root / "under.mp4")
            edit.render(alone, root / "alone.mp4")
            edit.render(own, root / "own.mp4")
            heard = {name: (strength(root / f"{name}.mp4", 1000), strength(root / f"{name}.mp4", 440))
                     for name in ("alone", "under", "own")}
        self.assertEqual(told["dubbed"], [{"line": 8, "who": "A", "sound": "mix.wav", "under": -12}])
        voices, room = heard["alone"]
        self.assertGreater(voices, room * 100)                  # the file alone: no room in it
        voices, room = heard["under"]
        self.assertGreater(room, voices / 30)                   # the room is there ...
        self.assertLess(room, voices / 2)                       # ... and well under the voices
        voices, room = heard["own"]
        self.assertGreater(room, voices * 100)                  # without the mark: the recording's own

    def test_the_room_stays_under_its_file_of_sound_when_that_is_evened_with_another_recording(self):
        from constructive_media import ffmpeg
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            tone(root / "talk.mp4", 440, 3, picture=True)      # the room, as recorded
            tone(root / "mix.wav", 1000, 3)                     # the voices made again
            ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                       "color=c=gray:s=320x240:r=25:d=3", "-f", "lavfi", "-i", "sine=frequency=700:duration=3",
                       "-af", "volume=-30dB", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
                       "-c:a", "aac", "-shortest", root / "quiet.mp4")
            alone, both = root / "alone.conv", root / "both.conv"
            alone.write_text(HEAD + "[sound mix.wav under:-12]\nA[start:0, end:2]: one\n", encoding="utf-8")
            both.write_text(HEAD + "[sound mix.wav under:-12]\nA[start:0, end:2]: one\n[cut]\n[source quiet.mp4]\n"
                            "A[start:0, end:2]: two\n", encoding="utf-8")
            edit.render(alone, root / "alone.mp4")
            told = edit.render(both, root / "both.mp4")
            heard = {name: strength(root / f"{name}.mp4", 1000) / strength(root / f"{name}.mp4", 440)
                     for name in ("alone", "both")}
        self.assertTrue(any("mix.wav: turned down" in n for n in told["notes"]), told["notes"])
        # The voices over the room, as `under:` says, whether or not the file was turned down to even it.
        self.assertLess(abs(heard["both"] / heard["alone"] - 1), 0.4, heard)

    def test_a_file_that_starts_later_is_heard_from_where_at_puts_it(self):
        from constructive_media import ffmpeg
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            tone(root / "talk.mp4", 440, 4, picture=True)
            # Its own first 2 s are one pitch, the rest another: where it is laid says which is heard.
            ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                       "aevalsrc='0.5*sin(2*PI*if(lt(t,2),600,1200)*t)':s=48000:d=4", root / "desk.wav")
            later, early = root / "later.conv", root / "early.conv"
            later.write_text(HEAD + "[sound desk.wav at:1]\nA[start:1, end:3]: one\n", encoding="utf-8")    # its 0-2 s
            early.write_text(HEAD + "[sound desk.wav at:-1]\nA[start:1, end:3]: one\n", encoding="utf-8")   # its 2-4 s
            told = edit.render(later, root / "later.mp4")
            edit.render(early, root / "early.mp4")
            heard = {name: (strength(root / f"{name}.mp4", 600), strength(root / f"{name}.mp4", 1200))
                     for name in ("later", "early")}
        self.assertEqual(told["dubbed"], [{"line": 8, "who": "A", "sound": "desk.wav", "under": None, "at": 1.0}])
        self.assertGreater(heard["later"][0], heard["later"][1] * 10)
        self.assertGreater(heard["early"][1], heard["early"][0] * 10)

    def test_a_line_the_file_does_not_reach_is_said_and_not_heard(self):
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            tone(root / "talk.mp4", 440, 4, picture=True)
            tone(root / "desk.wav", 600, 1)
            script = root / "short.conv"
            script.write_text(HEAD + "[sound desk.wav at:0.5]\nA[start:0.6, end:1.4]: one\n[cut]\n"
                              "A[start:2, end:3]: two\n", encoding="utf-8")
            told = edit.render(script, root / "short.mp4")
        self.assertTrue(any("line 10: desk.wav has no sound at 0:02.00-0:03.00 (it runs 0:00.50-0:01.50)" in n
                            for n in told["notes"]), told["notes"])


if __name__ == "__main__":
    unittest.main()
