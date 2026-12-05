"""What a short's script is written with: `[grade log]` for footage shot flat, a look, and a title held to what is
said. Everything here is made up: pictures made by ffmpeg, words written for the tests."""

import importlib.util
import tempfile
import unittest
from pathlib import Path

from constructive_media import ffmpeg

from .support import HAVE_FFMPEG

HAVE_NUMPY = importlib.util.find_spec("numpy") is not None
HAVE_PIL = importlib.util.find_spec("PIL") is not None


def picture(path: Path, filters: str = "", seconds: float = 3.0) -> Path:
    """A short video of ffmpeg's made-up test picture, through `filters`, with a tone under it."""
    ffmpeg.encode("-f", "lavfi", "-i", f"testsrc2=s=320x180:r=25:d={seconds}{filters}", "-f", "lavfi", "-i",
                  f"sine=frequency=440:duration={seconds}", "-c:v", "{vcodec}", "-b:v", "1M", "-pix_fmt", "yuv420p",
                  "-c:a", "aac", "-shortest", path)
    return path


#: A picture as a log profile records it: no black, no white, faint colour.
FLAT = ",eq=contrast=0.35:brightness=0.08:saturation=0.1"


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
class Flat(unittest.TestCase):
    def test_a_picture_shot_flat_is_told_from_one_that_is_not(self):
        from constructive_media.shorts import flat

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            grey = flat.measure(picture(root / "flat.mp4", FLAT), [0.5, 1.5, 2.5])
            plain = flat.measure(picture(root / "plain.mp4"), [0.5, 1.5, 2.5])
            self.assertTrue(grey["flat"], grey)
            self.assertFalse(plain["flat"], plain)
            self.assertEqual(grey["frames"], 3)
            self.assertGreaterEqual(grey["black"], flat.BLACK)
            self.assertLess(plain["black"], flat.BLACK)
            self.assertIsNone(flat.measure(root / "flat.mp4", [99.0]))       # no frame there

    def test_the_grade_written_for_the_cameras_measured(self):
        from constructive_media.shorts import flat

        log = {"black": 0.16, "white": 0.6, "colour": 0.12, "frames": 3, "flat": True}
        plain = {"black": 0.02, "white": 0.8, "colour": 0.35, "frames": 3, "flat": False}
        self.assertEqual(flat.grades({"WIDE": log, "TIGHT": log})[0], ["[grade log]"])
        marks, notes = flat.grades({"WIDE": log, "PHONE CAM": plain})
        self.assertEqual(marks, ["[grade log camera:WIDE]"])
        self.assertIn("WIDE is flat, as a log profile records (black 16%, white 60%, strong colour 12%", notes[0])
        self.assertIn("PHONE CAM is not flat", notes[1])
        self.assertEqual(flat.grades({"WIDE": log, "TIGHT": None})[0], ["[grade log camera:WIDE]"])
        self.assertEqual(flat.grades({"WIDE": plain})[0], [])


class Titles(unittest.TestCase):
    SAID = ("We were spending over five figures a month on our build machines. So we bought forty thousand dollars of "
            "servers and moved the API over to them, and our builds got 3x faster.")

    def test_a_fact_in_a_title_that_nobody_says_is_found(self):
        from constructive_media.shorts import titles

        self.assertEqual(titles.unsaid("$10k a Month on Builds", self.SAID), ["$10k"])
        self.assertEqual(titles.unsaid("Five Figures a Month", self.SAID), [])
        self.assertEqual(titles.unsaid("$40k of Servers, 3x Faster", self.SAID), [])
        self.assertEqual(titles.unsaid("Forty Thousand in Servers", self.SAID), [])
        self.assertEqual(titles.unsaid("10x Faster Builds", self.SAID), ["10x"])
        self.assertEqual(titles.unsaid("Twelve Servers", self.SAID), ["12"])
        self.assertEqual(titles.unsaid("Moving the API", self.SAID), [])
        self.assertEqual(titles.unsaid("Why the Cloud Lost Us to AWS", self.SAID), ["AWS"])
        self.assertEqual(titles.unsaid("How we left Acme for our own servers", self.SAID), ["Acme"])
        self.assertEqual(titles.unsaid("Bare-Metal Build Machines", self.SAID), [])

    def test_a_title_that_names_what_is_not_said_is_replaced_by_its_opening_words(self):
        from constructive_media.shorts import _title, checked_titles

        pick = {"title": "$10k a Month on Builds", "lines": [{"text": self.SAID}], "told": []}
        notes = []
        checked_titles([pick], notes)
        self.assertEqual(pick["title"], _title(self.SAID))
        self.assertIn('title "$10k a Month on Builds" names $10k, not said in the short', notes[0])
        self.assertEqual(pick["told"], notes)
        kept = {"title": "Five Figures a Month", "lines": [{"text": self.SAID}]}
        checked_titles([kept], notes)
        self.assertEqual((kept["title"], len(notes)), ("Five Figures a Month", 1))


class Written(unittest.TestCase):
    def test_a_short_is_written_with_its_grade_and_its_look(self):
        from constructive_media.conv import parse
        from constructive_media.shorts import edit

        chosen = {"title": "Builds", "start": 1.0, "end": 4.0,
                  "lines": [{"who": "HOST", "start": 1.0, "end": 4.0, "text": "Our builds got three times faster."}]}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "looks").mkdir()
            (root / "looks" / "show.look").write_text("[captions card accent:#e4572e]\n", encoding="utf-8")
            (root / "out").mkdir()
            target = edit.write(root / "out" / "short.conv", video=root / "talk.mp4", chosen=chosen,
                                characters={}, aspect="9:16", size=(1080, 1920), loud=-14, captions=True,
                                framing="face", marks=["[grade log]"], look=root / "looks" / "show.look",
                                notes=["grade: talk.mp4 is flat"])
            text = target.read_text(encoding="utf-8")
            self.assertIn("# grade: talk.mp4 is flat\n", text)
            self.assertIn("[output 9:16 size:1080x1920 loud:-14]\n[grade log]\n[look ../looks/show.look]\n", text)
            self.assertNotIn("[captions pop", text)                 # the look's captions, not the plain ones
            marks = [i for i in parse(text)["items"] if i["type"] == "mark"]
            self.assertEqual([m["kind"] for m in marks][:4], ["source", "output", "grade", "look"])
            off = edit.write(root / "out" / "off.conv", video=root / "talk.mp4", chosen=chosen, characters={},
                             aspect="9:16", size=(1080, 1920), loud=-14, captions=False, framing="face",
                             look=root / "looks" / "show.look")
            self.assertIn("[look ../looks/show.look]\n[captions off]\n", off.read_text(encoding="utf-8"))


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY and HAVE_PIL, "ffmpeg, numpy and Pillow are needed")
class Made(unittest.TestCase):
    def test_shorts_of_a_recording_shot_flat_are_graded_and_in_their_look(self):
        from constructive_media import shorts

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video = picture(root / "talk.mp4", FLAT, seconds=24.0)
            look = root / "show.look"
            look.write_text("[captions chip]\n", encoding="utf-8")
            script = root / "talk.conv"
            script.write_text("@characters\nHOST: { persona: host }\n---\n[source talk.mp4]\n"
                              "HOST[start:1, end:7]: We built every server in the room ourselves.\n"
                              "HOST[start:7.2, end:14]: It took a whole year and nobody believed us.\n"
                              "HOST[start:14.2, end:21]: Then the bill dropped by half in one month.\n", encoding="utf-8")
            told = shorts.make(video, root / "out", script=script, count=1, shortest=10, longest=22,
                               aspect="original", look=look)
            text = Path(told["shorts"][0]["script"]).read_text(encoding="utf-8")
            self.assertIn("[grade log]\n[look ../show.look]\n", text)
            self.assertIn("# grade: talk.mp4 is flat", text)
            self.assertTrue(Path(told["shorts"][0]["file"]).is_file())
            plain = shorts.make(video, root / "plain", script=script, count=1, shortest=10, longest=22,
                                aspect="original", grade=False)
            self.assertNotIn("[grade", Path(plain["shorts"][0]["script"]).read_text(encoding="utf-8"))
