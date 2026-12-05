"""`media shorts frame`: a hand-picked short's framing written into its script, shot by shot; and slivers, a line
that starts or ends a frame or two from a cut in the recording."""

import importlib.util
import re
import tempfile
import unittest
from pathlib import Path

from .support import HAVE_FFMPEG

HAVE_PIL = importlib.util.find_spec("PIL") is not None
HAVE_NUMPY = importlib.util.find_spec("numpy") is not None


class Slivers(unittest.TestCase):
    def test_a_sliver_at_either_end_is_a_shot_of_its_own_and_a_flash_inside_is_not(self):
        from constructive_media.shorts import shots as shooting

        self.assertEqual(shooting.edges([0.2, 3.0, 3.3, 9.8], 10.0),
                         [(0.0, 0.2), (0.2, 3.0), (3.0, 9.8), (9.8, 10.0)])
        self.assertEqual(shooting.edges([0.01, 5.0], 10.0), [(0.0, 5.0), (5.0, 10.0)])   # under a frame: nothing
        self.assertTrue(shooting.sliver((9.8, 10.0)))
        self.assertFalse(shooting.sliver((3.0, 9.8)))

    @unittest.skipUnless(HAVE_NUMPY, "numpy is needed")
    def test_a_sliver_no_look_fell_in_is_framed_on_its_glimpse_or_shown_whole(self):
        from constructive_media.reframe import Seen
        from constructive_media.shorts import shots as shooting

        def face(x):
            one = Seen(x, 0.3, 0.06, 0.2)
            one.track = 0
            return one

        looks = [[face(0.2)] for _ in range(39)]                           # four a second, up to 9.75 s
        shots = shooting.edges([9.9], 10.0)
        planned = shooting.plan(looks, 4.0, shots, (1920, 1080), (607.5, 1080))
        self.assertEqual((planned[-1].how, planned[-1].start), ("fit", 9.9))   # not framed as the shot before it
        planned = shooting.plan(looks, 4.0, shots, (1920, 1080), (607.5, 1080),
                                glimpses={(9.9, 10.0): [face(0.8)]})
        self.assertEqual(planned[-1].how, "face")
        self.assertAlmostEqual(planned[-1].path[0][1], 0.83, delta=0.02)    # on the face in it

    def test_a_sliver_between_two_lines_played_through_is_the_next_lines_shot(self):
        from constructive_media.shorts import framing
        from constructive_media.shorts.shots import Shot

        one, two, three = Shot(0, 5, "face"), Shot(5, 5.1, "fit"), Shot(0, 4, "face")
        placed = [(10.0, 15.0, one), (15.0, 15.1, two), (15.1, 19.1, three)]
        # The recording cuts at 15.0; 15.1 is only where the second line starts.
        self.assertEqual(framing._joined(placed, [15.0]), [(10.0, 15.0, one), (15.0, 19.1, three)])
        # A sliver at the edge of the whole stretch stays, to be moved onto its cut or framed on its own.
        self.assertEqual(framing._joined(placed[:2], [15.0]), placed[:2])

    def test_a_lines_words_keep_the_marks_before_them(self):
        from constructive_media.shorts import framing

        self.assertEqual(framing._tokens("So <name Jo Example> here we <overlay off> go."),
                         [("So", True), ("<name Jo Example> here", True), ("we", True), ("<overlay off> go.", True)])
        entry = {"tokens": framing._tokens("one two <overlay off>"), "words": ["two"], "first": 1}
        self.assertEqual(framing._words_of(entry), "two <overlay off>")


def make_cuts(path: Path) -> Path:
    """A recording that cuts at 3 s and at 6 s: green, then purple, then green again; a tone throughout."""
    from constructive_media import ffmpeg

    purple = "between(T,3,6)"
    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
               "-f", "lavfi", "-i", "nullsrc=s=640x360:r=25:d=8",
               "-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=8",
               "-vf", f"format=gbrp,geq=r='if({purple},170,30)':g='if({purple},40,170)':b='if({purple},170,60)',"
                      "format=yuv420p",
               "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-g", "25", "-c:a", "aac", "-shortest", path)
    return path


class ByColour:
    """A stand-in face finder: a face on the left of a green picture, on the right of a purple one."""

    name, model = "stand-in", "by-colour"

    def find(self, images, confidence=0.6):
        from PIL import Image

        from constructive_media.faces import Face

        found = []
        for image in images:
            r, g, _ = Image.open(image).convert("RGB").resize((1, 1), Image.Resampling.BOX).getpixel((0, 0))
            found.append([Face(x=0.15 if g > r else 0.75, y=0.3, w=0.1, h=0.22, score=0.9)])
        return found


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class Framed(unittest.TestCase):
    def setUp(self):
        from constructive_media import captions

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        make_cuts(self.root / "talk.mp4")
        words = [("one", 1.1, 1.4), ("two", 1.5, 2.0), ("three", 3.2, 3.5), ("four", 3.5, 3.8),
                 ("five", 6.2, 6.6), ("six", 6.7, 7.2)]
        captions.save_words([{"text": t, "start": a, "end": b} for t, a, b in words], self.root / "talk.words.json")
        self.script = self.root / "short.conv"
        self.script.write_text(
            "@characters\nA: { persona: a }\nB: { persona: b }\n---\n[source talk.mp4]\n[output 9:16]\n"
            "[frame follow:faces]\n"
            "A[start:1, end:3.9, grade:off]: one two <overlay off> three four\n[cut]\n"
            "B[start:5.85, end:7.5]: five six\n[cut]\n"
            "A[start:1, end:2, zoom:1.5]: one two\n", encoding="utf-8")

    def test_lines_are_split_at_the_cut_framed_in_numbers_and_a_sliver_moved_onto_its_cut(self):
        from constructive_media.conv import parse
        from constructive_media.shorts import framing

        told = framing.frame(self.script, finder=ByColour())
        text = self.script.read_text(encoding="utf-8")
        lines = [l for l in text.splitlines() if l[:2] in ("A[", "B[")]
        self.assertEqual(len(lines), 4, text)
        first, second, third, by_hand = lines
        cut = float(re.search(r"end:([\d.]+)", first)[1])
        self.assertAlmostEqual(cut, 3.0, delta=0.09)                              # split at the cut ...
        self.assertTrue(first.startswith("A[start:1.00, end:"), first)
        self.assertIn(", grade:off, follow:centre, zoom:1, offset:-", first)       # its other settings kept
        self.assertTrue(first.endswith("]: one two"), first)                       # ... between the words
        self.assertTrue(second.startswith(f"A[start:{cut:.2f}, end:3.90"), second)
        self.assertIn("offset:0.88/0", second)                                    # the face on the right
        self.assertTrue(second.endswith("]: <overlay off> three four"), second)   # its marks kept with its words
        start = float(re.search(r"start:([\d.]+)", third)[1])
        self.assertAlmostEqual(start, 6.0, delta=0.09)                            # moved onto the cut: no word lost
        self.assertIn("offset:-", third)
        self.assertEqual(by_hand, "A[start:1, end:2, zoom:1.5]: one two")          # framed by hand: as it was
        self.assertIn("# shot 1 of 2", text)
        self.assertTrue((self.root / "short.before.conv").is_file())
        said = {t["line"]: t["what"] for t in told["lines"]}
        self.assertRegex(said[10], r"starts 0\.\d\d s later, on the cut")
        self.assertEqual(said[12], "left as framed by hand")
        parse(text)                                                                # it reads back
        # With --all, the line framed by hand is framed too, and written elsewhere.
        framing.frame(self.root / "short.before.conv", self.root / "out" / "framed.conv", every=True,
                      finder=ByColour())
        framed = (self.root / "out" / "framed.conv").read_text(encoding="utf-8")
        self.assertIn("[source ../talk.mp4]", framed)
        self.assertNotIn("zoom:1.5", framed)

    def test_a_sliver_with_a_word_in_it_is_framed_its_own_way(self):
        from constructive_media import captions
        from constructive_media.shorts import framing

        captions.save_words([{"text": "five", "start": 5.87, "end": 6.4}, {"text": "six", "start": 6.7, "end": 7.2}],
                            self.root / "talk.words.json")
        self.script.write_text("@characters\nB: { persona: b }\n---\n[source talk.mp4]\n[output 9:16]\n"
                               "B[start:5.85, end:7.5]: five six\n", encoding="utf-8")
        framing.frame(self.script, finder=ByColour())
        line = [l for l in self.script.read_text(encoding="utf-8").splitlines() if l.startswith("B[")][0]
        self.assertIn("start:5.85", line)                                          # not moved: "five" is in it
        self.assertIn("ease:hold", line)
        found = re.search(r"offset:(\S+)/0@0 (\S+)/0@(\S+)\]", line)
        self.assertIsNotNone(found, line)
        self.assertGreater(float(found[1]), 0)                                     # the sliver, on the right face
        self.assertLess(float(found[2]), 0)                                        # then the shot, on the left
        self.assertAlmostEqual(float(found[3]), 0.15, delta=0.09)

    def test_a_line_of_another_recording_is_framed_on_its_own_picture(self):
        from constructive_media import ffmpeg
        from constructive_media.shorts import framing

        # A second recording, all purple with no cut: its face is on the right, where the first's is on the left.
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                   "color=c=0xaa28aa:s=640x360:r=25:d=4", "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12",
                   self.root / "other.mp4")
        self.script.write_text("@characters\nA: { persona: a }\n---\n[source talk.mp4]\n[output 9:16]\n"
                               "A[start:1, end:2.5]: one two\n[cut]\n[source other.mp4]\nA[start:1, end:2.5]: more words\n",
                               encoding="utf-8")
        framing.frame(self.script, finder=ByColour())
        first, second = [l for l in self.script.read_text(encoding="utf-8").splitlines() if l.startswith("A[")]
        self.assertIn("offset:-", first)                                            # green: on the left
        self.assertIn("offset:0.88/0", second)                                      # its own picture: on the right

    def test_the_command(self):
        import contextlib
        import io
        from unittest import mock

        from constructive_media import cli

        out = io.StringIO()
        with mock.patch("constructive_media.shorts._finder", return_value=ByColour()), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            cli.main(["shorts", "frame", str(self.script), str(self.root / "framed.conv")])
        self.assertIn("line 12: left as framed by hand", out.getvalue())
        self.assertTrue((self.root / "framed.conv").is_file())


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class TakeFramed(unittest.TestCase):
    """A short cut from a take: two cameras that each cut at their own 3 s and 6 s (`make_cuts`), the second placed
    2 s into the take, and a microphone worn by the host."""

    def setUp(self):
        from constructive_media import ffmpeg
        from constructive_media.shorts.shoot import Recording, Shoot

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        make_cuts(self.root / "cam1.mp4")
        make_cuts(self.root / "cam2.mp4")
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                   "sine=frequency=440:sample_rate=48000:duration=11", "-c:a", "pcm_s16le", self.root / "lav1.wav")
        # The host's words, in the microphone's own time (it started 1 s before the take).
        said = [("one", 4.1, 4.5), ("two", 4.6, 5.0), ("three", 6.3, 6.6), ("four", 6.7, 7.1)]
        words = {"LAV1": [{"text": t, "start": a + 1, "end": b + 1} for t, a, b in said]}
        self.take = Shoot("panel-01", [
            Recording("CAM1", self.root / "cam1.mp4", 0.0, 8.0, picture=True, sound=True, primary=True),
            Recording("CAM2", self.root / "cam2.mp4", 2.0, 8.0, picture=True, sound=True),
            Recording("LAV1", self.root / "lav1.wav", -1.0, 11.0, sound=True, role="lav", wearer=("Jo Host", "jo-host")),
        ], words=lambda r: words.get(r.label))
        self.script = self.root / "short.conv"
        self.script.write_text(
            "@characters\nHOST: { persona: jo-host, mic: LAV1 }\n---\n[source take:panel-01]\n[output 9:16]\n"
            "[frame follow:faces]\n"
            "HOST[start:4, end:7.5, camera:CAM2, sound:LAV1]: one two three four\n[cut]\n"
            "HOST[start:4, end:5.2, camera:CAM1, zoom:1.4]: one two\n", encoding="utf-8")

    def test_each_line_is_framed_through_its_camera_in_its_own_time(self):
        from constructive_media.conv import parse
        from constructive_media.shorts import framing

        told = framing.frame(self.script, finder=ByColour(), shoot=self.take)
        text = self.script.read_text(encoding="utf-8")
        lines = [l for l in text.splitlines() if l.startswith("HOST[")]
        self.assertEqual(len(lines), 3, text)
        first, second, by_hand = lines
        # CAM2 cuts at its own 3 s, take time 5: between "two" and "three", not at take time 3 or 6.
        cut = float(re.search(r"end:([\d.]+)", first)[1])
        self.assertAlmostEqual(cut, 5.0, delta=0.09)
        self.assertTrue(first.startswith("HOST[start:4.00, end:"), first)
        self.assertTrue(first.endswith("]: one two"), first)
        self.assertTrue(second.endswith("]: three four"), second)
        for part in (first, second):
            self.assertIn("camera:CAM2, sound:LAV1", part)                          # each part keeps them
        self.assertIn("offset:-", first)                                            # green: the face on the left
        self.assertIn("offset:0.88/0", second)                                      # purple: on the right
        self.assertEqual(by_hand, "HOST[start:4, end:5.2, camera:CAM1, zoom:1.4]: one two")
        self.assertRegex(text, r"# shot 1 of 2 \(4\.00-5\.0\d\)")                    # told in take time
        self.assertEqual({t["line"]: t["what"] for t in told["lines"]}[9], "left as framed by hand")
        parse(text)
        # With --all, the line framed by hand is framed too: through CAM1, which does not cut in it.
        framing.frame(self.root / "short.before.conv", self.root / "framed.conv", every=True, finder=ByColour(),
                      shoot=self.take)
        framed = [l for l in (self.root / "framed.conv").read_text(encoding="utf-8").splitlines()
                  if l.startswith("HOST[")]
        self.assertEqual(len(framed), 3)
        self.assertIn("camera:CAM1", framed[-1])
        self.assertNotIn("zoom:1.4", framed[-1])


if __name__ == "__main__":
    unittest.main()
