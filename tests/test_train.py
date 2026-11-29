"""The picture model taught from photographs, with a stand-in for the program that teaches.

No model is loaded and nothing here needs Apple silicon: the stand-in keeps
what it was told and packs a made-up file the way the real program does.
"""

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from constructive_media import generate
from constructive_media.generate import GenerateError, Request
from constructive_media.generate import mflux as painted
from constructive_media.generate import train

from . import test_cli
from .support import TEST_DATABASE_VARIABLE, DatabaseTest, settings_in
from .test_generate import Painter

TEACHER = f"""#!{sys.executable}
import json, sys, zipfile
from pathlib import Path

given = sys.argv[1:]
told = json.loads(Path(given[given.index("--config") + 1]).read_text())
data = Path(told["data"])
seen = {{one.name: one.with_suffix(".txt").read_text().strip() for one in sorted(data.iterdir()) if one.suffix != ".txt"}}
Path(__file__).with_name("teacher.asked").write_text(json.dumps({{"given": given, "told": told, "seen": seen}}))
if any("unteachable" in words for words in seen.values()):
    print("loading the made-up model")
    print("ValueError: the made-up model would not learn")
    sys.exit(3)
if any("forgetful" in words for words in seen.values()):
    sys.exit(0)
kept = Path(told["checkpoint"]["output_path"] + "_made-up-stamp") / "checkpoints"
kept.mkdir(parents=True)
every, last = told["checkpoint"]["save_frequency"], told["training_loop"]["num_epochs"] * len(seen)
for step in sorted({{0, *range(every, last + 1, every), last}}):
    with zipfile.ZipFile(kept / f"{{step:07d}}_checkpoint.zip", "w") as packed:
        packed.writestr(f"{{step:07d}}_adapter.safetensors", "made-up weights after %d" % step)
        packed.writestr(f"{{step:07d}}_optimizer.safetensors", "made-up")
"""

PAINTER = f"""#!{sys.executable}
import json, sys
from pathlib import Path

given = sys.argv[1:]
Path(__file__).with_name("painter.asked").write_text(json.dumps(given))
Path(given[given.index("--output") + 1]).write_bytes(b"made-up picture")
"""


class Taught(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name).resolve()
        self.bin = self.folder / "bin"
        self.bin.mkdir()
        for name, program in ((train.PROGRAM, TEACHER), (painted.PROGRAM, PAINTER)):
            (self.bin / name).write_text(program)
            (self.bin / name).chmod(0o755)
        self.extra = json.dumps({"program": str(self.bin / painted.PROGRAM)})
        self.settings = settings_in(self.folder / "home", extras={"image": self.extra})
        self.photos = self.album("ottoline", 6)

    def album(self, name, count, said=None):
        here = self.folder / "photos" / name
        here.mkdir(parents=True)
        for number in range(count):
            (here / f"shot-{number}.png").write_bytes(b"made-up photograph %d" % number)
        for number, words in (said or {}).items():
            (here / f"shot-{number}.txt").write_text(words)
        return here

    def teach(self, name="ottoline", photos=None, **how):
        how.setdefault("word", "ottlnvrg")
        how.setdefault("by", "Ottoline Varga")
        return train.train(name, photos or self.photos, settings=self.settings, **how)

    def asked(self):
        return json.loads((self.bin / "teacher.asked").read_text())


class TrainTest(Taught):
    def test_what_is_learned_is_a_file_with_notes_beside_it(self):
        done = self.teach(about="a woman", epochs=4)
        self.assertEqual(done.file, self.folder / "home" / "trained" / "ottoline.safetensors")
        # The latest of what the program kept, wherever under the folder it put it.
        self.assertEqual(done.file.read_text(), "made-up weights after 24")
        self.assertEqual(self.asked()["told"]["checkpoint"]["save_frequency"], 24)
        notes = json.loads(done.file.with_suffix(".json").read_text())
        self.assertEqual((notes["word"], notes["about"], notes["model"], notes["photographs"], notes["epochs"], notes["steps"]),
                         ("ottlnvrg", "a woman", "flux2-klein-base-4b", 6, 4, 24))
        self.assertEqual(notes["consent"]["by"], "Ottoline Varga")
        self.assertRegex(notes["consent"]["on"], r"^\d{4}-\d\d-\d\d$")
        self.assertIn("took_s", notes)
        # Nothing of the teaching is left behind, and the lock was held.
        self.assertEqual(sorted(one.name for one in done.file.parent.iterdir()), ["ottoline.json", "ottoline.safetensors"])
        # One is taught at a time, and what is said or drawn meanwhile does not wait for it.
        self.assertEqual([one.name for one in (self.folder / "home" / "locks").iterdir()], ["long.lock"])

    def test_the_program_is_told_the_model_and_every_part_of_it(self):
        self.teach(epochs=3, rank=8, rate=0.0002, side=512, seed=9)
        told = self.asked()["told"]
        self.assertEqual((told["model"], told["seed"], told["max_resolution"], told["quantize"], told["low_ram"]),
                         ("flux2-klein-base-4b", 9, 512, 8, True))
        # A model made to draw in a few steps is taught on its base, at the pace its base is taught at.
        self.assertEqual(told["training_loop"], {"num_epochs": 3, "batch_size": 1, "timestep_low": 25, "timestep_high": 40})
        self.assertEqual((told["steps"], told["guidance"]), (40, 1.0))
        self.assertEqual(told["optimizer"], {"name": "AdamW", "learning_rate": 0.0002})
        self.assertNotIn("monitoring", told)
        parts = told["lora_layers"]["targets"]
        self.assertEqual(len(parts), 8)
        self.assertEqual({part["rank"] for part in parts}, {8})
        self.assertEqual(parts[0], {"module_path": "transformer_blocks.{block}.attn.to_q",
                                    "blocks": {"start": 0, "end": 5}, "rank": 8})
        self.assertEqual(parts[-1]["blocks"], {"start": 0, "end": 20})

    def test_each_photograph_has_words_and_the_word_is_in_them(self):
        photos = self.album("quay", 5, {0: "standing on a quay,\n grey coat", 1: "OTTLNVRG, a woman laughing", 2: "  "})
        self.teach("quay", photos, about="a woman")
        self.assertEqual(list(self.asked()["seen"].values()), [
            "ottlnvrg, standing on a quay, grey coat", "OTTLNVRG, a woman laughing",
            "ottlnvrg, a woman", "ottlnvrg, a woman", "ottlnvrg, a woman",
        ])
        # The folder of photographs is read, and never written to.
        self.assertEqual(len(list(photos.iterdir())), 8)
        self.teach("bare", self.album("bare", 5))
        self.assertEqual(set(self.asked()["seen"].values()), {"ottlnvrg"})

    def test_what_was_learned_on_the_way_can_be_kept_too(self):
        self.teach(epochs=5, every=2)
        self.assertEqual(self.asked()["told"]["checkpoint"]["save_frequency"], 12)
        kept = self.folder / "home" / "trained"
        self.assertEqual(sorted(one.name for one in kept.glob("*.safetensors")),
                         ["ottoline-2.safetensors", "ottoline-4.safetensors", "ottoline.safetensors"])
        self.assertEqual([(kept / f"{name}.safetensors").read_text() for name in ("ottoline-2", "ottoline-4", "ottoline")],
                         [f"made-up weights after {step}" for step in (12, 24, 30)])
        notes = json.loads((kept / "ottoline-4.json").read_text())
        self.assertEqual((notes["name"], notes["epochs"], notes["steps"], notes["on_the_way_to"], notes["word"]),
                         ("ottoline-4", 4, 24, "ottoline", "ottlnvrg"))
        self.assertEqual(train.find("ottoline-2", self.settings), kept / "ottoline-2.safetensors")
        with self.assertRaisesRegex(GenerateError, "every is 0"):
            self.teach(again=True, every=0)

    def test_out_says_where_it_is_kept(self):
        done = self.teach(out=self.folder / "library" / "faces")
        self.assertEqual(done.file, self.folder / "library" / "faces" / "ottoline.safetensors")
        done = self.teach(out=self.folder / "library" / "her.safetensors")
        self.assertEqual(sorted(one.name for one in done.file.parent.iterdir()),
                         ["faces", "her.json", "her.safetensors"])

    def test_what_was_kept_is_not_taught_over_unless_asked(self):
        self.teach()
        with self.assertRaisesRegex(GenerateError, "is there already; --again teaches over it"):
            self.teach()
        self.teach(again=True, epochs=2)
        self.assertEqual(train.listed(self.settings)[0].notes["epochs"], 2)

    def test_a_dry_run_checks_everything_and_teaches_nothing(self):
        done = self.teach(dry_run=True, epochs=10)
        self.assertEqual((done.photographs, done.steps, done.model), (6, 60, "flux2-klein-base-4b"))
        self.assertFalse((self.bin / "teacher.asked").exists())
        self.assertFalse((self.folder / "home" / "trained").exists())

    def test_what_cannot_be_taught_is_refused_before_anything_runs(self):
        for how, said in (
            ({"word": "two words"}, "one made-up word"), ({"word": " "}, "one made-up word"),
            ({"by": " "}, "who said these photographs may be learned from"),
            ({"name": "her face"}, "is not a name to keep it under"),
            ({"epochs": 0}, "epochs is 0"),
            ({"photos": self.folder / "nowhere"}, "there is no folder of photographs at"),
            ({"photos": self.album("few", 3)}, r"has 3 photographs; fewer than 5"),
        ):
            with self.subTest(how), self.assertRaisesRegex(GenerateError, said):
                self.teach(**how)
        other = settings_in(self.folder / "home", models={"image": "made-up/painter"}, extras={"image": self.extra})
        with self.assertRaisesRegex(GenerateError, r"made-up/painter cannot be taught here; what can is: flux2-klein-4b"):
            train.train("ottoline", self.photos, word="ottlnvrg", by="Ottoline Varga", settings=other)
        self.assertFalse((self.bin / "teacher.asked").exists())

    def test_a_model_can_be_taught_as_it_comes_when_that_is_asked_for(self):
        extra = json.dumps({"program": str(self.bin / painted.PROGRAM), "base_model": "flux2-klein-4b"})
        train.train("ottoline", self.photos, word="ottlnvrg", by="Ottoline Varga",
                    settings=settings_in(self.folder / "home", extras={"image": extra}))
        told = self.asked()["told"]
        self.assertEqual((told["model"], told["steps"], told["training_loop"]),
                         ("flux2-klein-4b", 8, {"num_epochs": train.EPOCHS, "batch_size": 1}))

    def test_a_model_of_a_known_kind_is_taught_as_that_kind(self):
        extra = json.dumps({"program": str(self.bin / painted.PROGRAM), "base_model": "flux2-klein-base-4b", "quantize": 4})
        other = settings_in(self.folder / "home", models={"image": "made-up/painter"}, extras={"image": extra})
        train.train("ottoline", self.photos, word="ottlnvrg", by="Ottoline Varga", settings=other)
        told = self.asked()["told"]
        self.assertEqual((told["model"], told["quantize"]), ("flux2-klein-base-4b", 4))
        self.assertEqual((told["lora_layers"]["targets"][0]["blocks"]["end"], told["lora_layers"]["targets"][-1]["blocks"]["end"]),
                         (5, 20))

    def test_a_program_that_fails_says_why_in_one_line(self):
        with self.assertRaisesRegex(GenerateError, r"^mflux-train could not teach it: ValueError: the made-up model would not learn$"):
            self.teach("stubborn", self.album("stubborn", 5, {0: "unteachable"}))
        with self.assertRaisesRegex(GenerateError, "it gave no reason"):
            self.teach("blank", self.album("blank", 5, {0: "forgetful"}))
        self.assertEqual(list((self.folder / "home" / "trained").iterdir()), [])
        (self.bin / train.PROGRAM).unlink()
        with self.assertRaisesRegex(GenerateError, "there is no mflux-train at "):
            self.teach()

    def test_what_was_taught_is_found_by_name_or_by_file_and_listed(self):
        self.assertEqual(train.listed(self.settings), [])
        done = self.teach(about="a woman")
        self.assertEqual(train.find("ottoline", self.settings), done.file)
        self.assertEqual(train.find(done.file, self.settings), done.file)
        with self.assertRaisesRegex(GenerateError, "nothing was taught as nobody"):
            train.find("nobody", self.settings)
        one, = train.listed(self.settings)
        self.assertEqual((one.name, one.word, one.photographs, one.steps), ("ottoline", "ottlnvrg", 6, 180))

    def test_a_picture_is_made_with_what_was_taught(self):
        done = self.teach()
        maker = painted.Mflux(settings=self.settings)
        maker.make(Request("image", "ottlnvrg at a harbour", like=done.file, like_weight=0.8), self.folder / "out.png")
        given = json.loads((self.bin / "painter.asked").read_text())
        at = given.index("--lora")
        self.assertEqual(given[at + 1:at + 3], [str(done.file), "0.8"])
        maker.make(Request("image", "ottlnvrg at a harbour", like=done.file), self.folder / "out.png")
        given = json.loads((self.bin / "painter.asked").read_text())
        self.assertEqual(given[given.index("--lora") + 2], "1")


class LikeTest(DatabaseTest):
    """A request made with what a model was taught, as it is on record."""

    def setUp(self):
        super().setUp()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.settings = settings_in(self.root / "home")
        self.painter = Painter()
        self.painter.taught = True
        self.taught = self.root / "ottoline.safetensors"
        self.taught.write_bytes(b"made-up weights")

    def make(self, maker=None, **asked):
        return generate.make(Request("image", "ottlnvrg at a harbour", **asked), maker=maker or self.painter,
                             settings=self.settings)

    def test_it_is_another_request_and_on_record(self):
        plain = self.make()
        like = self.make(like=self.taught)
        less = self.make(like=self.taught, like_weight=0.5)
        self.assertEqual(len({plain.file, like.file, less.file}), 3)
        self.assertEqual(self.make(like=self.taught).state, generate.HAD)
        self.assertEqual((self.painter.asked[1].like, self.painter.asked[2].like_weight), (self.taught, 0.5))
        self.assertEqual((less.generation.params["like"], less.generation.params["like_weight"]), (str(self.taught), 0.5))
        self.assertNotIn("like", plain.generation.params)
        # What was taught again is another request too.
        self.taught.write_bytes(b"made-up weights, taught again, and longer")
        self.assertEqual(self.make(like=self.taught).state, generate.MADE)

    def test_the_key_of_a_request_without_one_is_what_it_was(self):
        one = Request("image", "ottlnvrg at a harbour")
        self.assertEqual(generate.request_key("m", one), generate.request_key("m", one, None, None))
        self.assertNotEqual(generate.request_key("m", one), generate.request_key("m", one, None, "a-made-up-hash"))

    def test_what_cannot_be_made_with_one_is_refused(self):
        with self.assertRaisesRegex(GenerateError, "the made-up adapter cannot make a picture with what a model was taught"):
            self.make(Painter(), like=self.taught)
        with self.assertRaisesRegex(GenerateError, "what the model was taught is not there"):
            self.make(like=self.root / "nobody.safetensors")
        with self.assertRaisesRegex(GenerateError, "a weight of 0 leaves nothing of it"):
            self.make(like=self.taught, like_weight=0)
        with self.assertRaisesRegex(GenerateError, "is for pictures"):
            generate.make(Request("audio", "rain", like=self.taught), maker=self.painter, settings=self.settings)
        self.assertEqual(self.painter.asked, [])


class TrainCommandsTest(Taught):
    def setUp(self):
        super().setUp()
        patch = mock.patch.dict(os.environ, {
            "CONSTRUCTIVE_MEDIA_HOME": str(self.folder / "home"), "CONSTRUCTIVE_MEDIA_EXTRA_IMAGE": self.extra,
        })
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("CONSTRUCTIVE_MEDIA_MODEL_IMAGE", None)

    def test_train_teaches_and_says_how_to_use_it(self):
        self.assertEqual(test_cli.run("train"), (0, "the picture model has been taught nothing yet\n", ""))
        status, out, err = test_cli.run("train", "ottoline", str(self.photos), "--word", "ottlnvrg", "--by",
                                        "Ottoline Varga", "--about", "a woman", "--epochs", "5", "--dry-run")
        self.assertEqual((status, err), (0, ""))
        self.assertRegex(out, r"^would teach .*/home/trained/ottoline\.safetensors\n"
                              r"  6 photographs, 5 times through, 30 steps, on flux2-klein-base-4b\n$")
        status, out, err = test_cli.run("train", "ottoline", str(self.photos), "--word", "ottlnvrg", "--by",
                                        "Ottoline Varga", "--epochs", "5")
        self.assertEqual((status, err), (0, ""))
        self.assertRegex(out, r"^teaching ottoline: this takes a while\ntaught .*/ottoline\.safetensors\n"
                              r"  6 photographs, 5 times through, 30 steps, on flux2-klein-base-4b, in 0 min\n"
                              r'  media generate image "ottlnvrg, \.\.\." --like ottoline\n$')
        status, out, _ = test_cli.run("train")
        self.assertEqual(status, 0)
        self.assertRegex(out, r"^  ottoline  ottlnvrg +6 photographs  flux2-klein-base-4b  by leave of Ottoline Varga\n"
                              r" +.*/ottoline\.safetensors\n$")

    def test_what_is_missing_is_one_line(self):
        status, out, err = test_cli.run("train", "ottoline", str(self.photos), "--word", "ottlnvrg")
        self.assertEqual((status, out), (1, ""))
        self.assertRegex(err, r"^media: to teach, give a name, the folder of photographs, --word and --by, as in: ")
        status, _, err = test_cli.run("generate", "image", "ottlnvrg at a harbour", "--like", "nobody")
        self.assertEqual(status, 1)
        self.assertRegex(err, r"^media: nothing was taught as nobody: ")

    @unittest.skipUnless(os.environ.get(TEST_DATABASE_VARIABLE), f"{TEST_DATABASE_VARIABLE} is not set")
    def test_generate_takes_a_name_and_a_weight(self):
        test_cli.run("train", "ottoline", str(self.photos), "--word", "ottlnvrg", "--by", "Ottoline Varga", "--epochs", "1")
        asked = []

        def make(request, **how):
            asked.append(request)
            raise GenerateError("made-up: stopped here")

        with mock.patch("constructive_media.generate.make", make):
            for like in ("ottoline:0.7", "ottoline", str(self.folder / "home" / "trained" / "ottoline.safetensors")):
                test_cli.run("generate", "image", "ottlnvrg at a harbour", "--like", like)
        kept = self.folder / "home" / "trained" / "ottoline.safetensors"
        self.assertEqual([(one.like, one.like_weight) for one in asked], [(kept, 0.7), (kept, None), (kept, None)])


if __name__ == "__main__":
    unittest.main()
