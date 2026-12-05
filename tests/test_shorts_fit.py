"""The whole picture in a frame of another shape: where it sits (`fit:`), its content made big, and the captions
in the band it leaves."""

import importlib.util
import tempfile
import unittest
from pathlib import Path

from .support import HAVE_FFMPEG
from .test_shorts_edit import make_room, write

HAVE_PIL = importlib.util.find_spec("PIL") is not None
HAVE_NUMPY = importlib.util.find_spec("numpy") is not None


class Placing(unittest.TestCase):
    def test_middle_top_and_bottom(self):
        from constructive_media.shorts.fit import MARGIN, placed

        middle = placed((1920, 1080), (1080, 1350))
        self.assertEqual((middle.x, middle.width, middle.height, middle.crop), (0, 1080, 608, None))
        self.assertEqual(middle.y, 370)                                   # two equal bands
        top = placed((1920, 1080), (1080, 1350), "top")
        self.assertEqual(top.y, int(MARGIN * 1350) // 2 * 2)             # a little in from the top
        bottom = placed((1920, 1080), (1080, 1350), "bottom")
        self.assertEqual(1350 - bottom.y - bottom.height, top.y)
        # A picture that fills the frame has nowhere to go.
        self.assertEqual(placed((1080, 1920), (1080, 1920), "top").y, 0)

    def test_content_is_made_as_big_as_fits_and_never_cut(self):
        from constructive_media.shorts.fit import CONTENT_MOST, placed

        whole = placed((1920, 1080), (1080, 1920))
        few = placed((1920, 1080), (1080, 1920), "content", (0.3, 0.4, 0.7, 0.6))
        self.assertIsNotNone(few.crop)
        x, y, w, h = few.crop
        self.assertTrue(x <= 0.3 * 1920 and y <= 0.4 * 1080 and x + w >= 0.7 * 1920 and y + h >= 0.6 * 1080)
        self.assertLessEqual(few.width, 1080)
        self.assertGreater(few.width / w, whole.width / 1920 * 1.5)       # bigger than when shown whole ...
        self.assertLessEqual(few.width / w, whole.width / 1920 * CONTENT_MOST + 0.01)   # ... within reason
        # Content nearly the whole picture, or none found: shown whole.
        self.assertIsNone(placed((1920, 1080), (1080, 1920), "content", (0.01, 0.01, 0.99, 0.99)).crop)
        self.assertEqual(placed((1920, 1080), (1080, 1920), "content"), whole)

    def test_content_set_high_or_low(self):
        from constructive_media.shorts.fit import MARGIN, band, placed

        size, box = (1080, 1920), (0.3, 0.4, 0.7, 0.6)
        middle = placed((1920, 1080), size, "content", box)
        high = placed((1920, 1080), size, "content-top", box)
        low = placed((1920, 1080), size, "content-bottom", box)
        self.assertEqual((high.crop, high.width, high.height), (middle.crop, middle.width, middle.height))
        self.assertEqual(high.y, int(MARGIN * 1920) // 2 * 2)             # high, as `top` sits
        self.assertEqual(1920 - low.y - low.height, high.y)               # low, as `bottom` sits
        self.assertAlmostEqual(1920 - high.y - high.height, 2 * middle.y - high.y, delta=4)   # one band below
        self.assertGreater(band(high, size, 120) * 1920, high.y + high.height)    # captions under it ...
        self.assertLess(band(low, size, 120) * 1920, low.y)                       # ... or over it
        # No content found: the whole picture, high or low, as `top` and `bottom` place it.
        self.assertEqual(placed((1920, 1080), size, "content-top"), placed((1920, 1080), size, "top"))
        self.assertEqual(placed((1920, 1080), size, "content-bottom"), placed((1920, 1080), size, "bottom"))

    def test_captions_go_in_the_larger_band_near_the_picture(self):
        from constructive_media.shorts.fit import GAP, band, placed

        size = (1080, 1350)
        middle = placed((1920, 1080), size)
        at = band(middle, size, 108)
        self.assertGreater(at * 1350, middle.y + middle.height)          # below the picture
        self.assertAlmostEqual(at * 1350, middle.y + middle.height + min((1350 - 978) / 2, GAP * 108), delta=2)
        top = placed((1920, 1080), size, "top")
        self.assertLess(band(top, size, 108), at)                        # under a picture placed high, higher
        bottom = placed((1920, 1080), size, "bottom")
        self.assertLess(band(bottom, size, 108) * 1350, bottom.y)        # above a picture placed low
        # No room: the captions stay where they would be.
        self.assertIsNone(band(placed((1920, 1080), (1920, 1080)), (1920, 1080), 108))

    @unittest.skipUnless(HAVE_NUMPY, "numpy is needed")
    def test_content_is_what_differs_from_the_background(self):
        import numpy as np

        from constructive_media.shorts.fit import content, content_box

        slide = np.zeros((90, 160, 3), dtype=np.uint8)
        slide[40:50, 60:100] = 255                       # a few words
        slide[5, 5] = 255                                 # a speck of noise
        later = slide.copy()
        later[60:70, 70:90] = 200                          # a word built in later
        box = content_box([slide, later])
        x, y = content([slide])[1]
        self.assertTrue(x in (0, 159 / 160) or y in (0, 89 / 90) or x == 0 or y == 0)    # on the edge
        self.assertEqual(slide[min(int(y * 90), 89), min(int(x * 160), 159)].tolist(), [0, 0, 0])
        self.assertEqual(box, (round(60 / 160, 4), round(40 / 90, 4), round(100 / 160, 4), round(70 / 90, 4)))
        self.assertIsNone(content_box([np.zeros((90, 160, 3), dtype=np.uint8)]))   # nothing on it
        busy = np.random.default_rng(1).integers(0, 255, (90, 160, 3), dtype=np.uint8)
        self.assertIsNone(content_box([busy]))                                     # a photo, all of it


class Planned(unittest.TestCase):
    def test_fit_is_carried_from_frame_marks_and_set_on_a_line(self):
        from constructive_media.shorts import edit

        head = "@characters\nA: { persona: a }\n---\n[source talk.mp4]\n"
        with tempfile.TemporaryDirectory() as folder:
            made = edit.plan(write(folder, "A[start:1, end:2]: one\n[frame fit fit:top]\nA[start:2, end:3]: two\n"
                                           "A[start:3, end:4, fit:content]: three\n[frame fit:bottom]\n"
                                           "A[start:4, end:5]: four\n", head))
        self.assertEqual([c["fit"] for c in made["clips"]], ["middle", "top", "content", "bottom"])


def make_slide(path: Path, seconds: float = 4.0) -> Path:
    """A slide: a white box of words in the middle of black, 640x360."""
    from constructive_media import ffmpeg

    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
               "-f", "lavfi", "-i", f"color=c=black:s=640x360:r=24:d={seconds}",
               "-f", "lavfi", "-i", f"sine=frequency=440:sample_rate=48000:duration={seconds}",
               "-vf", "drawbox=x=220:y=150:w=200:h=60:color=white:t=fill,format=yuv420p",
               "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-c:a", "aac", "-shortest", path)
    return path


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class Made(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        make_room(self.root / "talk.mp4")
        make_slide(self.root / "slide.mp4")

    def rgb(self, video, at):
        import numpy as np

        from constructive_media import ffmpeg

        raw = ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", f"{at}", "-i", video, "-frames:v", "1",
                         "-f", "rawvideo", "-pix_fmt", "rgb24", "-", binary=True).stdout
        found = ffmpeg.probe(video)
        return np.frombuffer(raw, dtype=np.uint8).reshape(found.height, found.width, 3).astype(int)

    def render(self, body, source="talk.mp4", name="short.mp4"):
        from constructive_media.shorts import edit

        head = f"@characters\nA: {{ persona: a }}\n---\n[source {source}]\n"
        return edit.render(write(self.root, body, head), self.root / name)

    @staticmethod
    def picture_rows(frame):
        """The rows the whole picture is drawn in: where the room's left edge is dark (the blur under it is not)."""
        import numpy as np

        return np.flatnonzero(frame[:, 3].mean(axis=1) < 40)

    def test_captions_go_under_a_picture_in_the_middle_and_top_moves_it_up(self):
        import numpy as np

        told = self.render("[output 4:5 size:360x450]\n[captions card box:#2050d0]\n[frame fit]\n"
                           "A[start:1, end:3]: hello there friend\n[cut]\n"
                           "A[start:3, end:4.5, fit:top]: and up\n")
        early, late = self.rgb(told["output"], 0.8), self.rgb(told["output"], 2.6)
        rows = self.picture_rows(early)
        self.assertAlmostEqual(rows.min(), 124, delta=4)                   # in the middle ...
        blue = np.flatnonzero((np.abs(early - np.array((32, 80, 208))).max(axis=2) < 40).sum(axis=1) > 20)
        self.assertGreater(blue.min(), rows.max())                        # ... the card's box under it, not on it
        top = self.picture_rows(late)
        self.assertLess(top.min(), 40)                                    # high, leaving one band below
        self.assertGreater(450 - top.max(), 200)

    def test_a_written_at_wins(self):
        import numpy as np

        told = self.render("[output 4:5 size:360x450]\n[captions card box:#2050d0 at:0.5]\n[frame fit]\n"
                           "A[start:1, end:3]: hello there friend\n")
        frame = self.rgb(told["output"], 0.8)
        blue = np.flatnonzero((np.abs(frame - np.array((32, 80, 208))).max(axis=2) < 40).sum(axis=1) > 20)
        self.assertLess(abs(blue.mean() - 225), 30)

    def test_content_is_made_bigger(self):
        import numpy as np

        whole = self.render("[output 9:16 size:360x640]\n[captions off]\n[frame fit]\nA[start:0.5, end:2]: one\n",
                            "slide.mp4")
        content = self.render("[output 9:16 size:360x640]\n[captions off]\n[frame fit fit:content]\n"
                              "A[start:0.5, end:2]: one\n", "slide.mp4", "content.mp4")

        def wide(video):
            frame = self.rgb(video, 0.6)
            return int((frame[320].min(axis=1) > 200).sum())

        self.assertAlmostEqual(wide(whole["output"]), 200 * 360 / 640, delta=6)
        self.assertGreater(wide(content["output"]), 2 * 200 * 360 / 640)
        self.assertLessEqual(wide(content["output"]), 360)
        # Around the words, the slide's own black, not its words blurred big behind them.
        frame = self.rgb(content["output"], 0.6)
        self.assertLess(frame[:200].max(), 40)
        self.assertFalse(any("fit:content" in note for note in content["notes"]))

    def test_content_high_leaves_the_band_below_for_the_captions(self):
        import numpy as np

        told = self.render("[output 9:16 size:360x640]\n[captions card box:#2050d0]\n[frame fit fit:content-top]\n"
                           "A[start:0.5, end:2]: one two three\n", "slide.mp4")
        frame = self.rgb(told["output"], 0.6)
        white = np.flatnonzero((frame.min(axis=2) > 200).sum(axis=1) > 20)       # the slide's words, made big
        blue = np.flatnonzero((np.abs(frame - np.array((32, 80, 208))).max(axis=2) < 40).sum(axis=1) > 20)
        self.assertLess(white.max(), 320)                                          # in the top half ...
        self.assertGreater(blue.min(), white.max())                                # ... the card under it
        self.assertGreater(white.max() - white.min(), 60)                          # and bigger than whole


if __name__ == "__main__":
    unittest.main()
