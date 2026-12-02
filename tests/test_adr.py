"""Dialogue replacement: made-up voices, a script placed in them, and a stand-in converter."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

from .support import HAVE_FFMPEG, HAVE_NUMPY, make_voices

LINES = [("ada", 4.0), ("ben", 3.0), ("ada", 2.0), ("ben", 0.6)]


class Halving:
    """A stand-in converter: what it is given, half as loud, and who it was asked to sound like."""

    name = "halving"
    model = "halving-1"

    def __init__(self):
        self.asked = []

    def convert(self, source, target, *, like):
        from constructive_media.audio import pcm

        self.asked.append(Path(like).name)
        sound = pcm.read(source, stereo=False)
        return pcm.write(target, sound * 0.5, pcm.rate(source))


class Cast(unittest.TestCase):
    def test_a_persona_a_persona_voice_and_a_clip(self):
        from constructive_media.audio import adr

        with tempfile.TemporaryDirectory() as folder:
            clip = Path(folder) / "guest.wav"
            clip.write_bytes(b"")
            self.assertEqual(adr.cast("VOICE1=dan").persona, "dan")
            self.assertEqual((adr.cast("VOICE1=dan:warm").persona, adr.cast("VOICE1=dan:warm").emotion),
                             ("dan", "warm"))
            self.assertEqual(adr.cast(f"VOICE2={clip}").clip, clip)

    def test_a_clip_that_is_not_there_and_a_cast_without_a_name_are_refused(self):
        from constructive_media.audio import adr
        from constructive_media.speech import SpeechError

        for given in ("VOICE2=missing.wav", "VOICE2=", "dan", "=dan", "VOICE2=./nowhere/x"):
            with self.subTest(given=given), self.assertRaises(SpeechError):
                adr.cast(given)


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
class Replaced(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.spans = make_voices(self.root / "talk.wav", LINES)
        lines = [f"{'ADA' if who == 'ada' else 'BEN'}[start:{start:.3f}, end:{end:.3f}]: Line {n}."
                 for n, ((who, _), (start, end)) in enumerate(zip(LINES, self.spans))]
        self.script = self.root / "talk.conv"
        self.script.write_text("@characters\nADA: { persona: ada }\nBEN: { persona: ben }\n---\n"
                               "[source talk.wav]\n" + "\n".join(lines) + "\n")
        for name in ("ada", "ben"):
            make_voices(self.root / f"{name}-clip.wav", [(name, 1.0)])

    def run_it(self, **how):
        from constructive_media.audio import adr

        self.converter = Halving()
        casting = [adr.cast(f"ADA={self.root / 'ada-clip.wav'}"), adr.cast(f"BEN={self.root / 'ben-clip.wav'}")]
        return adr.replace_dialogue(self.root / "talk.wav", self.script, self.root / "out", casting,
                                    converter=self.converter, **how)

    def stem(self, name):
        from constructive_media.audio import pcm

        return pcm.read(self.root / "out" / name, stereo=False)

    def test_each_line_is_said_again_on_its_own_stem_at_its_own_time(self):
        import numpy as np

        from constructive_media.audio import adr, pcm

        told = self.run_it(pad=0.0, fade=0.0)
        self.assertEqual(self.converter.asked, ["ada-clip.wav", "ben-clip.wav", "ada-clip.wav", "ben-clip.wav"])
        source = pcm.read(self.root / "talk.wav", rate=adr.RATE, stereo=False)
        ada, ben = self.stem("ada-converted.wav"), self.stem("ben-converted.wav")
        self.assertEqual(len(ada), len(source))
        self.assertEqual(len(ben), len(source))
        start, end = (int(t * adr.RATE) for t in self.spans[0])
        # Ada's first line is on her stem, converted (half as loud), and nothing of it is on Ben's.
        inside = slice(start + 100, end - 100)
        self.assertTrue(np.allclose(ada[inside], source[inside] * 0.5, atol=2e-3))
        self.assertLess(float(np.abs(ben[inside]).max()), 1e-4)
        # The original stem is the recording on the same lines.
        self.assertTrue(np.allclose(self.stem("ada-original.wav")[inside], source[inside], atol=2e-3))
        self.assertEqual(len(told["lines"]), 4)
        report = json.loads((self.root / "out" / "adr.json").read_text())
        self.assertEqual(report["stems"]["ADA"]["voice"], "ada-clip.wav")
        self.assertEqual((report["adapter"], report["model"]), ("halving", "halving-1"))
        self.assertTrue((self.root / "out" / "mixed-converted.wav").is_file())

    def test_a_short_line_kept_as_it_was(self):
        import numpy as np

        from constructive_media.audio import adr, pcm

        told = self.run_it(pad=0.0, fade=0.0, keep_under=1.0)
        self.assertEqual([line["kept"] for line in told["lines"]], [False, False, False, True])
        self.assertEqual(len(self.converter.asked), 3)
        source = pcm.read(self.root / "talk.wav", rate=adr.RATE, stereo=False)
        start, end = (int(t * adr.RATE) for t in self.spans[3])
        inside = slice(start + 100, end - 100)
        self.assertTrue(np.allclose(self.stem("ben-converted.wav")[inside], source[inside], atol=2e-3))

    def test_a_stretch_of_the_recording_starts_its_stems_where_it_starts(self):
        from constructive_media.audio import adr

        first, last = self.spans[1][0] - 0.2, self.spans[2][1] + 0.2
        told = self.run_it(start=first, end=last)
        self.assertEqual([line["line"] for line in told["lines"]], [1, 2])
        self.assertAlmostEqual(len(self.stem("ben-converted.wav")) / adr.RATE, last - first, places=2)
        # Ben's line is heard 0.2 s into the stem: the stem starts where the stretch does.
        import numpy as np

        heard = np.flatnonzero(np.abs(self.stem("ben-converted.wav")) > 1e-4)
        self.assertAlmostEqual(heard[0] / adr.RATE, 0.2, delta=0.03)

    def test_an_offset_moves_every_line(self):
        import numpy as np

        from constructive_media.audio import adr

        self.run_it(pad=0.0, fade=0.0, offset=0.5)
        heard = np.flatnonzero(np.abs(self.stem("ada-converted.wav")) > 1e-4)
        self.assertAlmostEqual(heard[0] / adr.RATE, self.spans[0][0] + 0.5, delta=0.03)

    def test_a_line_at_the_very_start_is_not_moved_early(self):
        import numpy as np

        from constructive_media.audio import adr, pcm

        self.script.write_text("@characters\nADA: { persona: ada }\n---\n[source talk.wav]\n"
                               f"ADA[start:0.000, end:{self.spans[0][1]:.3f}]: Line.\n")
        adr.replace_dialogue(self.root / "talk.wav", self.script, self.root / "out",
                             [adr.cast(f"ADA={self.root / 'ada-clip.wav'}")], converter=Halving(), fade=0.0)
        source = pcm.read(self.root / "talk.wav", rate=adr.RATE, stereo=False)
        inside = slice(1000, int(self.spans[0][1] * adr.RATE) - 1000)
        self.assertTrue(np.allclose(self.stem("ada-converted.wav")[inside], source[inside] * 0.5, atol=2e-3))

    def test_a_character_named_as_the_mix_is_refused(self):
        from constructive_media.audio import adr
        from constructive_media.speech import SpeechError

        self.script.write_text(self.script.read_text().replace("ADA", "MIXED"))
        with self.assertRaises(SpeechError):
            adr.replace_dialogue(self.root / "talk.wav", self.script, self.root / "out",
                                 [adr.cast(f"MIXED={self.root / 'ada-clip.wav'}")], converter=Halving())

    def test_a_character_nobody_speaks_as_and_an_empty_stretch_are_refused(self):
        from constructive_media.audio import adr
        from constructive_media.speech import SpeechError

        with self.assertRaises(SpeechError):
            adr.replace_dialogue(self.root / "talk.wav", self.script, self.root / "out",
                                 [adr.cast("CAROL=carol")], converter=Halving())
        with self.assertRaises(SpeechError):
            self.run_it(start=5.0, end=4.0)
        with self.assertRaises(SpeechError):
            self.run_it(pad=-1.0)

    def test_converter_options_are_laid_over_the_setting(self):
        from constructive_media.audio import adr
        from constructive_media.settings import Settings

        seen = {}

        def converter(settings=None):
            seen["extra"] = json.loads(settings.extra("voice_conversion"))
            return Halving()

        import constructive_media.conversion as conversion

        was = conversion.converter
        conversion.converter = converter
        self.addCleanup(setattr, conversion, "converter", was)
        settings = Settings.from_env({"CONSTRUCTIVE_MEDIA_EXTRA_VOICE_CONVERSION": '{"steps": 4}'})
        adr.replace_dialogue(self.root / "talk.wav", self.script, self.root / "out",
                             [adr.cast(f"ADA={self.root / 'ada-clip.wav'}")], settings=settings,
                             converter_options={"length": 1.1})
        self.assertEqual(seen["extra"], {"steps": 4, "length": 1.1})

    def test_the_picture_with_the_new_sound(self):
        from constructive_media import ffmpeg
        from constructive_media.audio import adr

        video = self.root / "talk.mp4"
        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                   "color=c=black:s=64x64:r=10:d=12", "-i", self.root / "talk.wav", "-shortest",
                   "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", video)
        told = self.run_it(start=1.0, end=6.0)
        made = adr.preview(video, told["mixed"], self.root / "out" / "preview.mp4", start=1.0, end=6.0)
        found = ffmpeg.probe(made)
        self.assertEqual(found.medium, "video")
        self.assertTrue(found.has_audio)
        self.assertAlmostEqual(found.duration_s, 5.0, delta=0.3)


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
class Command(unittest.TestCase):
    def run_cli(self, *args):
        from constructive_media.cli import main

        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = main(list(args))
        return code, out.getvalue(), err.getvalue()

    def test_missing_files_and_bad_options_are_told_before_any_work(self):
        with tempfile.TemporaryDirectory() as folder:
            code, _, err = self.run_cli("adr", f"{folder}/none.wav", f"{folder}/none.conv", folder,
                                        "--voice", "VOICE1=dan")
            self.assertEqual(code, 2)
            self.assertIn("no such file", err)
            code, _, err = self.run_cli("adr", f"{folder}/none.wav", f"{folder}/none.conv", folder,
                                        "--voice", "VOICE1=dan", "--converter-options", "{steps")
            self.assertEqual(code, 2)
            self.assertIn("not JSON", err)
            code, _, err = self.run_cli("adr", f"{folder}/none.wav", f"{folder}/none.conv", folder,
                                        "--voice", "VOICE1=dan", "--converter-options", "[1]")
            self.assertEqual(code, 2)
