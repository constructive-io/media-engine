"""Music made by the acestep adapter, with a stand-in for the interpreter that runs the model.

No model is loaded and nothing here needs a graphics processor: the adapter is
pointed at a script that keeps what it was given and writes a made-up file.
"""

import ast
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from constructive_media import adapters
from constructive_media.adapters import PERMISSIVE
from constructive_media.generate import GenerateError, Request
from constructive_media.generate import acestep as music
from constructive_media.generate import moss

from .support import settings_in

WORDS = "a made-up waltz for an empty harbour, slow, one accordion"

PYTHON = f"""#!{sys.executable}
import json, sys
from pathlib import Path

given = sys.argv[1:]
Path(__file__).with_name("asked.json").write_text(json.dumps(given))
Path.cwd().joinpath(".cache").mkdir()
asked = json.loads(given[-1])
if "out of tune" in asked["prompt"]:
    print("loading the made-up model")
    print("Traceback: something long", file=sys.stderr)
    print(json.dumps({{"error": "RuntimeError: the made-up accordion is out of tune"}}))
    sys.exit(1)
if "silence" in asked["prompt"]:
    print("the made-up model fell over", file=sys.stderr)
    sys.exit(4)
if "nothing" not in asked["prompt"]:
    Path(asked["out"]).write_bytes(b"made-up music of " + asked["prompt"].encode())
    print(json.dumps({{"out": asked["out"]}}))
"""


class AceStepTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        self.python = self.folder / "bin" / "python"
        self.python.parent.mkdir()
        self.python.write_text(PYTHON)
        self.python.chmod(0o755)
        self.target = self.folder / "work" / "waltz.wav"

    def maker(self, models=None, **options):
        return music.AceStep(settings=settings_in(
            self.folder / "home", models=models or {},
            extras={"music": json.dumps({"python": str(self.python), **options})},
        ))

    def asked(self):
        given = json.loads((self.python.parent / "asked.json").read_text())
        return given[:-1], json.loads(given[-1])

    def test_music_is_made_with_the_defaults(self):
        made = self.maker().make(Request("audio", WORDS), self.target)
        self.assertEqual((made, made.read_bytes()), (self.target, b"made-up music of " + WORDS.encode()))
        ran, asked = self.asked()
        self.assertEqual(ran, ["-P", str(music.RUNNER)])
        out = asked.pop("out")
        self.assertEqual(asked, {"prompt": WORDS, "seconds": 30.0, "seed": moss.seed_of(WORDS),
                                 "model": music.DEFAULT_MODEL, "steps": 8, "shift": 3.0, "lyrics": "",
                                 "checkpoints": str(self.folder / "home" / "models" / "music" / "acestep")})
        # The weights are kept in the models folder, never in the folder thrown away after a piece.
        self.assertNotIn(str(Path(out).parent), asked["checkpoints"])
        # Written somewhere of its own, moved into place, and nothing left behind.
        self.assertNotEqual(Path(out), self.target)
        # What it keeps where it is run goes with the folder it was run in.
        self.assertEqual(sorted(one.name for one in self.target.parent.iterdir()), ["waltz.wav"])
        self.assertTrue((self.folder / "home" / "locks" / "mlx.lock").is_file())

    def test_what_is_asked_for_is_what_the_runner_is_told(self):
        self.maker().make(Request("audio", WORDS, seconds=95, seed=7, steps=12), self.target)
        _, asked = self.asked()
        self.assertEqual((asked["seconds"], asked["seed"], asked["steps"]), (95.0, 7, 12))

    def test_the_model_and_the_options_come_from_settings(self):
        maker = self.maker({"music": "made-up-waltzes"}, seconds=60, steps=20, shift=1.0,
                           checkpoints="~/made-up/weights")
        self.assertEqual((maker.name, maker.model), ("acestep", "made-up-waltzes"))
        maker.make(Request("audio", WORDS), self.target)
        _, asked = self.asked()
        self.assertEqual((asked["model"], asked["seconds"], asked["steps"], asked["shift"]),
                         ("made-up-waltzes", 60.0, 20, 1.0))
        self.assertEqual(asked["checkpoints"], str(Path("~/made-up/weights").expanduser()))

    def test_a_runner_that_fails_says_why_in_one_line(self):
        for words, said in (
            ("a waltz, out of tune", "RuntimeError: the made-up accordion is out of tune"),
            ("silence", "the made-up model fell over"),
            ("nothing", "it gave no reason"),
        ):
            with self.subTest(words), self.assertRaises(GenerateError) as raised:
                self.maker().make(Request("audio", words), self.target)
            self.assertEqual(str(raised.exception), f"the acestep adapter could not make the music: {said}")
        self.assertEqual(list(self.target.parent.iterdir()), [])

    def test_what_cannot_be_made_is_refused_before_anything_is_run(self):
        maker = self.maker()
        for request, said in (
            (Request("image", WORDS), "makes music, not image"),
            (Request("audio", WORDS, seconds=5), "music of 5 seconds cannot be made: it runs from 10 to 600"),
            (Request("audio", WORDS, seconds=601), "music of 601 seconds cannot be made"),
            (Request("audio", WORDS, image=Path("harbour.png")), "from words alone"),
        ):
            with self.subTest(said), self.assertRaisesRegex(GenerateError, said):
                maker.make(request, self.target)
        self.assertFalse((self.python.parent / "asked.json").exists())

    def test_options_it_does_not_know_are_refused(self):
        with self.assertRaisesRegex(GenerateError, "has lyrics, which the acestep adapter does not know; it knows: "):
            self.maker(lyrics="la la")
        for written, said in (("{", "is not JSON"), ("[4]", "should be a JSON object")):
            with self.assertRaisesRegex(GenerateError, said):
                music.AceStep(settings=settings_in(self.folder / "home", extras={"music": written}))

    def test_the_interpreter_is_the_one_named_or_the_engines_own_when_it_has_the_model(self):
        plain = music.AceStep(settings=settings_in(self.folder / "home"))
        with mock.patch.object(music.importlib.util, "find_spec", lambda name: object()):
            self.assertEqual(plain.interpreter(), [sys.executable])
        with mock.patch.object(music.importlib.util, "find_spec", lambda name: None):
            with self.assertRaisesRegex(GenerateError, "runs ACE-Step, which is not installed here.*say where"):
                plain.check(Request("audio", WORDS))
        self.assertEqual(self.maker().interpreter(), [str(self.python)])
        with self.assertRaisesRegex(GenerateError, "there is no Python at "):
            self.maker(python=str(self.folder / "nowhere" / "python")).check(Request("audio", WORDS))

    def test_it_fills_the_music_slot_under_an_allowed_licence(self):
        registry = adapters.Registry()
        for adapter in adapters.builtins():
            registry.register(adapter, default=True)
        found = registry.describe("music")
        self.assertEqual(found.name, "acestep")
        self.assertIn(found.license, PERMISSIVE)

    def test_the_runner_is_a_program_of_its_own(self):
        """It is run by another interpreter, which need not have the engine: so it imports none of it."""
        self.assertTrue(music.RUNNER.is_file())
        tree = ast.parse(music.RUNNER.read_text(encoding="utf-8"))
        named = {alias.name for node in ast.walk(tree) if isinstance(node, ast.Import) for alias in node.names}
        named |= {node.module or "." for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)}
        self.assertFalse([name for name in named if name.startswith(("constructive_media", "."))])
        self.assertFalse([node for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) and node.level])


if __name__ == "__main__":
    unittest.main()
