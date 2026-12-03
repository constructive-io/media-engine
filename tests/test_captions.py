"""Captions: words from a stand-in transcriber, when each caption shows, how it is drawn, and burning it in."""

import importlib.util
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from .support import HAVE_FFMPEG

HAVE_PILLOW = importlib.util.find_spec("PIL") is not None

SAID = [("Testing", 0.0, 0.4), ("was", 0.45, 0.6), ("ad", 0.65, 0.8), ("hoc", 0.85, 1.1), (".", 1.1, 1.12),
        ("Then", 2.0, 2.3), ("we", 2.35, 2.5), ("wrote", 2.55, 2.9), ("tools", 2.95, 3.4)]


def words(n=None):
    told = []
    for text, start, end in SAID[:n]:
        if text == ".":
            told[-1]["text"] += "."
            told[-1]["end"] = end
            continue
        told.append({"start": start, "end": end, "text": text})
    return told


class Transcriber:
    """A stand-in: a segment with word timings (a full stop among them), and one without."""

    name = "stand-in"
    model = "stand-in-1"

    def transcribe(self, audio, *, language="en", prompt=None):
        from constructive_media.transcription import Segment, Word

        timed = tuple(Word(s, e, t if t == "." else " " + t, 0.9) for t, s, e in SAID[:5])
        return [Segment(0.0, 1.12, "Testing was ad hoc.", timed),
                Segment(2.0, 3.4, "Then we wrote tools", ())]


class Words(unittest.TestCase):
    def test_words_from_the_transcriber_and_kept_in_a_file(self):
        from constructive_media import captions

        with tempfile.TemporaryDirectory() as folder:
            recording = Path(folder) / "talk.wav"
            recording.write_bytes(b"not read by the stand-in")
            heard = captions.words_of(recording, transcriber=Transcriber())
            self.assertEqual([w["text"] for w in heard], ["Testing", "was", "ad", "hoc.", "Then", "we", "wrote", "tools"])
            self.assertEqual(heard[3]["end"], 1.12)               # the full stop joined the word before it
            self.assertAlmostEqual(heard[5]["start"], 2.35, places=2)   # a segment with no words, spread over its time
            kept = captions.save_words(heard, Path(folder) / "talk.words.json")
            self.assertEqual(captions.load_words(kept), heard)
            (Path(folder) / "bad.json").write_text('{"words": [{"text": "x"}]}')
            with self.assertRaises(captions.CaptionError):
                captions.load_words(Path(folder) / "bad.json")
            with self.assertRaises(captions.CaptionError):
                captions.words_of(Path(folder) / "none.wav", transcriber=Transcriber())


class When(unittest.TestCase):
    def test_pop_shows_a_few_words_with_the_one_being_said(self):
        from constructive_media import captions

        shown = captions.captions(words(), style="pop", max_words=3)
        self.assertEqual(shown[0].lines, (("Testing", "was", "ad"),))
        self.assertEqual([c.said for c in shown[:3]], [(0, 0), (0, 1), (0, 2)])
        # A full stop ends a caption; so does a pause, so "Then" starts a new one.
        self.assertEqual(shown[3].lines, (("hoc.",),))
        self.assertEqual(shown[4].lines[0][0], "Then")
        for before, after in zip(shown, shown[1:]):
            self.assertLessEqual(before.end, after.start + 1e-9)
        self.assertAlmostEqual(shown[3].end, 1.12 + captions.HOLD_S, places=3)

    def test_a_stretch_is_timed_from_its_start(self):
        from constructive_media import captions

        shown = captions.captions(words(), style="pop", start=2.0, end=3.0)
        self.assertEqual(shown[0].start, 0.0)                    # "Then" is said at 2.0
        self.assertEqual(shown[1].start, 0.35)
        self.assertTrue(all(0 <= c.start < c.end <= 1.0 for c in shown))
        self.assertNotIn("Testing", [w for c in shown for line in c.lines for w in line])

    def test_lines_wrap_a_sentence_and_capitals_on_request(self):
        from constructive_media import captions

        shown = captions.captions(words(), style="lines", max_chars=12, uppercase=True)
        self.assertEqual(shown[0].lines, (("TESTING", "WAS"), ("AD", "HOC.")))
        self.assertIsNone(shown[0].said)
        with self.assertRaises(captions.CaptionError):
            captions.captions(words(), style="karaoke")

    def test_lines_never_make_three(self):
        from constructive_media import captions

        many = [{"start": k * 0.3, "end": k * 0.3 + 0.25, "text": "seventh"} for k in range(9)]
        shown = captions.captions(many, style="lines", max_chars=38)
        self.assertTrue(all(len(c.lines) <= 2 for c in shown), [c.lines for c in shown])
        self.assertEqual(sum(len(line) for c in shown for line in c.lines), 9)


@unittest.skipUnless(HAVE_PILLOW, "Pillow is needed")
class Look(unittest.TestCase):
    def test_settings_and_their_mistakes(self):
        from constructive_media import captions

        looks = captions.look(1080, 1920, style="pop")
        self.assertEqual(looks.size, round(1080 * 0.075))
        self.assertGreater(captions.look(1080, 1920, style="pop").size, captions.look(1080, 1920, style="lines").size)
        for wrong in ({"colour": "white"}, {"position": "side"}, {"size": 2}, {"font": "No Such Font Anywhere"}):
            with self.subTest(wrong=wrong), self.assertRaises(captions.CaptionError):
                captions.look(640, 360, **wrong)

    def test_a_caption_drawn_with_the_word_being_said_in_its_colour(self):
        from constructive_media import captions

        looks = captions.look(640, 360, highlight="#FF0000", colour="#00FF00")
        picture = captions.draw(captions.Caption(0, 1, (("one", "two"),), (0, 1)), 640, 360, looks)
        self.assertEqual(picture.size, (640, 360))
        raw = picture.tobytes()
        colours = {tuple(raw[i:i + 3]) for i in range(0, len(raw), 4) if raw[i + 3] == 255}
        self.assertIn((255, 0, 0), colours)
        self.assertIn((0, 255, 0), colours)
        top = min(y for y in range(360) if any(picture.getpixel((x, y))[3] for x in range(0, 640, 4)))
        self.assertGreater(top, 360 * 0.6)                  # lower third

    def test_lines_stay_two_rows_on_a_narrow_picture(self):
        from constructive_media import captions

        looks = captions.look(160, 400, style="lines", size=40)
        caption = captions.Caption(0, 1, (("seventh",) * 3, ("seventh",) * 3))
        picture = captions.draw(caption, 160, 400, looks)
        lit = [y for y in range(400) if any(picture.getpixel((x, y))[3] for x in range(0, 160, 2))]
        rows = sum(1 for a, b in zip(lit, lit[1:]) if b - a > 3) + 1
        self.assertLessEqual(rows, 2)

    def test_a_row_too_wide_for_the_picture_wraps(self):
        from constructive_media import captions

        looks = captions.look(200, 400, size=40)
        picture = captions.draw(captions.Caption(0, 1, (("WRAPPING", "WIDE", "WORDS"),), (0, 0)), 200, 400, looks)
        lit = [y for y in range(400) if any(picture.getpixel((x, y))[3] for x in range(0, 200, 2))]
        rows = sum(1 for a, b in zip(lit, lit[1:]) if b - a > 3) + 1
        self.assertEqual(rows, 2)                           # wrapped, and no more than two rows


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PILLOW, "ffmpeg and Pillow are needed")
class Burned(unittest.TestCase):
    def setUp(self):
        from constructive_media import ffmpeg

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.video = self.root / "talk.mp4"
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                   "color=c=0x203040:s=320x240:r=10:d=4", "-f", "lavfi", "-i", "sine=f=220:d=4",
                   "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", self.video)

    def frame(self, path, at):
        from constructive_media import ffmpeg

        return ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", str(at), "-i", path, "-frames:v", "1", "-f", "rawvideo",
                          "-pix_fmt", "rgb24", "-", binary=True).stdout

    def test_the_words_are_on_the_picture_while_they_are_said(self):
        from constructive_media import captions, ffmpeg

        told = captions.burn(self.video, words(), self.root / "out.mp4", ass=self.root / "out.ass")
        found = ffmpeg.probe(self.root / "out.mp4")
        self.assertEqual((found.width, found.height), (320, 240))
        self.assertTrue(found.has_audio)
        self.assertAlmostEqual(found.duration_s, 4.0, delta=0.2)
        self.assertNotEqual(self.frame(self.root / "out.mp4", 0.5), self.frame(self.video, 0.5))   # a caption
        self.assertEqual(told["captions"], len(captions.captions(words(), max_chars=38)))
        self.assertIn("Dialogue: 0,0:00:00.00", (self.root / "out.ass").read_text())

    def test_a_stretch_and_the_mistakes(self):
        from constructive_media import captions, ffmpeg

        told = captions.burn(self.video, words(), self.root / "part.mp4", start=2.0, end=3.5, style="lines")
        self.assertAlmostEqual(ffmpeg.probe(self.root / "part.mp4").duration_s, 1.5, delta=0.2)
        self.assertEqual((told["start"], told["end"]), (2.0, 3.5))
        for target, how in ((self.root / "x.gif", {}), (self.video, {}), (self.root / "y.mp4", {"start": 9.0}),
                            (self.root / "z.mp4", {"ass": self.video}), (self.root / "z.mp4", {"ass": self.root / "z.mp4"})):
            with self.subTest(target=target, how=how), self.assertRaises(captions.CaptionError):
                captions.burn(self.video, words(), target, **how)

    def test_a_video_turned_a_quarter_is_captioned_as_it_is_shown(self):
        from constructive_media import captions, ffmpeg

        turned = self.root / "turned.mp4"
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-display_rotation", "90", "-i", self.video,
                   "-c", "copy", turned)
        told = captions.burn(turned, words(), self.root / "upright.mp4")
        self.assertEqual(told["size"], [240, 320])
        found = ffmpeg.probe(self.root / "upright.mp4")
        self.assertEqual((found.width, found.height), (240, 320))

    def test_the_command(self):
        from constructive_media import captions
        from constructive_media.cli import main

        captions.save_words(words(), self.root / "w.json")
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = main(["captions", str(self.video), str(self.root / "c.mp4"), "--words", str(self.root / "w.json"),
                         "--upper", "--json"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["style"], "pop")
        before = self.video.read_bytes()
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            code = main(["captions", str(self.video), str(self.root / "d.mp4"), "--words", str(self.root / "w.json"),
                         "--save-words", str(self.video)])
        self.assertEqual(code, 1)
        self.assertEqual(self.video.read_bytes(), before)
