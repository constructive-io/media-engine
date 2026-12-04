"""A short's colour: `[grade]` marks, a camera's own grade, a line's `grade:`, a LUT, and in a look file."""

import importlib.util
import tempfile
import unittest
from pathlib import Path

from .support import HAVE_FFMPEG

HAVE_PIL = importlib.util.find_spec("PIL") is not None
HAVE_NUMPY = importlib.util.find_spec("numpy") is not None

HEAD = "@characters\nA: { persona: a }\n---\n[source talk.mp4]\n[output 1:1 size:240x240]\n[captions off]\n"

#: A LUT that swaps red and blue: each corner of the cube, red fastest, gives the colour with the two swapped.
SWAP = "LUT_3D_SIZE 2\n" + "".join(f"{b} {g} {r}\n" for b in (0, 1) for g in (0, 1) for r in (0, 1))


def plan(body, head=HEAD, files=None, **how):
    from constructive_media.shorts import edit

    with tempfile.TemporaryDirectory() as folder:
        for name, text in (files or {}).items():
            (Path(folder) / name).parent.mkdir(parents=True, exist_ok=True)
            (Path(folder) / name).write_text(text, encoding="utf-8")
        script = Path(folder) / "short.conv"
        script.write_text(head + body, encoding="utf-8")
        return edit.plan(script, **how)


class Grades(unittest.TestCase):
    def test_a_grade_holds_changes_and_ends_and_a_line_has_its_own(self):
        from constructive_media.shorts.edit import grade_of

        made = plan("[grade log]\nA[start:0, end:1]: one\n[grade saturation:1.2 warmth:0.2]\nA[start:1, end:2]: two\n"
                    "A[start:2, end:3, grade:off]: three\nA[start:3, end:4, grade:swap.cube]: four\n[grade off]\n"
                    "A[start:4, end:5]: five\nA[start:5, end:6, grade:log]: six\n", files={"swap.cube": SWAP})
        grades = [grade_of(c) for c in made["clips"]]
        self.assertEqual(grades[:3], [{"log": True}, {"log": True, "saturation": 1.2, "warmth": 0.2}, {}])
        self.assertTrue(grades[3]["lut"].endswith("swap.cube") and grades[3]["log"])
        self.assertEqual(grades[4:], [{}, {"log": True}])

    def test_a_camera_of_a_take_has_its_own_grade_over_the_rest(self):
        from constructive_media.shorts.edit import grade_of

        from .test_shorts_take import shoot

        made = shoot()
        head = "@characters\nA: { persona: a }\n---\n[source take:panel-01]\n[captions off]\n"
        planned = plan("[grade log saturation:1.1]\n[grade off camera:CAM2]\n[grade contrast:1.2 camera:cam1]\n"
                       "A[start:5, end:6]: one\nA[start:6, end:7, camera:CAM2]: two\n", head=head, shoot=made)
        one, two = planned["clips"]
        self.assertEqual(grade_of(one, one["seen"]["recording"], made), {"log": True, "saturation": 1.1, "contrast": 1.2})
        self.assertEqual(grade_of(two, two["seen"]["recording"], made), {})

    def test_filters_and_a_lut_that_is_not_there(self):
        from constructive_media.shorts import edit

        self.assertEqual(edit.grading({}), "")
        self.assertEqual(edit.grading({"contrast": 1.2, "saturation": 0.9, "warmth": -1}),
                         "eq=contrast=1.2:saturation=0.9,colorbalance=rs=-0.25:rm=-0.25:rh=-0.25:bs=0.25:bm=0.25:bh=0.25")
        self.assertTrue(edit.grading({"log": True, "lut": "/a:b/x.cube"}).endswith("lut3d=file='/a\\:b/x.cube'"))
        with self.assertRaisesRegex(edit.EditError, "line 7: grade:gone.cube: no such LUT file"):
            plan("A[start:0, end:1, grade:gone.cube]: one\n")

    def test_a_look_holds_a_grade_and_its_lut_is_found_from_the_looks_folder(self):
        from constructive_media.shorts.edit import EditError, grade_of

        made = plan("[look looks/show.look]\nA[start:0, end:1]: one\n",
                    files={"looks/show.look": "[grade log lut:luts/swap.cube]\n", "looks/luts/swap.cube": SWAP})
        grade = grade_of(made["clips"][0])
        self.assertTrue(grade["log"] and grade["lut"].endswith("looks/luts/swap.cube"))
        with self.assertRaisesRegex(EditError, r"show.look, line 1: \[grade lut:gone.cube\]: no such LUT file"):
            plan("[look looks/show.look]\nA[start:0, end:1]: one\n", files={"looks/show.look": "[grade lut:gone.cube]\n"})


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class Made(unittest.TestCase):
    def frame(self, video, at):
        import numpy as np

        from constructive_media import ffmpeg

        raw = ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", f"{at}", "-i", video, "-frames:v", "1",
                         "-f", "rawvideo", "-pix_fmt", "rgb24", "-", binary=True).stdout
        return np.frombuffer(raw, dtype=np.uint8).reshape(240, 240, 3).astype(float)

    def test_a_flat_picture_is_given_contrast_and_a_lut_swaps_its_colours(self):
        from constructive_media import ffmpeg
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            # Flat, as log footage is: a reddish ramp from dull grey to light grey.
            ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                       "nullsrc=s=320x240:r=25:d=3", "-vf",
                       "geq=r='60+X/W*140':g='40+X/W*120':b='40+X/W*120',format=yuv420p",
                       "-c:v", "libx264", "-preset", "ultrafast", "-crf", "10", root / "talk.mp4")
            (root / "swap.cube").write_text(SWAP, encoding="utf-8")
            script = root / "short.conv"
            script.write_text(HEAD + "[frame centre]\nA[start:0, end:1]: one\n[cut]\n[grade log]\nA[start:0, end:1]: two\n"
                              "[cut]\nA[start:0, end:1, grade:swap.cube]: three\n", encoding="utf-8")
            told = edit.render(script, root / "short.mp4")
            plain, graded, swapped = (self.frame(told["output"], at) for at in (0.5, 1.5, 2.5))
        spread = lambda picture: picture[120, 200, :].mean() - picture[120, 40, :].mean()  # noqa: E731
        self.assertGreater(spread(graded), spread(plain) * 1.15)                # more contrast
        self.assertGreater(plain[120, 120, 0], plain[120, 120, 2] + 10)          # red ahead of blue ...
        self.assertGreater(swapped[120, 120, 2], swapped[120, 120, 0] + 10)      # ... and swapped by the LUT
        self.assertEqual([g["line"] for g in told["graded"]], [11, 13])


if __name__ == "__main__":
    unittest.main()
