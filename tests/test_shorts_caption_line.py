"""`caption:` on a line: that line's captions in its own style, the rest as the script's `[captions]` says."""

import json
import tempfile
import unittest
from pathlib import Path

from .support import HAVE_FFMPEG
from .test_shorts_edit import HAVE_NUMPY, HAVE_PIL, MadeWithLooks, write

BODY = ("[output 9:16 size:360x640]\n[captions card accent:#c83228 box:#faf5e6]\n[frame centre]\n"
        "A[start:1, end:3]: hello there friend\n[cut]\n"
        "B[start:3, end:5, caption:chip]: on a chip now\n[cut]\n"
        "A[start:5, end:7, caption:off]: and none at all\n")


class Planned(unittest.TestCase):
    def plan(self, body):
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            return edit.plan(write(folder, body))

    def test_each_line_has_its_own_style_or_the_scripts(self):
        from constructive_media.shorts import edit

        made = self.plan(BODY)
        self.assertEqual([edit.caption_style(made, c) for c in made["clips"]], ["card", "chip", "off"])
        self.assertEqual([c["caption"] for c in made["clips"]], [None, "chip", "off"])

    def test_pieces_and_words_are_those_of_the_lines_asked_for(self):
        from constructive_media.shorts import edit

        made = self.plan("[captions pop]\nA[start:1, end:3]: one two three four\n[cut]\n"
                         "B[start:3, end:5, caption:lines]: five six seven eight nine\n")
        first, second = made["clips"]
        pieces = edit.caption_pieces(made, [first])
        self.assertEqual([p[2] for p in pieces], ["one two three", "four"])                # pop: three at a time
        pieces = edit.caption_pieces(made, [second], "lines")
        self.assertEqual([p[2] for p in pieces], ["five six seven eight nine"])            # lines: up to eight
        words = edit.caption_words(made, [second], "chip")
        self.assertTrue(words)
        self.assertTrue(all(w.start >= second["at"] - 1e-6 for w in words))


@unittest.skipUnless(HAVE_PIL, "Pillow is needed")
class Shaded(unittest.TestCase):
    def test_the_shade_is_under_only_the_stretches_given(self):
        from PIL import Image

        from constructive_media.shorts import overlay_track

        under = Image.new("RGBA", (40, 40), (0, 0, 0, 160))
        with tempfile.TemporaryDirectory() as work:
            plan = overlay_track([], 6.0, (40, 40), Path(work), under=under, shaded=[(2.0, 4.0)])
            listed = [line.split("'")[1] for line in plan.read_text().splitlines() if line.startswith("file")]
            durations = [float(line.split()[1]) for line in plan.read_text().splitlines()
                         if line.startswith("duration")]
            alphas = [Image.open(p).getpixel((5, 5))[3] for p in listed[:3]]
        self.assertEqual(durations, [2.0, 2.0, 2.0])
        self.assertEqual(alphas, [0, 160, 0])


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class Made(unittest.TestCase):
    # The same recording and helpers as the looks' tests, without running those tests again here.
    setUp, rgb, render = MadeWithLooks.setUp, MadeWithLooks.rgb, MadeWithLooks.render
    near = staticmethod(MadeWithLooks.near)

    def test_a_line_in_its_own_style_and_one_with_none(self):
        told = self.render(BODY)
        self.assertEqual(told["captions"], "card")
        self.assertEqual(told["captioned"], [{"line": 11, "style": "chip"}, {"line": 13, "style": "off"}])
        json.dumps(told)
        card, chip, none = (self.rgb(told["output"], at) for at in (1.0, 3.0, 5.0))
        lower = (400, 500)
        self.assertGreater(self.near(card, (250, 245, 230), lower), 2000)        # the card's box
        self.assertLess(self.near(chip, (250, 245, 230), lower),                   # no box on the chip line,
                        self.near(card, (250, 245, 230), lower) / 2)                # only its white words
        self.assertGreater(self.near(chip, (200, 50, 40), lower), 100)           # its chip, in the accent
        self.assertLess(chip[600:630].mean(), card[600:630].mean() - 20)         # the chip line's bottom, shaded
        self.assertLess(self.near(none, (250, 245, 230), lower), 50)             # none on the last line
        self.assertLess(self.near(none, (200, 50, 40), lower), 50)

    def test_no_captions_wins_over_a_lines_own(self):
        told = self.render(BODY, captions=False)
        self.assertEqual((told["captions"], told["captioned"]), ("off", []))

    def test_a_line_shows_captions_in_a_short_with_none(self):
        told = self.render("[output 9:16 size:360x640]\n[captions off]\n[frame centre]\n"
                           "A[start:1, end:3]: hello there friend\n[cut]\n"
                           "B[start:3, end:5, caption:card]: one on a card\n")
        plain, card = self.rgb(told["output"], 1.0), self.rgb(told["output"], 3.0)
        self.assertLess(self.near(plain, (255, 255, 255), (400, 500), within=10), 50)
        self.assertGreater(self.near(card, (255, 255, 255), (400, 500), within=10), 2000)


if __name__ == "__main__":
    unittest.main()
