"""One short cut from several recordings: `[source FILE]` again mid-script, for the lines after it."""

import importlib.util
import tempfile
import unittest
from pathlib import Path

from .support import HAVE_FFMPEG

HAVE_NUMPY = importlib.util.find_spec("numpy") is not None

HEAD = "@characters\nA: { persona: a }\nB: { persona: b }\n---\n[output 1:1 size:240x240]\n[captions off]\n"


def plan(body, **how):
    from constructive_media.shorts import edit

    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / "short.conv"
        script.write_text(HEAD + body, encoding="utf-8")
        made = edit.plan(script, **how)
        return made, Path(folder).resolve()


class Planned(unittest.TestCase):
    def test_each_line_is_from_the_recording_named_before_it_and_timed_by_its_words(self):
        asked = []

        def words(recording):
            asked.append(recording.name)
            said = {"intro.mp4": "welcome", "talk.mp4": "agents"}[recording.name]
            return [{"start": 1.2, "end": 1.6, "text": said}, {"start": 5.2, "end": 5.6, "text": said}]

        made, folder = plan("[source intro.mp4]\nA[start:1, end:2]: welcome\n[source talk/talk.mp4]\n"
                            "B[start:5, end:6]: agents\nB[start:6, end:7]: more\n[source intro.mp4]\nA[start:3, end:4]: bye\n",
                            words=words)
        self.assertEqual([Path(c["recording"]).parts[-2:] for c in made["clips"]],
                         [(folder.name, "intro.mp4"), ("talk", "talk.mp4"), ("talk", "talk.mp4"), (folder.name, "intro.mp4")])
        self.assertEqual(asked, ["intro.mp4", "talk.mp4"])                     # each recording's words read once
        self.assertEqual(made["clips"][1]["timed"], [(5.2, 5.6)])
        self.assertEqual([Path(v).name for v in made["videos"]], ["intro.mp4", "talk.mp4"])
        self.assertEqual(made["timed_by"], "words")

    def test_the_pause_between_lines_of_two_recordings_is_not_played(self):
        made, _ = plan("[source one.mp4]\nA[start:1, end:2]: one\n[source two.mp4]\nB[start:2.5, end:3]: two\n"
                       "B[start:3.5, end:4]: three\n")
        one, two, three = made["clips"]
        self.assertEqual(one["b"], 2.0)          # not run on into the other recording's next line
        self.assertEqual(two["b"], 3.5)          # the same recording: the pause is played, as ever

    def test_a_take_and_a_file_are_not_mixed_and_a_video_does_not_stand_for_two(self):
        from constructive_media.shorts.edit import EditError

        with self.assertRaisesRegex(EditError, "one take, or from recordings, not both: take panel-01, one.mp4"):
            plan("[source take:panel-01]\nA[start:1, end:2]: one\n[source one.mp4]\nA[start:2, end:3]: two\n")
        with self.assertRaisesRegex(EditError, r"cut from 2 recordings \(one.mp4, two.mp4\)"):
            plan("[source one.mp4]\nA[start:1, end:2]: one\n[source two.mp4]\nA[start:2, end:3]: two\n",
                 video="other.mp4")
        with self.assertRaisesRegex(EditError, r"say which recording with `\[source FILE\]`"):
            plan("A[start:1, end:2]: one\n[source two.mp4]\nA[start:2, end:3]: two\n")


def clip(path: Path, colour: str, size: str, hertz: int, volume: float) -> Path:
    from constructive_media import ffmpeg

    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
               f"color=c={colour}:s={size}:r=25:d=4", "-f", "lavfi", "-i", f"sine=frequency={hertz}:duration=4",
               "-af", f"volume={volume}dB", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-shortest", path)
    return path


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
class Made(unittest.TestCase):
    def test_lines_from_two_recordings_are_one_short_with_its_sound_evened(self):
        import numpy as np

        from constructive_media import ffmpeg
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            clip(root / "quiet.mp4", "red", "320x240", 440, -24)        # a recording made quietly, small
            clip(root / "loud.mp4", "blue", "640x360", 440, -4)         # and one made loud, bigger
            script = root / "short.conv"
            script.write_text(HEAD + "[frame fit]\n[source quiet.mp4]\nA[start:0, end:1.5]: one\n[cut]\n[source loud.mp4]\n"
                              "B[start:1, end:2.5]: two\n", encoding="utf-8")
            told = edit.render(script, root / "short.mp4")
            raw = ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-i", told["output"], "-vf", "fps=2", "-f", "rawvideo",
                             "-pix_fmt", "rgb24", "-", binary=True).stdout
            frames = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 240, 240, 3).astype(float)
            sound = np.frombuffer(ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-i", told["output"], "-ac", "1", "-ar",
                                             "16000", "-f", "f32le", "-", binary=True).stdout, dtype=np.float32)
        middle = frames[:, 120, 120]
        self.assertGreater(middle[1][0], middle[1][2] + 80)                  # the first line: red
        self.assertGreater(middle[-1][2], middle[-1][0] + 80)                # the second: blue
        self.assertEqual([Path(v).name for v in told["videos"]], ["quiet.mp4", "loud.mp4"])
        self.assertTrue(any("quiet.mp4: turned up 10" in n for n in told["notes"]), told["notes"])
        self.assertTrue(any("loud.mp4: turned down 10" in n for n in told["notes"]), told["notes"])
        rms = lambda a: float(np.sqrt(np.mean(a ** 2)))  # noqa: E731
        first, second = rms(sound[3200:20000]), rms(sound[28000:44000])
        self.assertLess(abs(20 * np.log10(first / second)), 2.0)               # 20 dB apart as made; even now


if __name__ == "__main__":
    unittest.main()
