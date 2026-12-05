"""The detector that finds things by the names it is given.

No published model is loaded: the vocabulary is a few made-up words, and the model is built by the test.
"""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

from constructive_media import adapters, detection, evals
from constructive_media.detection import Detection, Detector, Finder
from constructive_media.detection.bpe import Tokenizer
from constructive_media.detection.words import (
    DEFAULT_MODEL, KNOWN, MERGES, NAME_LENGTH, VOCAB, WEIGHTS, WordsDetector, apart, decode, names, written,
)
from constructive_media.models import ModelError

from .support import needs_numpy, settings_in
from .test_cli import run


def have(*modules: str) -> bool:
    return all(importlib.util.find_spec(module) for module in modules)


#: A vocabulary of two whole words, the letters they are made of, and a mark.
NUMBERS = {"<|startoftext|>": 10, "<|endoftext|>": 11, "lamp</w>": 2, "kite</w>": 3, "l": 20, "a": 21, "m": 22,
           "p</w>": 23, "k": 24, "i": 25, "t": 26, "e</w>": 27, "la": 28, "lam": 29, "ki": 30, "kit": 31,
           "p": 32, "e": 33, "s</w>": 34, "-</w>": 35, "é</w>": 36, "Ã": 37, "©</w>": 38}
JOINS = ["l a", "la m", "lam p</w>", "k i", "ki t", "kit e</w>"]


def vocabulary(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / VOCAB).write_text(json.dumps(NUMBERS))
    (folder / MERGES).write_text("#version: 0.2\n" + "\n".join(JOINS) + "\n")
    return folder


class Tokens(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        root = vocabulary(Path(folder.name))
        cls.tokenizer = Tokenizer(root / VOCAB, root / MERGES)

    def test_a_word_is_joined_into_the_largest_pieces_the_merges_make(self):
        self.assertEqual(self.tokenizer.encode("lamp"), [10, 2, 11])
        self.assertEqual(self.tokenizer.encode("kite lamp"), [10, 3, 2, 11])

    def test_case_and_spacing_do_not_change_the_numbers(self):
        self.assertEqual(self.tokenizer.encode("  Kite \t LAMP "), [10, 3, 2, 11])

    def test_a_word_the_merges_do_not_finish_is_left_in_pieces(self):
        # "lame" joins as far as "lam", then has the letter that ends it.
        self.assertEqual(self.tokenizer.encode("lame"), [10, 29, 27, 11])
        self.assertEqual(self.tokenizer.encode("kits"), [10, 31, 34, 11])

    def test_marks_are_words_of_their_own_and_a_piece_unknown_is_the_end_mark(self):
        self.assertEqual(self.tokenizer.encode("lamp-kite"), [10, 2, 35, 3, 11])
        self.assertEqual(self.tokenizer.encode("lamp ?"), [10, 2, 11, 11])

    def test_a_letter_outside_ascii_is_written_as_its_bytes(self):
        self.assertEqual(self.tokenizer.encode("é"), [10, 37, 38, 11])

    def test_a_vocabulary_without_the_marks_is_refused(self):
        with tempfile.TemporaryDirectory() as folder:
            root = vocabulary(Path(folder))
            (root / VOCAB).write_text(json.dumps({"lamp</w>": 2}))
            with self.assertRaises(ValueError):
                Tokenizer(root / VOCAB, root / MERGES)


class NamesTest(unittest.TestCase):
    def test_names_are_kept_lower_case_once_each_in_the_order_given(self):
        self.assertEqual(names(" Tripod, traffic   cone ,tripod,,"), ("tripod", "traffic cone"))
        self.assertEqual(names(["Lamp", "kite", "lamp"]), ("lamp", "kite"))
        self.assertEqual(names(None), ())


class WordsAdapterTest(unittest.TestCase):
    """What can be said of the adapter without loading a model."""

    def test_it_is_a_built_in_detector_that_takes_names_and_not_the_default(self):
        registry = adapters.registry()
        self.assertEqual(registry.describe("detection").name, "onnx")
        described = registry.describe("detection", "words")
        self.assertEqual((described.license, described.origin), ("MIT", "builtin"))
        finder = WordsDetector(settings=settings_in("/nowhere"))
        self.assertIsInstance(finder, Detector)
        self.assertIsInstance(finder, Finder)
        self.assertEqual((finder.name, finder.model, finder.things), ("words", DEFAULT_MODEL, ()))

    def test_every_known_model_is_permissive_and_pinned(self):
        self.assertIn(DEFAULT_MODEL, KNOWN)
        for name, known in KNOWN.items():
            with self.subTest(model=name):
                self.assertIn(known.license, adapters.PERMISSIVE)
                self.assertEqual(set(known.files), {WEIGHTS, VOCAB, MERGES})
                for remote in known.files.values():
                    self.assertRegex(remote.url, r"^https://.+/resolve/[0-9a-f]{40}/")
                    self.assertRegex(remote.sha256, r"^[0-9a-f]{64}$")

    def test_the_other_detectors_model_in_the_settings_is_not_taken_for_this_ones(self):
        settings = settings_in("/nowhere", models={"detection": "rfdetr_small"})
        self.assertEqual(WordsDetector(settings=settings).model, DEFAULT_MODEL)
        self.assertEqual(WordsDetector("mine", settings=settings).model, "mine")
        with tempfile.TemporaryDirectory() as folder:
            vocabulary(Path(folder))
            settings = settings_in("/nowhere", models={"detection": folder})
            self.assertEqual(WordsDetector(settings=settings).model, folder)

    def test_what_to_find_comes_from_the_one_who_asks_then_the_settings(self):
        settings = settings_in("/nowhere", extras={"detection": '{"find": ["Tripod", "parcel"]}'})
        self.assertEqual(WordsDetector(settings=settings).things, ("tripod", "parcel"))
        self.assertEqual(WordsDetector(things="lamp, kite", settings=settings).things, ("lamp", "kite"))
        asked = WordsDetector(settings=settings).looking_for(["Kite"])
        self.assertEqual(asked.things, ("kite",))
        with self.assertRaises(ModelError):
            WordsDetector(settings=settings_in("/nowhere", extras={"detection": '{"find": 3}'}))

    def test_told_nothing_to_look_for_it_says_so_before_anything_is_fetched(self):
        with self.assertRaises(ModelError) as raised:
            WordsDetector(settings=settings_in("/nowhere")).detect([Path("frame.png")])
        self.assertIn("--find", str(raised.exception))
        self.assertEqual(WordsDetector(settings=settings_in("/nowhere")).detect([]), [])

    def test_a_model_that_is_neither_known_nor_a_folder_is_named(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ModelError) as raised:
                WordsDetector(folder, settings=settings_in(folder)).folder()
        self.assertIn("owlv2_base", str(raised.exception))
        self.assertIn("vocab.json", str(raised.exception))

    def test_a_finder_is_the_words_detector_unless_another_that_takes_names_is_named(self):
        made = detection.finder(["lamp"], settings=settings_in("/nowhere"))
        self.assertEqual((made.name, made.things), ("words", ("lamp",)))
        with self.assertRaises(adapters.AdapterError) as raised:
            detection.finder(["lamp"], "onnx", settings=settings_in("/nowhere"))
        self.assertIn("words", str(raised.exception))


@needs_numpy
class DecodeTest(unittest.TestCase):
    def test_each_place_speaks_for_the_name_that_fits_it_best_surest_first(self):
        logits = [[0.0, -9.0], [-9.0, 9.0], [-9.0, -9.0]]
        boxes = [[0.5, 0.5, 0.2, 0.2], [0.25, 0.5, 0.5, 1.0], [0.5, 0.5, 1.0, 1.0]]
        found = decode(logits, boxes, ("lamp", "kite"), 0.35)
        self.assertEqual([(d.label, round(d.confidence, 2)) for d in found], [("kite", 1.0), ("lamp", 0.5)])

    def test_boxes_come_back_as_shares_of_the_picture_not_of_the_square_it_was_set_in(self):
        (found,) = decode([[9.0]], [[0.5, 0.25, 0.5, 0.5]], ("lamp",), 0.5, wide=1.0, tall=0.5)
        self.assertEqual((found.cx, found.cy, found.w, found.h), (0.5, 0.5, 0.5, 1.0))
        (found,) = decode([[9.0]], [[0.5, 0.75, 0.5, 0.9]], ("lamp",), 0.5, wide=1.0, tall=0.5)
        self.assertAlmostEqual(found.h, 0.4)   # what fell below the picture is cut off

    def test_of_boxes_of_one_name_on_one_thing_the_surest_is_kept(self):
        found = [
            Detection("lamp", 0.6, 0.5, 0.5, 0.4, 0.4),
            Detection("lamp", 0.9, 0.52, 0.5, 0.4, 0.4),
            Detection("kite", 0.5, 0.5, 0.5, 0.4, 0.4),   # another name: kept
            Detection("lamp", 0.4, 0.1, 0.1, 0.1, 0.1),   # elsewhere: kept
            Detection("lamp", 0.8, 0.9, 0.9, 0.0, 0.2),   # no box at all: dropped
        ]
        self.assertEqual([(d.label, d.confidence) for d in apart(found)], [("lamp", 0.9), ("kite", 0.5), ("lamp", 0.4)])

    def test_names_are_written_in_rows_with_which_numbers_are_the_name(self):
        with tempfile.TemporaryDirectory() as folder:
            root = vocabulary(Path(folder))
            tokenizer = Tokenizer(root / VOCAB, root / MERGES)
            numbers, mask = written(tokenizer, ("lamp", "kite lamp"))
            self.assertEqual(numbers.shape, (2, NAME_LENGTH))
            self.assertEqual(numbers[1, :5].tolist(), [10, 3, 2, 11, 0])
            self.assertEqual(mask.sum(axis=1).tolist(), [3, 4])
            with self.assertRaises(ModelError) as raised:
                written(tokenizer, ("lamp " * 20,))
            self.assertIn("fewer words", str(raised.exception))


def tiny_model(folder: Path, takes=("pixel_values", "input_ids", "attention_mask")) -> Path:
    """A detector that takes names, small enough to build here, in the shape OWLv2 is exported in.

    It has two places. In the first it sees a lamp in any bright picture and none in a dark one. In the
    second it sees a kite in every picture.
    """
    import numpy as np
    from onnx import TensorProto, helper, numpy_helper, save

    def constant(name, values, kind=np.float32):
        return numpy_helper.from_array(np.array(values, dtype=kind), name)

    picture, numbers, mask = takes
    graph = helper.make_graph(
        [
            helper.make_node("ReduceMean", [picture], ["brightness"], axes=[1, 2, 3], keepdims=0),
            helper.make_node("Gather", [numbers, "second"], ["word"], axis=1),
            helper.make_node("Cast", ["word"], ["word_f"], to=TensorProto.FLOAT),
            helper.make_node("ReduceSum", [mask], ["marked"], keepdims=0),
            helper.make_node("Cast", ["marked"], ["marked_f"], to=TensorProto.FLOAT),
            helper.make_node("Mul", ["marked_f", "zero"], ["nothing"]),
            # the first place: 20 x brightness - 10 x (word - 1), so a lamp (2) fits a bright picture
            helper.make_node("Mul", ["brightness", "twenty"], ["lit"]),
            helper.make_node("Sub", ["word_f", "one"], ["past_lamp"]),
            helper.make_node("Mul", ["past_lamp", "ten"], ["less"]),
            helper.make_node("Sub", ["lit", "less"], ["first_place"]),
            # the second place: 10 x (word - 2) - 5, so a kite (3) fits and a lamp does not
            helper.make_node("Sub", ["word_f", "two"], ["past_kite"]),
            helper.make_node("Mul", ["past_kite", "ten"], ["more"]),
            helper.make_node("Sub", ["more", "five"], ["kite_only"]),
            helper.make_node("Add", ["kite_only", "nothing"], ["second_place"]),
            helper.make_node("Unsqueeze", ["first_place", "front"], ["first_row"]),
            helper.make_node("Unsqueeze", ["second_place", "front"], ["second_row"]),
            helper.make_node("Concat", ["first_row", "second_row"], ["places"], axis=0),
            helper.make_node("Unsqueeze", ["places", "front"], ["logits"]),
            helper.make_node("Identity", ["where"], ["pred_boxes"]),
        ],
        "tiny",
        [helper.make_tensor_value_info(picture, TensorProto.FLOAT, ["batch", 3, "height", "width"]),
         helper.make_tensor_value_info(numbers, TensorProto.INT64, ["names", "length"]),
         helper.make_tensor_value_info(mask, TensorProto.INT64, ["names", "length"])],
        [helper.make_tensor_value_info("logits", TensorProto.FLOAT, [1, 2, "names"]),
         helper.make_tensor_value_info("pred_boxes", TensorProto.FLOAT, [1, 2, 4])],
        [
            constant("second", 1, np.int64), constant("front", [0], np.int64),
            constant("zero", 0), constant("one", 1), constant("two", 2), constant("five", 5), constant("ten", 10),
            constant("twenty", 20),
            constant("where", [[[0.5, 0.25, 0.5, 0.5], [0.9, 0.1, 0.2, 0.2]]]),
        ],
    )
    vocabulary(folder)
    save(helper.make_model(graph, opset_imports=[helper.make_opsetid("", 17)], ir_version=8), str(folder / WEIGHTS))
    return folder


@unittest.skipUnless(have("onnx", "onnxruntime", "numpy", "PIL"), "onnx, onnxruntime, numpy and pillow are needed")
class TinyModelTest(unittest.TestCase):
    """The adapter end to end, on a model built by the test."""

    @classmethod
    def setUpClass(cls):
        from PIL import Image

        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name)
        cls.bright, cls.dark = cls.root / "bright.png", cls.root / "dark.jpg"
        Image.new("RGB", (160, 80), "white").save(cls.bright)
        Image.new("RGB", (80, 160), "black").save(cls.dark)
        cls.finder = WordsDetector(str(tiny_model(cls.root / "tiny")), "cpu", things=("lamp", "kite"),
                                   settings=settings_in(cls.root))

    def test_what_is_named_is_found_where_it_is_as_shares_of_the_picture(self):
        bright, dark = self.finder.detect([self.bright, self.dark])
        self.assertEqual([d.label for d in bright], ["lamp", "kite"])
        # In the dark tall picture there is no lamp, and the kite's place is off its right edge: nothing.
        self.assertEqual(dark, [])
        lamp, kite = bright
        # The wide picture fills the top half of its square: a box on that half is the whole picture's height.
        self.assertEqual((lamp.cx, lamp.w), (0.5, 0.5))
        self.assertAlmostEqual(lamp.cy, 0.5)
        self.assertAlmostEqual(lamp.h, 1.0)
        # A box a fifth of the square tall is two fifths of the picture.
        self.assertAlmostEqual(kite.h, 0.4)
        self.assertAlmostEqual(kite.cy, 0.2)

    def test_only_what_is_asked_for_is_found(self):
        (found,) = self.finder.looking_for(["kite"]).detect([self.bright])
        self.assertEqual({d.label for d in found}, {"kite"})
        self.assertEqual(self.finder.things, ("lamp", "kite"))

    def test_the_bar_decides_what_counts(self):
        self.assertEqual(self.finder.detect([self.bright], 1.1), [[]])

    def test_a_model_that_does_not_take_names_is_refused(self):
        other = tiny_model(self.root / "other", takes=("pixel_values", "words", "attention_mask"))
        with self.assertRaises(ModelError) as raised:
            WordsDetector(str(other), "cpu", things=("lamp",), settings=settings_in(self.root)).detect([self.bright])
        self.assertIn("input_ids", str(raised.exception))

    def test_the_eval_tells_it_to_look_for_the_names_marked_in_the_pictures(self):
        pictures = self.root / "marked"
        pictures.mkdir(exist_ok=True)
        (pictures / "bright.png").write_bytes(self.bright.read_bytes())
        (pictures / "bright.txt").write_text("lamp 0.5 0.5 0.5 1.0\n")
        told = evals.run_pictures("detection", pictures=pictures, detector=self.finder.looking_for(["kite"]),
                                  record=self.root / "evals.jsonl")
        self.assertEqual((told["looked_for"], told["found"], told["made_up"]), (["lamp"], 1, 0))
        told = evals.run_pictures("detection", pictures=pictures, detector=self.finder, find=["kite", "lamp"],
                                  record=self.root / "evals.jsonl")
        self.assertEqual((told["looked_for"], told["found"], told["made_up"]), (["kite", "lamp"], 1, 1))


class EvalTest(unittest.TestCase):
    def test_a_detector_of_fixed_classes_cannot_be_told_what_to_find(self):
        class Fixed:
            name, model = "fixed", "made-up-eyes"

            def detect(self, images, confidence=0.35):
                return [[] for _ in images]

        with tempfile.TemporaryDirectory() as root:
            (Path(root) / "a.png").write_bytes(b"")
            (Path(root) / "a.txt").write_text("lamp 0.5 0.5 0.5 0.5\n")
            with self.assertRaisesRegex(evals.EvalError, "not things by name"):
                evals.run_pictures("detection", pictures=root, detector=Fixed(), find=["lamp"])
            status, out, err = run("eval", "detection", "--pictures", root, "--adapter", "onnx", "--find", "lamp",
                                   "--record", str(Path(root) / "e.jsonl"))
            self.assertEqual(status, 2)
            self.assertIn("not things by name", err)


if __name__ == "__main__":
    unittest.main()
