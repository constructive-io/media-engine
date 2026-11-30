"""Faces: found, cut out, put into numbers and grouped, without a model being downloaded.

The models themselves are never run here. The adapter is given stand-ins for
its two ONNX sessions that answer as the real ones are shaped to, so what is
tested is everything the engine does around them.
"""

import importlib.util
import math
import tempfile
import unittest
from pathlib import Path

from constructive_media import adapters, faces
from constructive_media.faces import Face, FaceError, Finder, store
from constructive_media.faces.onnx import FILES, MODEL, OnnxFaces, decode, iou, nms, quarters

from .support import needs_numpy, settings_in

HAVE_PILLOW = importlib.util.find_spec("PIL") is not None
needs_pillow = unittest.skipUnless(HAVE_PILLOW and importlib.util.find_spec("numpy"), "numpy and pillow are needed")


class AdapterTest(unittest.TestCase):
    def test_it_is_the_default_face_finder_and_mit(self):
        described = adapters.registry().describe("faces")
        self.assertEqual((described.name, described.license, described.origin), ("onnx", "MIT", "builtin"))
        finder = faces.finder(settings=settings_in("/nowhere"))
        self.assertIsInstance(finder, OnnxFaces)
        self.assertIsInstance(finder, Finder)
        self.assertEqual(finder.model, MODEL)

    def test_both_models_are_pinned(self):
        self.assertEqual(set(FILES), {"yunet.onnx", "sface.onnx"})
        for remote in FILES.values():
            self.assertRegex(remote.url, r"^https://huggingface\.co/opencv/.+/resolve/[0-9a-f]{40}/.+\.onnx$")
            self.assertRegex(remote.sha256, r"^[0-9a-f]{64}$")

    def test_a_file_that_is_not_a_picture_is_said_so(self):
        if not HAVE_PILLOW:
            self.skipTest("pillow is not installed")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "notes.jpg"
            path.write_text("not a picture")
            with self.assertRaises(FaceError) as raised:
                faces.upright(path)
            self.assertIn("notes.jpg", str(raised.exception))


class BoxesTest(unittest.TestCase):
    def test_overlap(self):
        self.assertEqual(iou([0, 0, 10, 10], [20, 20, 30, 30]), 0.0)
        self.assertAlmostEqual(iou([0, 0, 10, 10], [5, 0, 15, 10]), 50 / 150)

    def test_the_surest_of_overlapping_boxes_is_kept(self):
        kept = nms([[0, 0, 10, 10, 0.7], [1, 1, 11, 11, 0.9], [50, 50, 60, 60, 0.8]], 0.3)
        self.assertEqual([row[4] for row in kept], [0.9, 0.8])

    def test_quarters_cover_the_image_and_overlap(self):
        parts = quarters(1000, 800)
        self.assertEqual(parts[0], (0, 0, 600, 480))
        self.assertEqual(parts[-1], (400, 320, 1000, 800))


@needs_numpy
class DecodeTest(unittest.TestCase):
    """YuNet's three grids, read back into boxes and points."""

    def outputs(self, stride=16, cell=(10, 7), box=(0.5, 0.5, math.log(4), math.log(5)), score=0.81):
        import numpy as np

        found = {}
        for s in (8, 16, 32):
            cells = (640 // s) ** 2
            found[f"cls_{s}"] = np.zeros((1, cells, 1), np.float32)
            found[f"obj_{s}"] = np.zeros((1, cells, 1), np.float32)
            found[f"bbox_{s}"] = np.zeros((1, cells, 4), np.float32)
            found[f"kps_{s}"] = np.zeros((1, cells, 10), np.float32)
        row, col = cell
        index = row * (640 // stride) + col
        found[f"cls_{stride}"][0, index, 0] = score
        found[f"obj_{stride}"][0, index, 0] = 1.0
        found[f"bbox_{stride}"][0, index] = box
        found[f"kps_{stride}"][0, index] = [0.25, 0.25] * 5
        return found

    def test_a_cell_says_where_its_face_is(self):
        [row] = decode(self.outputs(), 0.6)
        # Centre (7.5, 10.5) cells of 16 pixels; 4 by 5 cells across.
        self.assertAlmostEqual(row[0], 7.5 * 16 - 32)
        self.assertAlmostEqual(row[1], 10.5 * 16 - 40)
        self.assertAlmostEqual(row[2], 7.5 * 16 + 32)
        self.assertAlmostEqual(row[3], 10.5 * 16 + 40)
        self.assertAlmostEqual(row[4], math.sqrt(0.81), places=5)
        self.assertAlmostEqual(row[5], 7.25 * 16)
        self.assertAlmostEqual(row[6], 10.25 * 16)

    def test_an_unsure_cell_is_no_face(self):
        self.assertEqual(decode(self.outputs(score=0.2), 0.6), [])


@needs_pillow
class AlignTest(unittest.TestCase):
    def test_points_moved_by_a_similarity_are_found_again(self):
        import numpy as np

        from constructive_media.faces.align import TEMPLATE_112, similarity

        angle, scale, shift = 0.3, 2.5, np.array([40.0, -12.0])
        turn = np.array([[math.cos(angle), -math.sin(angle)], [math.sin(angle), math.cos(angle)]])
        source = (np.asarray(TEMPLATE_112) - shift) @ np.linalg.inv(scale * turn).T
        matrix = similarity(source, TEMPLATE_112)
        moved = source @ matrix[:, :2].T + matrix[:, 2]
        np.testing.assert_allclose(moved, TEMPLATE_112, atol=1e-6)

    def test_the_face_is_cut_out_as_a_square(self):
        from PIL import Image

        from constructive_media.faces.align import TEMPLATE_112, crop

        image = Image.new("RGB", (400, 300), "white")
        points = [(x * 2 + 50, y * 2 + 20) for x, y in TEMPLATE_112]
        cut = crop(image, points, 112)
        self.assertEqual(cut.size, (112, 112))
        self.assertEqual(cut.getpixel((56, 56)), (255, 255, 255))


class _Session:
    """Stands in for an ONNX Runtime session: one input, named outputs, fixed answers."""

    def __init__(self, inputs, outputs):
        self._input, self._outputs = inputs, outputs
        self.shapes = []

    def get_inputs(self):
        return [type("Input", (), {"name": self._input})()]

    def get_outputs(self):
        return [type("Output", (), {"name": name})() for name in self._outputs]

    def run(self, names, feed):
        self.shapes.append(next(iter(feed.values())).shape)
        return [self._outputs[name] for name in (names or self._outputs)]


@needs_pillow
class FinderTest(unittest.TestCase):
    def finder(self, outputs):
        import numpy as np

        finder = OnnxFaces(settings=settings_in("/nowhere"))
        finder._finder = _Session("input", outputs)
        finder._namer = _Session("data", {"fc1": np.arange(1, 129, dtype=np.float32)[None]})
        return finder

    def test_a_face_is_found_measured_and_put_into_numbers(self):
        import numpy as np
        from PIL import Image

        outputs = DecodeTest().outputs(stride=32, cell=(5, 5), box=(0.5, 0.5, math.log(3), math.log(3)), score=0.9)
        # Five points spread over the face, as a frontal face's are.
        outputs["kps_32"][0, 5 * 20 + 5] = [-0.4, -0.3, 1.4, -0.3, 0.5, 0.4, -0.1, 1.0, 1.1, 1.0]
        finder = self.finder(outputs)
        image = Image.new("RGB", (1280, 640), "gray")
        [face] = finder.faces(image)
        # The image was shown at half size: the box is twice as big in the image.
        self.assertAlmostEqual(face.w, 96 * 2 / 1280, places=4)
        self.assertAlmostEqual(face.x + face.w / 2, 5.5 * 32 * 2 / 1280, places=4)
        self.assertEqual(len(face.landmarks), 10)
        self.assertAlmostEqual(float(np.linalg.norm(face.embedding)), 1.0, places=5)
        self.assertEqual(finder._finder.shapes, [(1, 3, 640, 640)])
        self.assertEqual(finder._namer.shapes, [(1, 3, 112, 112)])
        self.assertTrue(store.clear(face, 1280))

    def test_a_large_photograph_is_also_looked_at_in_quarters(self):
        from PIL import Image

        finder = self.finder(DecodeTest().outputs(score=0.0))
        self.assertEqual(finder.faces(Image.new("RGB", (3000, 2000))), [])
        self.assertEqual(len(finder._finder.shapes), 5)


class ClearTest(unittest.TestCase):
    def face(self, **changes):
        values = dict(x=0.4, y=0.4, w=0.1, h=0.12, score=0.9,
                      landmarks=(0.42, 0.44, 0.47, 0.44, 0.45, 0.47, 0.43, 0.5, 0.47, 0.5))
        values.update(changes)
        return Face(**values)

    def test_a_large_sure_face_turned_to_the_camera_is_clear(self):
        self.assertTrue(store.clear(self.face(), 1000))

    def test_small_unsure_or_turned_away_faces_are_not(self):
        self.assertFalse(store.clear(self.face(), 300))
        self.assertFalse(store.clear(self.face(score=0.65), 1000))
        self.assertFalse(store.clear(self.face(landmarks=(0.42, 0.44, 0.43, 0.44, 0.45, 0.47, 0.43, 0.5, 0.47, 0.5)), 1000))


@needs_numpy
class GroupingTest(unittest.TestCase):
    def people(self, counts, spread=0.05, seed=3):
        import numpy as np

        rng = np.random.default_rng(seed)
        rows, truth = [], []
        for person, count in enumerate(counts):
            centre = rng.normal(size=128)
            for _ in range(count):
                vector = centre / np.linalg.norm(centre) + rng.normal(scale=spread, size=128)
                rows.append(vector / np.linalg.norm(vector))
                truth.append(person)
        return np.asarray(rows, dtype=np.float32), truth

    def test_faces_of_one_person_end_in_one_group_and_two_people_in_two(self):
        vectors, truth = self.people([12, 7, 3])
        labels = store.whispers(store.neighbours(vectors, store.LINK))
        found = {}
        for label, person in zip(labels, truth):
            found.setdefault(person, set()).add(label)
        self.assertTrue(all(len(groups) == 1 for groups in found.values()), found)
        self.assertEqual(len({next(iter(groups)) for groups in found.values()}), 3)

    def test_a_face_like_nobody_is_alone(self):
        import numpy as np

        vectors, _ = self.people([5])
        stranger = np.zeros((1, 128), np.float32)
        stranger[0, 0] = 1.0
        labels = store.whispers(store.neighbours(np.vstack([vectors, stranger]), store.LINK))
        self.assertNotIn(labels[-1], labels[:-1])
