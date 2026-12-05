"""A show's look kept in a file, pictures laid over a short, and many shorts made at once.

Looks and overlays are worked out from made-up scripts; the shorts are made from a generated recording (the one
`test_shorts_edit` makes) with a generated picture laid over them, and measured.
"""

import importlib.util
import tempfile
import unittest
from pathlib import Path

from .support import HAVE_FFMPEG
from .test_shorts_edit import HEAD, make_room

HAVE_PIL = importlib.util.find_spec("PIL") is not None
HAVE_NUMPY = importlib.util.find_spec("numpy") is not None

LOOK = """# a made-up show's look
[captions card accent:#285ac8 box:#faf5e6 font:fonts/Example-Black.ttf]
[names for:2 at:0.1 accent:#c83228]
[overlay marks/logo.png at:top-right size:0.2 opacity:0.8]
"""


def square(path, rgba=(40, 200, 90, 255), size=(40, 40)):
    """A picture of one colour, with a clear border a quarter of its size, as a logo is."""
    from PIL import Image

    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    picture = Image.new("RGBA", size, (0, 0, 0, 0))
    w, h = size
    picture.paste(Image.new("RGBA", (w // 2, h // 2), rgba), (w // 4, h // 4))
    picture.save(path)
    return path


class Folder(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def script(self, body, name="shorts/short.conv", head=HEAD):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(head + body, encoding="utf-8")
        return path

    def look(self, text=LOOK, name="looks/show.look"):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        (path.parent / "fonts").mkdir(exist_ok=True)
        (path.parent / "fonts" / "Example-Black.ttf").write_bytes(b"made up")
        (path.parent / "marks").mkdir(exist_ok=True)
        (path.parent / "marks" / "logo.png").write_bytes(b"made up")
        return path


class LookFiles(Folder):
    def plan(self, body):
        from constructive_media.shorts import edit

        return edit.plan(self.script(body))

    def test_a_look_is_read_where_it_is_written_and_its_paths_from_its_folder(self):
        self.look()
        made = self.plan("[look ../looks/show.look]\n[name Jo Example | Host]\nA[start:1, end:3]: one two\n")
        folder = (self.root / "looks").resolve()
        self.assertEqual(made["captions"], {"style": "card", "highlight": "#285ac8", "box": "#faf5e6",
                                            "font": str(folder / "fonts" / "Example-Black.ttf")})
        self.assertEqual(made["names"], [{"title": "Jo Example", "subtitle": "Host", "for": 2, "at": 0.1,
                                          "accent": "#c83228", "from": 0.0}])
        [laid] = made["overlays"]
        self.assertEqual((laid["file"], laid["at"], laid["size"], laid["opacity"], laid["from"], laid["until"]),
                         (str(folder / "marks" / "logo.png"), "top-right", 0.2, 0.8, 0.0, 2.0))
        self.assertEqual(made["looks"], [str(folder / "show.look")])

    def test_marks_after_the_look_win(self):
        self.look()
        made = self.plan("[look ../looks/show.look]\n[captions chip accent:#1e1e1e]\n[names for:1]\n"
                         "[overlay off]\n[name Jo | Host at:upper]\nA[start:1, end:3]: one two\n")
        self.assertEqual((made["captions"]["style"], made["captions"]["highlight"], made["captions"]["box"]),
                         ("chip", "#1e1e1e", "#faf5e6"))                  # the style and accent changed, the box kept
        self.assertEqual({k: made["names"][0][k] for k in ("for", "at", "accent")},
                         {"for": 1, "at": "upper", "accent": "#c83228"})
        self.assertEqual(made["overlays"], [])                            # ended where it began

    def test_a_mark_before_the_look_gives_way_to_it(self):
        self.look()
        made = self.plan("[captions pop accent:#1e1e1e]\n[look ../looks/show.look]\nA[start:1, end:3]: one two\n")
        self.assertEqual((made["captions"]["style"], made["captions"]["highlight"]), ("card", "#285ac8"))

    def test_what_is_wrong_in_a_look_names_the_file_and_the_line(self):
        from constructive_media.shorts import edit

        line = "A[start:1, end:3]: one two\n"
        with self.assertRaisesRegex(edit.EditError, r"short\.conv, line 6: \[look \.\./looks/none\.look\]: no such"):
            self.plan("[look ../looks/none.look]\n" + line)
        cases = {
            "[captions card]\n[frame zoom:1.2]\n": r"show\.look, line 2: \[frame\] doesn't go in a look",
            "# a look\n\nA[start:1, end:2]: words\n": r"show\.look, line 3: a look holds marks only",
            "[captions card acent:#285ac8]\n": r"(?s)show\.look: 1 problem.*line 1.*Did you mean `accent`",
            "[look other.look]\n": r"show\.look, line 1: \[look\] doesn't go in a look",
            "[names font:fonts/None.ttf]\n": r"show\.look, line 1: font:fonts/None\.ttf: no such font file",
            "[overlay marks/none.png]\n": r"show\.look, line 1: \[overlay marks/none\.png\]: no such picture",
        }
        for text, said in cases.items():
            with self.subTest(text=text):
                self.look(text)
                with self.assertRaisesRegex(edit.EditError, said):
                    self.plan("[look ../looks/show.look]\n" + line)

    def test_a_font_given_for_the_captions_takes_the_place_of_a_missing_one(self):
        from constructive_media.shorts import edit

        body = "[captions card font:fonts/None.ttf]\n[name Jo]\nA[start:1, end:3]: one two\n"
        with self.assertRaisesRegex(edit.EditError, r"short\.conv, line 6: font:fonts/None\.ttf: no such font file"):
            self.plan(body)
        given = self.root / "Given.ttf"
        given.write_bytes(b"made up")
        made = edit.plan(self.script(body), font=given)
        self.assertEqual(made["captions"]["font"], str(given))
        with self.assertRaisesRegex(edit.EditError, r"line 6: font:fonts/None\.ttf"):    # a name card's is its own
            edit.plan(self.script("[names font:fonts/None.ttf]\nA[start:1, end:3]: one two\n"), font=given)

    def test_a_script_finds_its_own_files_from_its_folder(self):
        from constructive_media.shorts import edit

        (self.root / "shorts" / "fonts").mkdir(parents=True)
        (self.root / "shorts" / "fonts" / "Example.ttf").write_bytes(b"made up")
        (self.root / "shorts" / "logo.png").write_bytes(b"made up")
        made = self.plan("[captions pop font:fonts/Example.ttf]\n[overlay logo.png]\n"
                         "[name Jo font:\"Example Sans\"]\nA[start:1, end:3]: one two\n")
        folder = (self.root / "shorts").resolve()
        self.assertEqual(made["captions"]["font"], str(folder / "fonts" / "Example.ttf"))
        self.assertEqual(made["overlays"][0]["file"], str(folder / "logo.png"))
        self.assertEqual(made["names"][0]["font"], "Example Sans")                # a font's name is left alone
        with self.assertRaisesRegex(edit.EditError, r"short\.conv, line 6: \[overlay gone\.png\]: no such picture"):
            self.plan("[overlay gone.png]\nA[start:1, end:3]: one two\n")


class Overlays(Folder):
    def plan(self, body):
        from constructive_media.shorts import edit

        (self.root / "shorts").mkdir(parents=True, exist_ok=True)
        for name in ("a.png", "b.png", "c.png"):
            (self.root / "shorts" / name).write_bytes(b"made up")
        return edit.plan(self.script(body))

    def test_an_overlay_shows_from_where_it_is_written_until_its_time_the_end_or_off(self):
        made = self.plan("[overlay a.png]\nA[start:1, end:3]: one two three four\n[cut]\n"
                         "[overlay b.png for:1 at:bottom-left]\n"
                         "B[start:6, end:8]: five <overlay c.png at:0.5,0.25> six <overlay off> seven\n")
        laid = {Path(o["file"]).name: (o["from"], o["until"]) for o in made["overlays"]}
        self.assertEqual(laid["a.png"][0], 0.0)
        self.assertEqual(laid["b.png"], (2.0, 3.0))
        self.assertGreater(laid["c.png"][0], 2.0)                          # from "six"
        self.assertAlmostEqual(laid["a.png"][1], laid["c.png"][1], places=3)    # both ended at "seven"
        self.assertLess(laid["c.png"][1], made["seconds"])
        self.assertEqual(next(o for o in made["overlays"] if o["file"].endswith("c.png"))["at"], {"x": 0.5, "y": 0.25})

    def test_an_off_written_before_an_overlay_leaves_it_be(self):
        made = self.plan("[overlay off]\n[overlay a.png]\nA[start:1, end:3]: one two\n")
        self.assertEqual([(o["from"], o["until"]) for o in made["overlays"]], [(0.0, 2.0)])


@unittest.skipUnless(HAVE_PIL, "Pillow is needed")
class Still(Folder):
    def test_a_picture_goes_in_a_corner_at_its_size_and_opacity(self):
        from constructive_media import captions

        logo = square(self.root / "logo.png", size=(100, 50))
        laid = captions.still(400, 800, logo, at="top-right", size=0.25)
        box = laid.getbbox()                                  # the coloured middle of a 100x50 picture, 100 wide
        self.assertEqual((box[2] - box[0], box[3] - box[1]), (50, 25))
        margin = round(400 * captions.MARGIN)
        self.assertEqual((box[2], box[1]), (400 - margin - 25, margin + 12))
        self.assertEqual(laid.getpixel((box[0] + 5, box[1] + 5)), (40, 200, 90, 255))
        faint = captions.still(400, 800, logo, at="bottom-left", size=0.25, opacity=0.5)
        box = faint.getbbox()
        self.assertEqual((box[0], box[3]), (margin + 25, 800 - margin - 13))
        self.assertAlmostEqual(faint.getpixel((box[0] + 5, box[1] + 5))[3], 128, delta=1)
        placed = captions.still(400, 800, logo, at={"x": 0.5, "y": 0.5}, size=0.25)
        self.assertEqual(placed.getbbox(), (175, 387, 225, 412))
        kept_in = captions.still(400, 800, logo, at=(1.0, 0.0), size=0.25)
        self.assertEqual(kept_in.getbbox()[2], 375)            # its middle asked at the edge: kept inside

    def test_a_file_that_is_no_picture_is_said(self):
        from constructive_media import captions

        (self.root / "not.png").write_bytes(b"made up")
        with self.assertRaisesRegex(captions.CaptionError, r"not\.png: not a picture"):
            captions.still(400, 800, self.root / "not.png")
        with self.assertRaises(captions.CaptionError):
            captions.still(400, 800, square(self.root / "logo.png"), size=0)


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class Made(Folder):
    def setUp(self):
        super().setUp()
        (self.root / "shorts").mkdir()
        make_room(self.root / "shorts" / "talk.mp4")

    def rgb(self, video, at):
        import numpy as np

        from constructive_media import ffmpeg

        raw = ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", f"{at}", "-i", video, "-frames:v", "1",
                         "-f", "rawvideo", "-pix_fmt", "rgb24", "-", binary=True).stdout
        found = ffmpeg.probe(video)
        return np.frombuffer(raw, dtype=np.uint8).reshape(found.height, found.width, 3).astype(int)

    @staticmethod
    def near(picture, rgb, within=40):
        import numpy as np

        return int((np.abs(picture - np.array(rgb)).max(axis=2) < within).sum())

    def test_a_look_with_an_overlay_is_laid_over_the_short(self):
        from constructive_media.shorts import edit

        square(self.root / "looks" / "marks" / "logo.png", rgba=(230, 30, 200, 255))
        look = self.root / "looks" / "show.look"
        look.write_text("[captions off]\n[overlay marks/logo.png at:top-right size:0.25 for:1]\n", encoding="utf-8")
        told = edit.render(self.script("[output 9:16 size:360x640]\n[look ../looks/show.look]\n[frame centre]\n"
                                       "A[start:1, end:3]: hello there friend\n"),
                           self.root / "shorts" / "short.mp4")
        self.assertEqual((told["overlays"], told["looks"]), (1, [str(look.resolve())]))
        early, late = self.rgb(told["output"], 0.5), self.rgb(told["output"], 1.5)
        corner = (slice(0, 120), slice(240, 360))
        self.assertGreater(self.near(early[corner], (230, 30, 200)), 1000)   # a 45-pixel square, top right
        self.assertLess(self.near(late[corner], (230, 30, 200)), 20)         # gone after for:1
        self.assertLess(self.near(early[:, :240], (230, 30, 200)), 20)       # and nowhere else

    def test_many_shorts_at_once_each_beside_its_script(self):
        from .test_cli import run

        body = "[output 1:1 size:240x240]\n[captions off]\n[frame centre]\nA[start:1, end:2]: one\n"
        one = self.script(body, "shorts/one.conv")
        two = self.script(body, "shorts/two.conv")
        broken = self.script("[output 1:1 size:240x240]\n[look ../looks/none.look]\nA[start:1, end:2]: one\n",
                             "shorts/broken.conv")
        status, out, err = run("shorts", "render", str(one), str(broken), str(two), "--preview")
        self.assertEqual(status, 1, err)
        lines = out.strip().splitlines()
        self.assertEqual(len(lines), 3, out)
        self.assertTrue(lines[0].startswith(str(one.with_suffix(".mp4"))), out)
        self.assertIn("small copy one.small.mp4", lines[0])
        self.assertTrue(lines[1].startswith(f"{broken}: failed:"), out)
        self.assertTrue(two.with_suffix(".mp4").is_file())                  # the one after the failure was made
        self.assertFalse(broken.with_suffix(".mp4").exists())
        from constructive_media import ffmpeg

        self.assertEqual(ffmpeg.probe(one.with_name("one.small.mp4")).width, 540)
        self.assertIn("1 of 3 shorts failed", err)

    def test_json_stays_json_when_one_fails(self):
        import json

        from .test_cli import run

        one = self.script("[output 1:1 size:240x240]\n[captions off]\n[frame centre]\nA[start:1, end:2]: one\n",
                          "shorts/one.conv")
        broken = self.script("[look ../looks/none.look]\nA[start:1, end:2]: one\n", "shorts/broken.conv")
        status, out, err = run("shorts", "render", str(one), str(broken), "--json")
        self.assertEqual(status, 1, err)
        told = json.loads(out)
        self.assertEqual(told[0]["output"], str(one.with_suffix(".mp4")))
        self.assertIn("no such file", told[1]["error"])
        self.assertIn(f"{broken}: failed:", err)

    def test_shorts_that_would_be_written_over_each_other_are_refused_before_any_is_made(self):
        from .test_cli import run

        body = "[output 1:1 size:240x240]\n[captions off]\n[frame centre]\nA[start:1, end:2]: one\n"
        one, two = self.script(body, "shorts/one.conv"), self.script(body, "shorts/two.conv")
        out = self.root / "out"
        status, _, err = run("shorts", "render", str(one), f"{out}.small.mp4", str(two), f"{out}.mp4", "--preview")
        self.assertNotEqual(status, 0)
        self.assertIn("would both be written to", err)
        self.assertEqual(list(self.root.glob("*.mp4")), [])
        status, _, err = run("shorts", "render", str(one), f"{out}.mp4", str(two), f"{out}.mp4")
        self.assertIn("would both be written to", err)

    def test_a_folder_of_scripts_and_a_named_target(self):
        from .test_cli import run

        body = "[output 1:1 size:240x240]\n[captions off]\n[frame centre]\nA[start:1, end:2]: one\n"
        one = self.script(body, "shorts/one.conv")
        self.script(body, "shorts/one.before.conv")
        # No slides to read: what the render says of them is a line of its own.
        status, out, err = run("shorts", "render", str(self.root / "shorts"), "--no-screen")
        self.assertEqual(status, 0, err)
        self.assertEqual(len(out.strip().splitlines()), 1, out)               # one short, one line
        self.assertTrue(one.with_suffix(".mp4").is_file())
        self.assertFalse((self.root / "shorts" / "one.before.mp4").exists())
        status, out, err = run("shorts", "render", str(one), str(self.root / "named.mp4"))
        self.assertEqual(status, 0, err)
        self.assertTrue((self.root / "named.mp4").is_file())
        status, _, err = run("shorts", "render", str(self.root / "named.mp4"))
        self.assertNotEqual(status, 0)
        self.assertIn("comes right after the script", err)


if __name__ == "__main__":
    unittest.main()
