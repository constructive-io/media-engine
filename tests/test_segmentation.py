"""Segmentation: a picture told apart by name, and the shapes drawn from it."""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from constructive_media import adapters, segmentation
from constructive_media.models import ModelError
from constructive_media.segmentation import NOTHING, SegmentationError, Segmenter, Segments, shapes
from constructive_media.segmentation.words import DEFAULT_MODEL, KNOWN, MERGES, VOCAB, WEIGHTS, WordsSegmenter, squares

from .support import settings_in
from .test_cli import run

PICTURES = all(importlib.util.find_spec(name) for name in ("numpy", "PIL"))
NUMPY = importlib.util.find_spec("numpy") is not None


class AdapterTest(unittest.TestCase):
    """What can be said of the adapter without loading a model."""

    def test_it_is_the_default_segmenter_and_mit(self):
        self.assertIn("segmentation", adapters.SLOTS)
        described = adapters.registry().describe("segmentation")
        self.assertEqual((described.name, described.license, described.origin), ("words", "MIT", "builtin"))
        self.assertIsInstance(segmentation.segmenter(settings=settings_in("/nowhere")), WordsSegmenter)

    def test_it_is_a_segmenter_before_anything_heavy_is_imported(self):
        made = WordsSegmenter(settings=settings_in("/nowhere"))
        self.assertIsInstance(made, Segmenter)
        self.assertEqual((made.name, made.model, made.device), ("words", DEFAULT_MODEL, "auto"))

    def test_the_model_and_device_come_from_settings(self):
        settings = settings_in("/nowhere", device="cpu", models={"segmentation": "/made-up/model"})
        self.assertEqual(WordsSegmenter(settings=settings).model, "/made-up/model")
        self.assertEqual(WordsSegmenter("other", "mps", settings=settings).device, "mps")

    def test_every_known_model_is_permissive_and_pinned(self):
        self.assertIn(DEFAULT_MODEL, KNOWN)
        for name, known in KNOWN.items():
            with self.subTest(model=name):
                self.assertIn(known.license, adapters.PERMISSIVE)
                self.assertEqual(set(known.files), {WEIGHTS, VOCAB, MERGES})
                for remote in known.files.values():
                    self.assertRegex(remote.url, r"^https://.+/resolve/[0-9a-f]{40}/")
                    self.assertRegex(remote.sha256, r"^[0-9a-f]{64}$")

    def test_a_model_that_is_neither_known_nor_a_folder_is_named(self):
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaises(ModelError) as raised:
                WordsSegmenter(folder, settings=settings_in(folder)).folder()
        self.assertIn("it is not one of clipseg_rd64", str(raised.exception))
        self.assertIn("lacks model.onnx, vocab.json, merges.txt", str(raised.exception))

    def test_a_large_picture_is_looked_at_in_squares_that_overlap_and_cover_it(self):
        self.assertEqual(squares(200, 200), [(0, 0, 200)])
        self.assertEqual(squares(300, 200), [(0, 0, 200), (100, 0, 200)])
        self.assertEqual(squares(300, 200, 400), squares(300, 200))
        self.assertEqual(squares(300, 200, 100), [
            (left, top, 100) for top in (0, 50, 100) for left in (0, 50, 100, 150, 200)])
        self.assertEqual(squares(170, 80, 100), [(0, 0, 80), (40, 0, 80), (80, 0, 80), (90, 0, 80)])
        with self.assertRaises(SegmentationError):
            squares(300, 200, 4)


class Tokens:
    """A stand-in vocabulary: a name is its letters."""

    end = 1

    def encode(self, text):
        return [0, *(ord(letter) for letter in text), 1]


class Halves:
    """A stand-in model: the first name fits where a picture is light and the second where it is dark."""

    def __init__(self):
        self.asked = []

    def run(self, outputs, given):
        import numpy as np

        self.asked.append({name: value.shape for name, value in given.items()})
        light = given["pixel_values"][:, 0] > 0
        sure = np.where(light, 4.0, -4.0).astype(np.float32)
        sure[1::2] *= -1
        return [sure]


@unittest.skipUnless(PICTURES, "needs numpy and pillow")
class SegmentTest(unittest.TestCase):
    def setUp(self):
        from PIL import Image

        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)
        picture = Image.new("RGB", (120, 80), (250, 250, 250))
        picture.paste((5, 5, 5), (60, 0, 120, 80))
        self.picture = self.folder / "made-up-yard.png"
        picture.save(self.picture)
        self.segmenter = WordsSegmenter(settings=settings_in(self.folder))
        self.model = Halves()
        self.segmenter._loaded.update(session=self.model, size=32, tokenizer=Tokens())

    def test_every_pixel_is_scored_for_every_name(self):
        told = self.segmenter.segment(self.picture, ["Snow", " coal "])
        self.assertEqual((told.names, told.scores.shape), (("snow", "coal"), (2, 80, 120)))
        self.assertEqual(self.model.asked, [{"pixel_values": (2, 3, 32, 32), "input_ids": (2, 6),
                                             "attention_mask": (2, 6)}] * 2)
        labels = told.labels()
        self.assertTrue((labels[:, :50] == 0).all() and (labels[:, 70:] == 1).all())
        self.assertTrue((told.labels(0.999) == NOTHING).all())

    def test_a_tiled_picture_is_scored_as_one(self):
        told = self.segmenter.segment(self.picture, ["snow", "coal"], tile=40)
        self.assertEqual(len(self.model.asked), 3 * 5)
        labels = told.labels()
        self.assertTrue((labels[:, :50] == 0).all() and (labels[:, 70:] == 1).all())

    def test_names_are_needed_and_short(self):
        with self.assertRaises(SegmentationError):
            self.segmenter.segment(self.picture, [])
        with self.assertRaises(SegmentationError) as raised:
            self.segmenter.segment(self.picture, ["a name much too long to be one"])
        self.assertIn("fewer words", str(raised.exception))

    def test_the_command_writes_the_shapes_on_the_map(self):
        out, painted = self.folder / "yard.geojson", self.folder / "yard.png"
        with mock.patch("constructive_media.segmentation.segmenter", return_value=self.segmenter):
            status, said, _ = run("segment", str(self.picture), "--find", "snow, coal", "--keep", "coal",
                                  "--bbox=-122.42,37.77,-122.41,37.78", "--cell", "4", "--out", str(out),
                                  "--picture", str(painted))
        self.assertEqual(status, 0)
        written = json.loads(out.read_text())
        self.assertEqual([one["properties"]["name"] for one in written["features"]], ["coal"])
        self.assertEqual(written["bbox"], [-122.42, 37.77, -122.41, 37.78])
        (ring,) = written["features"][0]["geometry"]["coordinates"]
        self.assertEqual(sorted({point[0] for point in ring}), [-122.415, -122.41])
        self.assertEqual(sorted({point[1] for point in ring}), [37.77, 37.78])
        self.assertIn("coal: 1 patches, 50.0% of the picture", said)
        self.assertTrue(painted.is_file())

    def test_the_command_says_what_is_wrong_in_a_line(self):
        for arguments, wrong in (
            (("--find", " , "), "--find takes the names"),
            (("--find", "snow", "--keep", "coal"), "--keep names what --find does not: coal"),
            (("--find", "snow", "--bbox=1,2,3"), "--bbox is west,south,east,north"),
            (("--find", "snow", "--picture", str(self.picture)), "files of their own"),
            (("--find", "snow", "--out", "same", "--picture", "same"), "files of their own"),
        ):
            with self.subTest(arguments=arguments):
                status, _, error = run("segment", str(self.picture), *arguments)
                self.assertEqual(status, 1)
                self.assertIn(wrong, error)


@unittest.skipUnless(NUMPY, "needs numpy")
class ShapesTest(unittest.TestCase):
    def grid(self, *rows):
        import numpy as np

        return np.array([[int(letter) if letter != "." else NOTHING for letter in row] for row in rows])

    def test_a_cell_takes_the_label_most_of_its_pixels_have(self):
        labels = self.grid("0011", "0.11", "..00", "..01")
        self.assertEqual(shapes.coarse(labels, 2).tolist(), [[0, 1], [NOTHING, 0]])
        self.assertEqual(shapes.coarse(labels, 3).tolist(), [[0, 1], [NOTHING, 1]])

    def test_a_lone_cell_takes_the_label_round_it(self):
        grid = self.grid("000", "010", "000")
        self.assertEqual(shapes.settled(grid).tolist(), [[0, 0, 0]] * 3)

    def test_a_patch_is_walked_with_its_hole(self):
        grid = self.grid("....", ".000", ".0.0", ".000")
        (patch,) = shapes.patches(grid, 0, smallest=1)
        outer, hole = patch
        self.assertEqual((shapes.area(outer), shapes.area(hole)), (9.0, -1.0))
        self.assertEqual(sorted(outer), [(1.0, 1.0), (1.0, 4.0), (4.0, 1.0), (4.0, 4.0)])

    def test_a_hole_that_touches_the_outside_at_a_corner_is_a_ring_of_its_own(self):
        grid = self.grid("000", "0.0", "00.")
        (patch,) = shapes.patches(grid, 0, smallest=1, slack=0)
        outer, hole = patch
        self.assertEqual((shapes.area(outer), shapes.area(hole)), (8.0, -1.0))
        for ring in patch:
            self.assertEqual(len(set(ring)), len(ring))

    def test_a_cell_partly_in_the_picture_counts_for_the_part_that_is(self):
        import numpy as np

        drawn = shapes.geojson(np.zeros((10, 10), dtype=int), ("lawn",), cell=4, settle=0)
        self.assertEqual([one["properties"]["share"] for one in drawn["features"]], [1.0])

    def test_cells_that_touch_at_a_corner_are_two_patches(self):
        grid = self.grid("00..", "00..", "..00", "..00")
        self.assertEqual(len(shapes.patches(grid, 0, smallest=1)), 2)

    def test_what_is_too_small_is_left_out_and_stairs_are_straightened(self):
        grid = self.grid("0....", "00...", "000..", "0000.", ".....", "....0")
        (patch,) = shapes.patches(grid, 0, smallest=2, slack=0.75)
        self.assertEqual(sorted(patch[0]), [(0.0, 0.0), (0.0, 4.0), (4.0, 4.0)])

    def test_shapes_are_shares_of_the_picture_or_places_on_a_map(self):
        import numpy as np

        labels = np.full((40, 80), NOTHING)
        labels[:20, :40] = 1
        drawn = shapes.geojson(labels, ("lawn", "sand"), cell=4, settle=0)
        (feature,) = drawn["features"]
        self.assertEqual((feature["id"], feature["properties"]), ("sand.1", {"name": "sand", "share": 0.25}))
        self.assertEqual(feature["geometry"]["coordinates"],
                         [[[0.0, 0.0], [0.5, 0.0], [0.5, 0.5], [0.0, 0.5], [0.0, 0.0]]])
        placed = shapes.geojson(labels, ("lawn", "sand"), cell=4, settle=0, bbox=(-122.42, 37.77, -122.41, 37.78))
        (ring,) = placed["features"][0]["geometry"]["coordinates"]
        self.assertEqual(ring[0], ring[-1])
        self.assertGreater(shapes.area(ring), 0)   # against the clock, as GeoJSON has it
        self.assertEqual({tuple(point) for point in ring},
                         {(-122.42, 37.78), (-122.415, 37.78), (-122.415, 37.775), (-122.42, 37.775)})
        self.assertAlmostEqual(placed["features"][0]["properties"]["area_m2"], 0.25 * 880.0 * 1113.2, delta=200)
        with self.assertRaises(SegmentationError):
            shapes.geojson(labels, ("lawn", "sand"), bbox=(1, 2, 0, 3))


if __name__ == "__main__":
    unittest.main()
