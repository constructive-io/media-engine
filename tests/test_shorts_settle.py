"""A line's first settled frame held while a slide fades in under it (`[cut settle]`, `settle:` on a line).

The recording is dark until 2 s, fades up to grey over 0.4 s, and holds there; a tone plays throughout.
"""

import importlib.util
import tempfile
import unittest
from pathlib import Path

from .support import HAVE_FFMPEG

HAVE_PIL = importlib.util.find_spec("PIL") is not None
HAVE_NUMPY = importlib.util.find_spec("numpy") is not None

HEAD = "@characters\nA: { persona: a }\n---\n[source film.mp4]\n[output 1:1 size:360x360]\n[captions off]\n[frame fit]\n"


def write(folder, body):
    script = Path(folder) / "short.conv"
    script.write_text(HEAD + body, encoding="utf-8")
    return script


class Plans(unittest.TestCase):
    def plan(self, body):
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            return edit.plan(write(folder, body))

    def test_a_line_settles_as_it_says_else_as_the_join_before_it_says(self):
        made = self.plan("A[start:1, end:3, settle:auto]: one\n[cut settle:0.5]\nA[start:10, end:12]: two\n"
                         "[cut settle]\nA[start:20, end:22, settle:no]: three\n[join dissolve settle]\n"
                         "A[start:30, end:32, settle:0.25]: four\n[cut]\nA[start:40, end:42]: five\n")
        self.assertEqual([c["settle"] for c in made["clips"]], ["auto", 0.5, None, 0.25, None])

    def test_a_join_keeps_its_kind_with_settle(self):
        made = self.plan("A[start:1, end:3]: one\n[join dissolve for:0.4 settle]\nA[start:10, end:12]: two\n")
        self.assertEqual(made["clips"][1]["join"]["kind"], "dissolve")
        self.assertEqual(made["clips"][1]["overlap"], 0.4)


def make_film(path: Path) -> Path:
    from constructive_media import ffmpeg

    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
               "-f", "lavfi", "-i", "nullsrc=s=320x180:r=30:d=8",
               "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=8",
               "-vf", "geq=lum='20+180*clip((T-2)/0.4\\,0\\,1)':cb=128:cr=128,format=yuv420p",
               "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-c:a", "aac", "-shortest", path)
    return path


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class Made(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.film = make_film(self.root / "film.mp4")

    def brightness(self, video, at):
        import numpy as np

        from constructive_media import ffmpeg

        raw = ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", f"{at}", "-i", video, "-frames:v", "1",
                         "-vf", "crop=iw/4:ih/4", "-f", "rawvideo", "-pix_fmt", "gray", "-", binary=True).stdout
        return float(np.frombuffer(raw, dtype=np.uint8).mean())

    def test_the_picture_is_found_to_settle_after_its_fade(self):
        from constructive_media.shorts import edit

        self.assertAlmostEqual(edit.settles(self.film, 2.0), 0.47, delta=0.1)
        self.assertEqual(edit.settles(self.film, 5.0), 0.0)                   # still: nothing to wait for

    def test_the_settled_frame_is_held_under_the_line_and_the_rest_plays_on(self):
        from constructive_media import ffmpeg
        from constructive_media.shorts import edit

        plain = edit.render(write(self.root, "A[start:2, end:4]: one two\n"), self.root / "plain.mp4")
        self.assertLess(self.brightness(plain["output"], 0.05), 60)            # opens on the fade, dark
        self.assertEqual(plain["settled"], [])
        held = edit.render(write(self.root, "A[start:2, end:4, settle:auto]: one two\n"), self.root / "held.mp4")
        self.assertGreater(self.brightness(held["output"], 0.05), 170)         # opens on the settled frame
        self.assertEqual(held["settled"][0]["how"], "found")
        self.assertAlmostEqual(held["settled"][0]["held"], 0.47, delta=0.1)
        self.assertAlmostEqual(ffmpeg.probe(held["output"]).duration_s, 2.0, delta=0.1)   # as long: the sound as is
        self.assertGreater(self.brightness(held["output"], 1.5), 170)

    def test_a_set_time_is_held_and_never_more_than_half_the_line(self):
        from constructive_media.shorts import edit

        told = edit.render(write(self.root, "A[start:1, end:2.5]: one\n[cut settle:3]\nA[start:2, end:3]: two\n"),
                           self.root / "set.mp4")
        self.assertEqual(told["settled"], [{"line": 10, "held": 0.5, "how": "as written"}])
        self.assertGreater(self.brightness(told["output"], 1.55), 170)           # line two opens on its 0.5 s frame


if __name__ == "__main__":
    unittest.main()
