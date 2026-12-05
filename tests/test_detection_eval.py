"""A detector checked on pictures whose things are known.

No model looks here: a stand-in does, and is told what to find. The pictures are empty files, since only
a detector opens them.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from constructive_media import adapters, evals
from constructive_media.detection import Detection, common
from constructive_media.detection.check import Known, LabelError, agree, known, overlap, pictures

from .test_cli import run


class StandIn:
    """A detector that gives, for each picture, the boxes it was told to."""

    name = "stand-in"
    model = "made-up-eyes"

    def __init__(self, sees):
        self.sees = sees
        self.asked = []

    def detect(self, images, confidence=0.35):
        self.asked.append(confidence)
        return [[box for box in self.sees.get(Path(image).stem, []) if box.confidence >= confidence]
                for image in images]


def folder_of(root, things):
    """A folder with one empty picture for each name, and what is in it written beside it."""
    for name, lines in things.items():
        (Path(root) / f"{name}.png").write_bytes(b"")
        (Path(root) / f"{name}.txt").write_text("\n".join(lines))
    return Path(root)


class Names(unittest.TestCase):
    def test_a_thing_goes_by_one_name_whatever_a_model_calls_it(self):
        self.assertEqual([common(name) for name in ("motorbike", "Sofa", "tvmonitor", "dining  table", "person")],
                         ["motorcycle", "couch", "tv", "dining table", "person"])


class Labels(unittest.TestCase):
    def test_each_line_is_a_name_and_a_box_and_a_name_may_be_several_words(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "kitchen.txt"
            path.write_text("person 0.4 0.5 0.2 0.6\n\n# the far wall\ndining table 0.5 0.85 0.9 0.25  # in front\nsofa 0.1 0.1 0.2 0.2\n")
            self.assertEqual(known(path), [Known("person", 0.4, 0.5, 0.2, 0.6), Known("dining table", 0.5, 0.85, 0.9, 0.25),
                                           Known("couch", 0.1, 0.1, 0.2, 0.2)])

    def test_a_line_that_is_not_a_name_and_a_box_is_named_with_its_place(self):
        for line in ("person 0.4 0.5 0.2", "0.4 0.5 0.2 0.6", "person 0.4 0.5 0.2 wide", "person 0.4 0.5 0.2 1.6",
                     "person 0.4 0.5 0 0.6"):
            with self.subTest(line=line), tempfile.TemporaryDirectory() as root:
                path = Path(root) / "hall.txt"
                path.write_text(f"person 0.5 0.5 0.1 0.1\n{line}\n")
                with self.assertRaises(LabelError) as raised:
                    known(path)
                self.assertIn("hall.txt:2", str(raised.exception))

    def test_only_a_picture_with_its_things_beside_it_is_taken(self):
        with tempfile.TemporaryDirectory() as root:
            folder_of(root, {"b": ["person 0.5 0.5 0.1 0.1"], "a": []})
            (Path(root) / "alone.jpg").write_bytes(b"")
            (Path(root) / "notes.txt").write_text("not a picture's")
            self.assertEqual([picture.name for picture, _ in pictures(root)], ["a.png", "b.png"])
            with self.assertRaises(LabelError):
                pictures(Path(root) / "nowhere")


class Agreed(unittest.TestCase):
    def test_two_boxes_overlap_by_the_share_of_their_ground_they_both_cover(self):
        one = Known("person", 0.5, 0.5, 0.4, 0.4)
        self.assertAlmostEqual(overlap(one, one), 1.0)
        self.assertAlmostEqual(overlap(one, Known("person", 0.7, 0.5, 0.4, 0.4)), 1 / 3)
        self.assertEqual(overlap(one, Known("person", 0.95, 0.5, 0.1, 0.1)), 0.0)

    def test_a_thing_is_found_once_by_the_surest_box_of_its_name_that_covers_it(self):
        things = [Known("person", 0.3, 0.5, 0.2, 0.6), Known("dog", 0.7, 0.7, 0.2, 0.2)]
        found = [
            Detection("person", 0.6, 0.31, 0.5, 0.2, 0.6),
            Detection("person", 0.9, 0.3, 0.5, 0.2, 0.6),   # surer: this one finds the person
            Detection("cat", 0.8, 0.7, 0.7, 0.2, 0.2),      # where the dog is, by another name
            Detection("person", 0.5, 0.9, 0.1, 0.1, 0.1),   # where nothing is
        ]
        told = agree(things, found)
        self.assertEqual([(thing.label, box.confidence) for thing, box in told.found], [("person", 0.9)])
        self.assertEqual([thing.label for thing in told.missed], ["dog"])
        self.assertEqual(sorted(box.confidence for box in told.made_up), [0.5, 0.6, 0.8])
        self.assertAlmostEqual(told.value, 2 * 1 / (2 * 1 + 1 + 3))

    def test_an_older_name_for_a_thing_finds_it(self):
        told = agree([Known("couch", 0.5, 0.5, 0.5, 0.5)], [Detection("sofa", 0.9, 0.5, 0.5, 0.5, 0.5)])
        self.assertEqual((len(told.found), told.value), (1, 1.0))

    def test_nothing_found_where_nothing_is_agrees_wholly(self):
        self.assertEqual(agree([], []).value, 1.0)
        self.assertEqual(agree([], [Detection("person", 0.9, 0.5, 0.5, 0.5, 0.5)]).value, 0.0)
        self.assertEqual(agree([Known("person", 0.5, 0.5, 0.5, 0.5)], []).value, 0.0)


class Ran(unittest.TestCase):
    THINGS = {
        "street": ["person 0.3 0.5 0.2 0.6", "car 0.7 0.6 0.4 0.3"],
        "yard": ["dog 0.5 0.5 0.3 0.3"],
        "wall": [],
    }

    def test_the_engine_brings_an_eval_for_detection(self):
        (one,) = evals.Evals().of("detection")
        self.assertEqual((one.name, one.origin, one.tries), ("things", adapters.BUILTIN, 1))

    def test_each_picture_is_scored_and_the_whole_counted_by_name(self):
        sees = {
            "street": [Detection("person", 0.9, 0.3, 0.5, 0.2, 0.6), Detection("car", 0.8, 0.7, 0.6, 0.4, 0.3)],
            "yard": [Detection("cat", 0.7, 0.5, 0.5, 0.3, 0.3), Detection("dog", 0.2, 0.5, 0.5, 0.3, 0.3)],
        }
        said = []
        with tempfile.TemporaryDirectory() as root:
            record = Path(root) / "evals.jsonl"
            told = evals.run_pictures("detection", pictures=folder_of(Path(root), self.THINGS),
                                      detector=StandIn(sees), record=record, tell=said.append)
            written = json.loads(record.read_text())
        self.assertEqual(said, ["detection (stand-in, made-up-eyes): things: 2 of 3 pictures passed, bar 80%: failed"])
        self.assertFalse(told["passed"])
        self.assertEqual((told["there"], told["found"], told["made_up"]), (3, 2, 1))
        self.assertEqual((told["found_share"], told["made_up_share"]), (0.6667, 0.3333))
        self.assertEqual(told["names"]["dog"], {"there": 1, "found": 0, "made_up": 0})
        self.assertEqual(told["names"]["cat"], {"there": 0, "found": 0, "made_up": 1})
        self.assertEqual([(Path(one["file"]).stem, one["ok"]) for one in told["lines"]],
                         [("street", True), ("wall", True), ("yard", False)])
        self.assertEqual(told["lines"][2]["reason"], "0 of 1 found, 1 made up")
        self.assertEqual((written["adapter"], written["model"], written["confidence"]),
                         ("stand-in", "made-up-eyes", 0.35))

    def test_a_box_counts_from_the_bar_it_is_run_at(self):
        sees = {"yard": [Detection("dog", 0.2, 0.5, 0.5, 0.3, 0.3)]}
        with tempfile.TemporaryDirectory() as root:
            folder = folder_of(Path(root), {"yard": self.THINGS["yard"]})
            watcher = StandIn(sees)
            low = evals.run_pictures("detection", pictures=folder, detector=watcher, confidence=0.1,
                                     record=Path(root) / "evals.jsonl")
            usual = evals.run_pictures("detection", pictures=folder, detector=watcher, record=Path(root) / "evals.jsonl")
        self.assertEqual((low["found"], usual["found"], watcher.asked), (1, 0, [0.1, 0.35]))
        self.assertTrue(low["passed"])

    def test_a_picture_the_detector_breaks_on_fails_and_the_rest_are_looked_at(self):
        class Breaks(StandIn):
            def detect(self, images, confidence=0.35):
                if Path(images[0]).stem == "street":
                    raise RuntimeError("the picture\n could not be opened")
                return super().detect(images, confidence)

        with tempfile.TemporaryDirectory() as root:
            told = evals.run_pictures("detection", pictures=folder_of(Path(root), self.THINGS),
                                      detector=Breaks({}), record=Path(root) / "evals.jsonl")
        self.assertEqual([one["ok"] for one in told["lines"]], [False, True, False])
        self.assertEqual(told["lines"][0]["reason"], "error: the picture could not be opened")

    def test_a_folder_with_nothing_to_check_or_a_file_that_cannot_be_read_is_said(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaisesRegex(evals.EvalError, "no picture there has a .txt"):
                evals.run_pictures("detection", pictures=root, detector=StandIn({}))
            folder_of(Path(root), {"yard": ["dog in the middle"]})
            with self.assertRaisesRegex(evals.EvalError, "yard.txt:1"):
                evals.run_pictures("detection", pictures=root, detector=StandIn({}))


class Command(unittest.TestCase):
    def test_media_eval_detection_says_what_was_found_and_made_up(self):
        sees = {"street": [Detection("person", 0.9, 0.3, 0.5, 0.2, 0.6), Detection("truck", 0.8, 0.7, 0.6, 0.4, 0.3)]}
        registry = adapters.Registry()
        registry.register(adapters.Adapter("detection", "stand-in", lambda: StandIn(sees), "LicenseRef-made-up",
                                           origin="a-plugin"), default=True)
        with tempfile.TemporaryDirectory() as root, mock.patch("constructive_media.adapters._registry", registry):
            folder = Path(root) / "pictures"
            folder.mkdir()
            folder_of(folder, {"street": Ran.THINGS["street"]})
            record = Path(root) / "evals.jsonl"
            status, out, err = run("eval", "detection", "--pictures", str(folder), "--record", str(record))
            self.assertEqual((status, err), (1, ""))
            self.assertIn("detection (stand-in, made-up-eyes): things: 0 of 1 pictures passed, bar 80%: failed", out)
            self.assertIn("1 of 2 things found (50%); 1 boxes made up (50% of what it gave)", out)
            self.assertIn("  car: 0 of 1 found, 0 made up", out)
            self.assertIn("  truck: 0 of 0 found, 1 made up", out)
            status, out, err = run("eval", "detection", "--pictures", str(folder), "--record", str(record), "--json")
            self.assertEqual((status, json.loads(out)["names"]["person"]), (1, {"there": 1, "found": 1, "made_up": 0}))

    def test_it_asks_for_pictures_and_a_bar_that_is_a_share(self):
        status, out, err = run("eval", "detection")
        self.assertEqual(status, 2)
        self.assertIn("--pictures", err)
        with tempfile.TemporaryDirectory() as root:
            status, out, err = run("eval", "detection", "--pictures", root, "--confidence", "35")
            self.assertEqual(status, 2)
            self.assertIn("from 0 to 1", err)
            status, out, err = run("eval", "detection", "--pictures", root, "--record", str(Path(root) / "e.jsonl"))
            self.assertEqual(status, 2)
            self.assertIn("no picture there", err)


if __name__ == "__main__":
    unittest.main()
