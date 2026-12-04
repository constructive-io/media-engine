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


class Written(unittest.TestCase):
    """Words heard, spelt as the script spells them."""

    def heard(self, *spoken):
        return [{"start": round(0.5 * k, 3), "end": round(0.5 * k + 0.4, 3), "text": word}
                for k, word in enumerate(spoken)]

    def test_words_heard_as_written_keep_their_times_and_take_the_scripts_spelling(self):
        from constructive_media.captions import as_written

        timed = as_written(self.heard("the", "lantern", "is", "lit"), "The lantern is lit.")
        self.assertEqual([w["text"] for w in timed], ["The", "lantern", "is", "lit."])
        self.assertEqual([(w["start"], w["end"]) for w in timed], [(0.0, 0.4), (0.5, 0.9), (1.0, 1.4), (1.5, 1.9)])

    def test_a_word_heard_another_way_shares_the_time_of_what_was_heard_for_it(self):
        from constructive_media.captions import as_written

        timed = as_written(self.heard("our", "c", "v", "s", "s", "score", "fell", "nineteen", "x"),
                           "Our CVSS score fell 19x.")
        self.assertEqual([w["text"] for w in timed], ["Our", "CVSS", "score", "fell", "19x."])
        self.assertEqual((timed[1]["start"], timed[1]["end"]), (0.5, 2.4))      # all four letters
        self.assertEqual((timed[4]["start"], timed[4]["end"]), (3.5, 4.4))      # both words

    def test_a_word_not_heard_goes_with_the_one_before_and_a_word_not_written_is_dropped(self):
        from constructive_media.captions import as_written

        timed = as_written(self.heard("mind", "step", "um"), "Mind the step.")
        self.assertEqual([w["text"] for w in timed], ["Mind", "the", "step."])
        self.assertEqual(timed[0]["start"], 0.0)
        self.assertEqual(timed[1]["end"], 0.4)                 # "the" shares the time of "mind"
        self.assertLess(timed[0]["end"], timed[1]["end"])
        self.assertEqual((timed[2]["start"], timed[2]["end"]), (0.5, 0.9))
        # At the start, a word not heard goes with the one after it.
        timed = as_written(self.heard("lantern"), "The lantern.")
        self.assertEqual([(w["text"], w["start"]) for w in timed][0], ("The", 0.0))
        self.assertEqual(timed[-1]["end"], 0.4)

    def test_nothing_heard_spreads_the_words_over_the_line_or_gives_none(self):
        from constructive_media.captions import as_written

        timed = as_written([], "Go now", seconds=1.2)
        self.assertEqual([(w["text"], w["start"], w["end"]) for w in timed], [("Go", 0.0, 0.48), ("now", 0.48, 1.2)])   # by their letters
        self.assertEqual(as_written([], "Go now"), [])
        self.assertEqual(as_written(self.heard("go"), "   "), [])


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


def colours(picture, opaque=True):
    """How many pixels of each colour a picture has: only the solid ones, unless asked."""
    raw = picture.tobytes()
    counted = {}
    for i in range(0, len(raw), 4):
        if opaque and raw[i + 3] != 255:
            continue
        key = tuple(raw[i:i + 3]) if opaque else tuple(raw[i:i + 4])
        counted[key] = counted.get(key, 0) + 1
    return counted


def lit_box(picture, rgb):
    """The smallest box holding every solid pixel of one colour: (left, top, right, bottom)."""
    xs, ys = [], []
    width = picture.width
    raw = picture.tobytes()
    for i in range(0, len(raw), 4):
        if raw[i + 3] == 255 and tuple(raw[i:i + 3]) == rgb:
            xs.append(i // 4 % width)
            ys.append(i // 4 // width)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


ACCENT, ACCENT_HEX = (40, 90, 200), "#285AC8"     # a made-up blue, dark enough for white on it
BOX, BOX_HEX = (250, 245, 230), "#FAF5E6"


@unittest.skipUnless(HAVE_PILLOW, "Pillow is needed")
class Looks(unittest.TestCase):
    """The `card` and `chip` styles, the shade under them and the name card: where each is and in what colours."""

    def test_the_styles_defaults_and_their_mistakes(self):
        from constructive_media import captions

        card, chip = captions.look(1080, 1920, style="card"), captions.look(1080, 1920, style="chip")
        self.assertEqual((card.at, chip.at), (0.70, 0.70))                 # the lower third, above an app's buttons
        self.assertEqual((card.colour, chip.colour), (captions.INK, captions.WHITE))
        self.assertEqual((card.highlight, chip.highlight), (captions.YELLOW, captions.YELLOW))
        self.assertEqual((card.shade, chip.shade), (0.0, captions.SHADE))   # shaded under chip only
        self.assertEqual(captions.look(1080, 1920, style="chip", shade=False).shade, 0.0)
        self.assertEqual(captions.look(1080, 1920, style="card", shade=True).shade, captions.SHADE)
        self.assertEqual(captions.look(1080, 1920, style="card", at="upper").at, 0.16)
        self.assertEqual(captions.look(1080, 1920, at=0.4).at, 0.4)         # pop goes where it is put too
        self.assertIsNone(captions.look(1080, 1920).at)
        # A position asked for is kept by card and chip too; `at` wins over it.
        self.assertEqual(captions.look(1080, 1920, style="card", position="upper").at, 0.16)
        self.assertEqual(captions.look(1080, 1920, style="chip", position="middle").at, 0.50)
        self.assertEqual(captions.look(1080, 1920, style="chip", position="middle", at=0.3).at, 0.3)
        self.assertEqual(captions.look(1080, 1920, style="card", position="upper").position, "upper")
        for wrong in ({"style": "fancy"}, {"at": 1.5}, {"at": "side"}, {"shade": 2}, {"box": "white"}):
            with self.subTest(wrong=wrong), self.assertRaises(captions.CaptionError):
                captions.look(1080, 1920, **wrong)

    def test_card_and_chip_show_a_few_words_with_the_one_being_said(self):
        from constructive_media import captions

        said = [{"start": k * 0.4, "end": k * 0.4 + 0.35, "text": t}
                for k, t in enumerate("a remarkably lengthy sentence goes here".split())]
        shown = captions.captions(said, style="card", max_words=3, max_chars=18)
        self.assertEqual(shown[0].lines, (("a", "remarkably"),))           # a third word would pass 18 letters
        self.assertEqual([c.said for c in shown[:2]], [(0, 0), (0, 1)])
        self.assertTrue(all(len(" ".join(c.lines[0])) <= 18 for c in shown))

    def test_a_card_is_a_box_with_an_accent_block_set_off_behind_it_and_the_said_word_in_the_accent(self):
        from constructive_media import captions

        looks = captions.look(1080, 1920, style="card", highlight=ACCENT_HEX, box=BOX_HEX)
        picture = captions.draw(captions.Caption(0, 1, (("THE", "LONGEST", "WORD"),), (0, 1)), 1080, 1920, looks)
        counted = colours(picture)
        box, block = lit_box(picture, BOX), lit_box(picture, ACCENT)
        self.assertGreater(counted.get((0x11, 0x11, 0x11), 0), 500)                  # the other words, dark
        self.assertAlmostEqual((box[1] + box[3]) / 2, 1920 * 0.70, delta=12)        # its middle at 0.70
        self.assertLessEqual(box[2] - box[0], 1080 * 0.80 + 2 * looks.size * 0.41 + 2)
        self.assertAlmostEqual((box[0] + box[2]) / 2, 540, delta=2)                  # across the middle
        # The block shows to the left of the box and below it, by 20 px at 1080 wide.
        self.assertEqual(block[0], box[0] - 20)
        self.assertEqual(block[3], box[3] + 20)
        # The said word is in the accent, inside the box: more accent than the block's showing edges alone.
        edges = 20 * (box[3] - box[1] + 1) + 20 * (box[2] - box[0] + 1)
        self.assertGreater(counted[ACCENT], edges + 500)
        inside = picture.crop((box[0] + 2, box[1] + 2, box[2] - 2, box[3] - 2))
        self.assertGreater(colours(inside).get(ACCENT, 0), 500)

    def test_a_card_is_in_capitals_unless_told_and_its_box_does_not_jump(self):
        from constructive_media import captions

        looks = captions.look(1080, 1920, style="card", box=BOX_HEX)
        tall = [lit_box(captions.draw(captions.Caption(0, 1, (words,), (0, 0)), 1080, 1920, looks), BOX)
                for words in (("ONE", "TWO"), ("HAT", "MIX"))]
        self.assertEqual(tall[0][3] - tall[0][1], tall[1][3] - tall[1][1])
        made = captions.captions([{"start": 0, "end": 0.3, "text": "quiet"}], style="card", uppercase=True)
        self.assertEqual(made[0].lines, (("QUIET",),))

    def test_a_chip_is_under_the_said_word_and_the_words_have_a_soft_shadow(self):
        from constructive_media import captions

        looks = captions.look(1080, 1920, style="chip", highlight=ACCENT_HEX)
        first = captions.draw(captions.Caption(0, 1, (("first", "second", "third"),), (0, 0)), 1080, 1920, looks)
        last = captions.draw(captions.Caption(0, 1, (("first", "second", "third"),), (0, 2)), 1080, 1920, looks)
        chip_first, chip_last = lit_box(first, ACCENT), lit_box(last, ACCENT)
        self.assertLess(chip_first[2], 540)                    # under the first word, on the left
        self.assertGreater(chip_last[0], 540)                  # under the last, on the right
        self.assertAlmostEqual((chip_first[1] + chip_first[3]) / 2, 1920 * 0.70, delta=looks.size * 0.1)
        self.assertGreater(colours(first).get((255, 255, 255), 0), 1000)                       # white words
        soft = [c for c, n in colours(first, opaque=False).items() if c[:3] == (0, 0, 0) and 0 < c[3] < 170]
        self.assertTrue(soft)                                                                   # a blurred shadow

    def test_a_light_accent_gets_dark_words_on_it(self):
        from constructive_media import captions

        self.assertEqual(captions.readable(captions.WHITE, captions.YELLOW), captions.INK)
        self.assertEqual(captions.readable(captions.WHITE, ACCENT_HEX), captions.WHITE)
        self.assertGreater(captions.contrast("#000000", "#FFFFFF"), 20)
        looks = captions.look(1080, 1920, style="chip")
        picture = captions.draw(captions.Caption(0, 1, (("on", "yellow"),), (0, 1)), 1080, 1920, looks)
        chip = lit_box(picture, (0xFF, 0xD6, 0x0A))
        self.assertGreater(colours(picture.crop(chip)).get((0x11, 0x11, 0x11), 0), 300)

    def test_the_shade_darkens_the_bottom_half_only(self):
        from constructive_media import captions

        dark = captions.shading(100, 400, 0.5)
        self.assertEqual(dark.getpixel((50, 100))[3], 0)
        self.assertEqual(dark.getpixel((50, 199))[3], 0)
        self.assertAlmostEqual(dark.getpixel((50, 399))[3], 128, delta=1)
        self.assertLess(dark.getpixel((50, 230))[3], dark.getpixel((50, 260))[3])
        self.assertEqual(dark.getpixel((50, 399))[:3], (0, 0, 0))

    def test_a_name_card_is_a_slanted_bar_with_a_white_copy_set_off_behind(self):
        from constructive_media import captions

        card = captions.name_card(1080, 1920, "Jo Example", "Host, Example Studio", accent=ACCENT_HEX)
        bar, behind = lit_box(card, ACCENT), lit_box(card, (255, 255, 255))
        self.assertAlmostEqual((bar[1] + bar[3]) / 2, 1920 * 0.16, delta=4)          # upper, by default
        self.assertAlmostEqual(bar[3] - bar[1], 180, delta=1)                                  # tall enough for two lines
        self.assertLess(behind[0], bar[0])                                            # the copy, to the left
        self.assertGreater(behind[3], bar[3])                                         # and below
        # Slanted: the bar's top row starts to the right of its bottom row.
        rows = [[x for x in range(1080) if card.getpixel((x, y))[:3] == ACCENT and card.getpixel((x, y))[3] == 255]
                for y in (bar[1] + 1, bar[3] - 1)]
        self.assertGreater(min(rows[0]), min(rows[1]) + 10)
        # The title in white capitals on it, bigger than the subtitle.
        inside = colours(card.crop((bar[0] + 30, bar[1], bar[2] - 30, bar[3])))
        self.assertGreater(inside.get((255, 255, 255), 0), 2000)
        lower = captions.name_card(1080, 1920, "Jo", None, accent=captions.YELLOW, at=0.9)
        bar = lit_box(lower, (0xFF, 0xD6, 0x0A))
        self.assertAlmostEqual((bar[1] + bar[3]) / 2, 1920 * 0.9, delta=4)
        self.assertGreater(colours(lower.crop(bar)).get((0x11, 0x11, 0x11), 0), 200)  # dark words on yellow
        with self.assertRaises(captions.CaptionError):
            captions.name_card(1080, 1920, "Jo", accent="blue")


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

    def test_card_and_chip_burned_in_and_chip_shaded(self):
        from constructive_media import captions

        bright = self.root / "bright.mp4"
        from constructive_media import ffmpeg

        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                   "color=c=0xE0E0E0:s=240x320:r=10:d=4", "-c:v", "libx264", "-pix_fmt", "yuv420p", bright)
        told = captions.burn(bright, words(), self.root / "chip.mp4", style="chip", highlight=ACCENT_HEX)
        self.assertEqual(told["style"], "chip")
        frame = self.frame(self.root / "chip.mp4", 3.9)      # no words then: the shade alone
        top, bottom = frame[(40 * 240 + 120) * 3], frame[(310 * 240 + 120) * 3]
        self.assertGreater(top, 200)
        self.assertLess(bottom, 120)
        from constructive_media.cli import main

        captions.save_words(words(), self.root / "w.json")
        out = io.StringIO()
        with redirect_stdout(out), redirect_stderr(io.StringIO()):
            code = main(["captions", str(bright), str(self.root / "card.mp4"), "--words", str(self.root / "w.json"),
                         "--style", "card", "--accent", ACCENT_HEX, "--box", BOX_HEX, "--at", "0.5", "--no-shade",
                         "--json"])
        self.assertEqual((code, json.loads(out.getvalue())["style"]), (0, "card"))
        plain = self.frame(self.root / "card.mp4", 3.9)
        self.assertGreater(plain[(310 * 240 + 120) * 3], 200)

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
