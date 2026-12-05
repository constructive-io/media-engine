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

    def test_a_line_with_its_own_source_is_cut_from_it_and_the_next_from_the_mark_again(self):
        asked = []

        def words(recording):
            asked.append(recording.name)
            return [{"start": 5.2, "end": 5.6, "text": "aside"}] if recording.name == "aside.mp4" else None

        made, folder = plan("[source talk.mp4]\nA[start:1, end:2]: one\nB[start:5, end:6, source:clips/aside.mp4]: aside\n"
                            "A[start:2.5, end:3]: two\n", words=words)
        one, aside, two = made["clips"]
        self.assertEqual([Path(c["recording"]).parts[-2:] for c in made["clips"]],
                         [(folder.name, "talk.mp4"), ("clips", "aside.mp4"), (folder.name, "talk.mp4")])
        self.assertEqual(aside["timed"], [(5.2, 5.6)])                       # timed by its own recording's words
        self.assertEqual(sorted(asked), ["aside.mp4", "talk.mp4"])
        self.assertEqual(one["b"], 2.0)                  # not played on into another recording's line
        self.assertEqual([Path(v).name for v in made["videos"]], ["talk.mp4", "aside.mp4"])

    def test_a_line_from_another_recording_is_heard_as_itself_under_a_file_of_sound(self):
        with tempfile.TemporaryDirectory() as folder:
            from constructive_media.shorts import edit

            root = Path(folder)
            (root / "mix.wav").write_bytes(b"")
            script = root / "short.conv"
            script.write_text(HEAD + "[source talk.mp4]\n[sound mix.wav under:-14]\nA[start:1, end:2]: one\n"
                              "B[start:5, end:6, source:aside.mp4]: aside\nA[start:3, end:4]: two\n", encoding="utf-8")
            made = edit.plan(script, words=False)
        one, aside, two = made["clips"]
        self.assertEqual(Path(one["dubbed"]["file"]).name, "mix.wav")
        self.assertIsNone(aside["dubbed"])
        self.assertEqual(Path(two["dubbed"]["file"]).name, "mix.wav")

    def test_a_line_source_in_a_take_or_naming_a_take_is_refused(self):
        from constructive_media.shorts.edit import EditError

        with self.assertRaisesRegex(EditError, "not both: this script's lines are the take's"):
            plan("[source take:panel-01]\nA[start:1, end:2, source:intro.mp4]: one\n")
        with self.assertRaisesRegex(EditError, "a line's own source is a recording file"):
            plan("[source talk.mp4]\nA[start:1, end:2, source:take:panel-02]: one\n")

    def test_a_video_given_in_place_of_the_source_is_named_from_where_the_command_runs(self):
        import os

        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder).resolve()
            (root / "out").mkdir()
            script = root / "out" / "short.conv"
            script.write_text(HEAD + "[source talk.mp4]\nA[start:1, end:2]: one\n", encoding="utf-8")
            here = os.getcwd()
            os.chdir(root)
            try:
                given = edit.plan(script, video="talk.mp4", words=False)
                written = edit.plan(script, words=False)
            finally:
                os.chdir(here)
        self.assertEqual(Path(given["video"]), root / "talk.mp4")            # not out/talk.mp4
        self.assertEqual(Path(written["video"]), root / "out" / "talk.mp4")  # a [source] is the script's


class Together(unittest.TestCase):
    def test_lines_count_by_how_long_they_are_so_one_stretch_reads_the_same_cut_in_pieces(self):
        from constructive_media.shorts.edit import together

        once = together([(-20.0, 10.0), (-30.0, 90.0)])
        nine = together([(-20.0, 10.0)] + [(-30.0, 10.0)] * 9)
        self.assertAlmostEqual(once, nine, places=6)
        self.assertAlmostEqual(once, -27.2, places=1)           # the long quiet line counts for most of it
        self.assertAlmostEqual(together([(-20.0, 3.0), (-26.0, 3.0)]), together([(-20.0, 1.0), (-26.0, 1.0)]))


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

    def test_one_line_from_another_recording_is_cut_into_the_short(self):
        import numpy as np

        from constructive_media import ffmpeg
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            clip(root / "talk.mp4", "red", "320x240", 440, -12)
            clip(root / "aside.mp4", "blue", "640x360", 660, -12)
            script = root / "short.conv"
            script.write_text(HEAD + "[frame fit]\n[source talk.mp4]\nA[start:0, end:1]: one\n[cut]\n"
                              "B[start:1, end:2, source:aside.mp4]: two\n[cut]\nA[start:2, end:3]: three\n",
                              encoding="utf-8")
            told = edit.render(script, root / "short.mp4")
            raw = ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-i", told["output"], "-vf", "fps=4", "-f", "rawvideo",
                             "-pix_fmt", "rgb24", "-", binary=True).stdout
            frames = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 240, 240, 3).astype(float)
        middle = frames[:, 120, 120]
        red = [m[0] > m[2] + 80 for m in middle]
        blue = [m[2] > m[0] + 80 for m in middle]
        self.assertTrue(red[1] and blue[6] and red[-1], middle.tolist())    # talk, the aside, the talk again
        self.assertEqual([Path(v).name for v in told["videos"]], ["talk.mp4", "aside.mp4"])
        self.assertAlmostEqual(told["seconds"], 3.0, places=2)


if __name__ == "__main__":
    unittest.main()
