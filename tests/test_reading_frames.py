"""The words on the screen in a video: frames read and kept, and money on a slide warned of in a short.

No model runs here. The video is flat colours made by ffmpeg; the reader is a stand-in that "reads" a red frame as
a slide with a sum of money on it and any other as a slide without.
"""

import tempfile
import unittest
from pathlib import Path

from constructive_media.reading import Reading, ReadingError
from tests.support import make_video, needs_ffmpeg, settings_in

#: What the stand-in reads on a red slide and on any other.
RED, OTHER = "Revenue\nA $161 billion market", "Thank you"


class SlideReader:
    """Reads a red frame as a slide about money, anything else as a closing slide, and counts what it was asked."""

    name, model, recipe = "stand-in", "slides", ""

    def __init__(self, fails=False):
        self.asked, self.fails = 0, fails

    def read(self, picture):
        from PIL import Image

        self.asked += 1
        if self.fails:
            raise ReadingError("the reader is not installed")
        with Image.open(picture) as frame:
            r, g, b = frame.convert("RGB").resize((1, 1)).getpixel((0, 0))
        return Reading(RED if r > 150 and g < 100 else OTHER, (), self.name, self.model)


@needs_ffmpeg
class OnScreenTest(unittest.TestCase):
    def setUp(self):
        try:
            import PIL  # noqa: F401
        except ImportError:
            self.skipTest("needs pillow")
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.folder)
        # Red for a second, dark green for a second, pale blue for a second.
        self.video = make_video(self.folder / "talk.mp4")
        self.settings = settings_in(self.folder / "home")

    def test_each_moment_is_read_once_and_kept(self):
        from constructive_media.reading import frames

        reader = SlideReader()
        got = frames.on_screen(self.video, [0.5, 1.5, 9.0], reader=reader, settings=self.settings)
        self.assertEqual([g.text if g else None for g in got], [RED, OTHER, None])
        self.assertEqual(reader.asked, 2)
        again = frames.on_screen(self.video, [0.5, 1.5], reader=reader, settings=self.settings)
        self.assertEqual([g.text for g in again], [RED, OTHER])
        self.assertEqual(reader.asked, 2)

    def script(self, *lines):
        script = self.folder / "short.conv"
        script.write_text("@characters\nA: { persona: a }\n---\n[source talk.mp4]\n" + "".join(lines), encoding="utf-8")
        return script

    def test_a_short_is_warned_of_money_on_a_slide_that_nobody_says(self):
        from constructive_media.shorts import money_notes, screen_notes

        script = self.script("A[start:0.1, end:0.9]: This is where we are.\n",
                             "A[start:1.1, end:1.9]: That is all from us.\n")
        self.assertEqual(money_notes(script), [])
        notes = screen_notes(script, reader=SlideReader(), settings=self.settings)
        self.assertEqual(len(notes), 1)
        self.assertIn("line 5 (A) shows \"$161 billion\" on screen: money (a sum of money)", notes[0])

    def test_one_slide_held_over_two_lines_is_warned_of_once(self):
        from constructive_media.shorts import screen_notes

        script = self.script("A[start:0.1, end:0.4]: This is where we are.\n",
                             "A[start:0.5, end:0.9]: And where we are going.\n")
        self.assertEqual(len(screen_notes(script, reader=SlideReader(), settings=self.settings)), 1)

    def test_a_reader_whose_model_is_not_here_reads_nothing_and_fetches_nothing(self):
        from constructive_media.shorts import screen_notes

        script = self.script("A[start:0.1, end:0.9]: This is where we are.\n")
        reader = SlideReader()
        reader.ready = lambda: False
        (note,) = screen_notes(script, reader=reader, settings=self.settings)
        self.assertIn("the reader's model is not here yet", note)
        self.assertEqual(reader.asked, 0)

    def test_the_built_in_reader_is_ready_only_with_its_models_here(self):
        from constructive_media.reading.onnx import KNOWN, OnnxReader

        reader = OnnxReader(settings=self.settings)
        self.assertFalse(reader.ready())
        folder = self.settings.models_dir / "reading" / reader.model
        folder.mkdir(parents=True)
        for name in KNOWN[reader.model].files:
            (folder / name).write_bytes(b"")
        self.assertTrue(reader.ready())

    def test_slides_that_cannot_be_read_are_said_in_one_note_and_never_stop_the_short(self):
        from constructive_media.shorts import screen_notes

        script = self.script("A[start:0.1, end:0.9]: This is where we are.\n")
        (note,) = screen_notes(script, reader=SlideReader(fails=True), settings=self.settings)
        self.assertIn("the slides were not read (the reader is not installed)", note)


if __name__ == "__main__":
    unittest.main()
