"""Reading the words on a picture: the slot, the built-in reader's arithmetic, and the client for servers.

No model runs here. The built-in reader is handed two stand-ins for its models: one that marks the dark pixels of
a picture as text, and one that "reads" each line it is handed by how long it is. The client for servers is
pointed at a small server on this machine that writes down what it was sent and answers as the test tells it to.
"""

import importlib.util
import json
import math
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from constructive_media import adapters, reading
from constructive_media.reading import Line, Reading, ReadingError, Spec
from constructive_media.settings import Settings

PICTURES = all(importlib.util.find_spec(name) for name in ("numpy", "PIL", "scipy"))

#: A reader's list of characters, as a model's inference.yml has it: plain, quoted, and a quote itself.
CHARACTERS = """PostProcess:
  name: CTCLabelDecode
  character_dict:
  - L
  - O
  - N
  - G
  - S
  - H
  - R
  - T
  - ''''
  - ':'
"""


class SpecTest(unittest.TestCase):
    def test_a_reader_is_named_by_its_adapter_and_may_say_its_model_and_server(self):
        self.assertEqual(reading.spec("onnx"), Spec("onnx"))
        self.assertEqual(reading.spec("onnx:ppocrv6_small"), Spec("onnx", "ppocrv6_small"))
        self.assertEqual(reading.spec("http:a-reader:latest"), Spec("http", "a-reader:latest"))
        self.assertEqual(reading.spec("http:org/a-reader@http://127.0.0.1:8090/v1"),
                         Spec("http", "org/a-reader", "http://127.0.0.1:8090/v1"))
        self.assertEqual(str(reading.spec("http:org/a-reader@http://127.0.0.1:8090/v1")),
                         "http:org/a-reader@http://127.0.0.1:8090/v1")

    def test_what_names_no_reader_is_refused(self):
        for text in ("", "on nx", ":model", "http:model@ftp://host"):
            with self.subTest(text=text), self.assertRaises(ReadingError):
                reading.spec(text)

    def test_the_slot_is_known_and_filled_by_two_built_in_readers(self):
        self.assertIn("reading", adapters.SLOTS)
        filled = {a.name: a for a in adapters.registry().available("reading")}
        self.assertEqual(set(filled) & {"onnx", "http"}, {"onnx", "http"})
        self.assertEqual(adapters.registry().describe("reading").name, "onnx")
        for adapter in filled.values():
            if adapter.origin == adapters.BUILTIN:
                self.assertIn(adapter.license, adapters.PERMISSIVE)

    def test_a_reading_is_kept_and_read_back_whole(self):
        got = Reading("ONE\nTWO", (Line("ONE", (0.1, 0.2, 0.3, 0.05), 0.9), Line("TWO")), "onnx", "m", 1.5,
                      True, ("a table",))
        self.assertEqual(Reading.from_dict(json.loads(json.dumps(got.as_dict()))), got)
        self.assertEqual(got.words, ["ONE", "TWO"])

    def test_a_reader_named_with_a_model_is_built_with_that_model(self):
        with tempfile.TemporaryDirectory() as home:
            settings = Settings.from_env({"CONSTRUCTIVE_MEDIA_HOME": home})
            built = reading.reader("onnx:ppocrv6_small", settings=settings)
            self.assertEqual((built.name, built.model), ("onnx", "ppocrv6_small"))
            built = reading.reader("onnx:/a/folder", settings=settings)
            self.assertEqual(built.model, "/a/folder")
            # Settings given are the reader's, though no spec names a model.
            own = Settings.from_env({"CONSTRUCTIVE_MEDIA_HOME": home, "CONSTRUCTIVE_MEDIA_MODEL_READING": "/b/folder"})
            self.assertEqual(reading.reader(settings=own).model, "/b/folder")
            self.assertEqual(reading.reader("onnx", settings=own).model, "/b/folder")


@unittest.skipUnless(PICTURES, "needs numpy, pillow and scipy")
class ArithmeticTest(unittest.TestCase):
    def test_the_characters_are_read_from_the_models_own_list(self):
        from constructive_media.reading.onnx import characters, post_process

        self.assertEqual(characters(CHARACTERS), list("LONGSHRT") + ["'", ":"])
        self.assertEqual(characters('PostProcess:\n  character_dict:\n  - "é"\n  - "\\u00e8"\n  - "\\""\n'),
                         ["é", "è", '"'])
        self.assertEqual(post_process("PostProcess:\n  box_thresh: 0.45\n  thresh: 0.2\n  unclip_ratio: 1.4\n"
                                      "PreProcess:\n  thresh: 9\n"),
                         {"box_thresh": 0.45, "thresh": 0.2, "unclip_ratio": 1.4})

    def test_a_line_is_spelled_from_its_steps_once_each_with_blanks_between(self):
        import numpy as np

        from constructive_media.reading.onnx import decode

        steps = [1, 1, 0, 1, 2, 2, 0, 0]          # a a _ a b b _ _  ->  "aab"
        scores = np.full((len(steps), 4), 0.01)
        for k, index in enumerate(steps):
            scores[k, index] = 0.9 if k else 0.6
        text, sure = decode(scores, ["a", "b"])
        self.assertEqual(text, "aab")
        self.assertAlmostEqual(sure, (0.6 + 0.9 + 0.9) / 3)
        # The step after the last known character is a space.
        self.assertEqual(decode(np.eye(4)[[1, 3, 2]], ["a", "b"])[0], "a b")

    def test_the_smallest_rectangle_around_a_tilted_line_is_found_at_its_angle(self):
        import numpy as np

        from constructive_media.reading.onnx import corners, smallest_rectangle

        tilt = math.radians(4)
        along = np.linspace(-100, 100, 201)
        across = np.linspace(-6, 6, 13)
        points = np.array([(200 + a * math.cos(tilt) - b * math.sin(tilt), 50 + a * math.sin(tilt) + b * math.cos(tilt))
                           for a in along for b in across]).round()
        (cx, cy), (w, h), angle = smallest_rectangle(points)
        self.assertAlmostEqual(cx, 200, delta=1.5)
        self.assertAlmostEqual(cy, 50, delta=1.5)
        self.assertAlmostEqual(w, 201, delta=4)
        self.assertAlmostEqual(h, 13, delta=3)
        self.assertAlmostEqual(math.degrees(angle), 4, delta=1)
        top_left, top_right, bottom_right, bottom_left = corners(((cx, cy), (w, h), angle))
        self.assertLess(top_left[0], top_right[0])
        self.assertLess(top_left[1], bottom_left[1])

    def test_patches_of_text_become_boxes_and_noise_does_not(self):
        import numpy as np

        from constructive_media.reading.onnx import boxes_from

        found = np.zeros((100, 200), dtype=np.float32)
        found[10:20, 10:150] = 0.9               # a line
        found[50:60, 30:90] = 0.3                # a faint patch: found, but not sure enough on average
        found[80, 5] = 0.9                       # a speck
        boxes = boxes_from(found)
        self.assertEqual(len(boxes), 1)
        xs, ys = [p[0] for p in boxes[0]], [p[1] for p in boxes[0]]
        # Grown a little past the patch, as the finder was trained to have it.
        self.assertLess(min(xs), 10)
        self.assertGreater(max(xs), 149)
        self.assertLess(min(ys), 10)
        self.assertGreater(max(ys), 19)

    def test_boxes_are_read_in_rows_and_a_line_written_downwards_comes_last(self):
        from constructive_media.reading.onnx import in_reading_order

        def box(x0, y0, x1, y1):
            return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]

        right, left, below = box(200, 12, 300, 32), box(10, 10, 100, 30), box(10, 60, 300, 80)
        stamp = box(400, 0, 420, 200)            # taller than wide: written downwards, across every row
        self.assertEqual(in_reading_order([stamp, below, right, left]), [[left, right], [below], [stamp]])
        # A short box to the left of a taller one on the same row stays on that row.
        tall, short = box(200, 8, 300, 40), box(10, 18, 100, 30)
        self.assertEqual(in_reading_order([tall, short]), [[short, tall]])


class StandIn:
    """A stand-in for one of the reader's models: `run` as ONNX Runtime has it."""

    def __init__(self, answer):
        self.answer = answer

    def get_inputs(self):
        return [mock.Mock(name="x")]

    def run(self, _outputs, feed):
        return [self.answer(next(iter(feed.values())))]


def finder(tensor):
    """Text is wherever the picture is dark."""
    return (tensor.mean(axis=1, keepdims=True) < -1.0).astype("float32")


def recogniser(tensor):
    """Each line is read as LONG or SHORT by how wide it is, as one character a step with a blank between."""
    import numpy as np

    known = list("LONGSHRT")
    out = np.zeros((tensor.shape[0], 40, len(known) + 2), dtype=np.float32)
    out[:, :, 0] = 1.0
    for row in range(tensor.shape[0]):
        used = int((np.abs(tensor[row]).sum(axis=(0, 1)) > 0).sum())
        word = "LONG" if used / tensor.shape[2] > 0.9 and used > 48 * 8 else "SHORT"
        for k, letter in enumerate(word):
            out[row, 2 * k, 0] = 0.0
            out[row, 2 * k, known.index(letter) + 1] = 0.95
    return out


@unittest.skipUnless(PICTURES, "needs numpy, pillow and scipy")
class OnnxReaderTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: [p.unlink() for p in self.folder.iterdir()] and self.folder.rmdir())
        for name in ("det.onnx", "rec.onnx"):
            (self.folder / name).write_bytes(b"")
        (self.folder / "rec.yml").write_text(CHARACTERS.replace("  - ''''\n  - ':'\n", ""), encoding="utf-8")

    def picture(self, *bars):
        from PIL import Image, ImageDraw

        image = Image.new("RGB", (400, 200), "white")
        draw = ImageDraw.Draw(image)
        for bar in bars:
            draw.rectangle(bar, fill="black")
        path = self.folder / "page.png"
        image.save(path)
        return path

    def reader(self):
        from constructive_media.reading.onnx import OnnxReader

        sessions = {"det.onnx": StandIn(finder), "rec.onnx": StandIn(recogniser)}
        patches = [mock.patch("constructive_media.runtime.available"),
                   mock.patch("constructive_media.runtime.session", side_effect=lambda path, _: sessions[Path(path).name])]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        return OnnxReader(str(self.folder), settings=Settings.from_env({}))

    def test_a_page_is_read_line_by_line_in_reading_order_with_where_each_is(self):
        page = self.picture((20, 20, 380, 36), (220, 80, 290, 96), (20, 80, 90, 96))
        got = self.reader().read(page)
        self.assertEqual([line.text for line in got.lines], ["LONG", "SHORT", "SHORT"])
        self.assertEqual(got.text, "LONG\nSHORT SHORT")
        self.assertEqual((got.reader, got.model), ("onnx", str(self.folder)))
        # The box holds the line, grown a little past it as the finder was trained to have it.
        left, top, wide, tall = got.lines[0].box
        self.assertTrue(0.0 <= left < 20 / 400 and 380 / 400 < left + wide <= 1.0)
        self.assertTrue(0.0 <= top < 20 / 200 and 36 / 200 < top + tall < 80 / 200)
        self.assertLess(got.lines[1].box[0], got.lines[2].box[0])
        self.assertTrue(all(0.9 < line.confidence <= 1 for line in got.lines))

    def test_a_line_read_too_unsurely_is_left_out_and_counted(self):
        import numpy as np

        page = self.picture((20, 20, 380, 36), (20, 80, 90, 96))
        reader = self.reader()
        unsure = StandIn(lambda tensor: recogniser(tensor) * np.array([1.0] + [0.4] * 9, dtype=np.float32))
        reader._load()
        reader._rec = unsure
        got = reader.read(page)
        self.assertEqual((got.text, got.lines), ("", ()))
        self.assertEqual(got.notes, ("2 lines left out, read less surely than 0.5",))

    def test_a_blank_page_reads_as_nothing(self):
        got = self.reader().read(self.picture())
        self.assertEqual((got.text, got.lines), ("", ()))

    def test_a_folder_without_its_models_is_refused(self):
        from constructive_media.models import ModelError
        from constructive_media.reading.onnx import OnnxReader

        (self.folder / "rec.yml").unlink()
        with self.assertRaises(ModelError) as raised:
            OnnxReader(str(self.folder), settings=Settings.from_env({})).folder()
        self.assertIn("rec.yml", str(raised.exception))

    def test_a_known_model_is_fetched_into_the_models_folder_once(self):
        from constructive_media.reading import onnx

        with tempfile.TemporaryDirectory() as home, mock.patch.object(onnx, "fetch") as fetched:
            folder = onnx.OnnxReader(settings=Settings.from_env({"CONSTRUCTIVE_MEDIA_HOME": home})).folder()
        self.assertEqual(folder, Path(home) / "models" / "reading" / onnx.DEFAULT_MODEL)
        self.assertEqual(sorted(call.args[1].name for call in fetched.call_args_list),
                         ["det.onnx", "det.yml", "rec.onnx", "rec.yml"])
        for call in fetched.call_args_list:
            self.assertRegex(call.args[0].url, r"/resolve/[0-9a-f]{40}/")


class Asked(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        self.server.asked.append((self.path, json.loads(self.rfile.read(length))))
        body = json.dumps(self.server.answer).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *arguments):
        pass


class PageServerTest(unittest.TestCase):
    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Asked)
        self.server.asked, self.server.answer = [], {}
        thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        self.addCleanup(thread.join)
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.url = f"http://127.0.0.1:{self.server.server_port}/v1"
        self.page = Path(tempfile.mkdtemp()) / "page.png"
        self.page.write_bytes(b"\x89PNG made up")
        self.addCleanup(lambda: (self.page.unlink(), self.page.parent.rmdir()))

    def reader(self, model="org/olmOCR-2-7B", **more):
        from constructive_media.reading.http import PageServer

        return PageServer(settings=Settings.from_env({"CONSTRUCTIVE_MEDIA_URL_READING": self.url,
                                                      "CONSTRUCTIVE_MEDIA_MODEL_READING": model, **more}))

    def says(self, written, finish="stop"):
        self.server.answer = {"choices": [{"message": {"content": written}, "finish_reason": finish}]}

    def test_the_page_is_sent_as_a_picture_with_the_prompt_its_model_was_trained_on(self):
        self.says("---\nprimary_language: en\nis_rotation_valid: True\nrotation_correction: 0\nis_table: True\n"
                  "is_diagram: False\n---\n# A Title\n\nThe first line.\n")
        got = self.reader().read(self.page)
        path, body = self.server.asked[0]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(body["model"], "org/olmOCR-2-7B")
        picture, asked = body["messages"][0]["content"]
        self.assertTrue(picture["image_url"]["url"].startswith("data:image/png;base64,"))
        self.assertIn("front matter", asked["text"])
        self.assertEqual(body["temperature"], 0)
        self.assertEqual(got.text, "# A Title\n\nThe first line.")
        self.assertEqual([line.text for line in got.lines], ["# A Title", "The first line."])
        self.assertEqual(got.notes, ("a table",))
        self.assertFalse(got.cut_off)
        self.assertIsNone(got.lines[0].box)

    def test_a_block_between_rules_that_is_not_a_models_front_matter_is_the_pages_own(self):
        from constructive_media.reading.http import front_matter

        self.assertEqual(front_matter("---\nInvoice total: $120\n---\nPaid"), ("---\nInvoice total: $120\n---\nPaid", ()))
        self.assertEqual(front_matter("---\nrotation_correction: 90\n---\nWords"),
                         ("Words", ("the page looks turned by 90 degrees",)))

    def test_a_picture_is_sent_as_the_kind_its_bytes_say_whatever_its_name(self):
        from constructive_media.reading.http import picture_kind

        self.assertEqual(picture_kind(b"\xff\xd8\xff\xe0 a photograph"), "image/jpeg")
        self.assertEqual(picture_kind(b"RIFF1234WEBPVP8 "), "image/webp")
        self.assertIsNone(picture_kind(b"%PDF-1.4"))
        self.page.write_bytes(b"%PDF-1.4 not a picture")
        with self.assertRaises(ReadingError):
            self.reader().read(self.page)

    def test_each_known_model_is_asked_its_own_way_and_any_other_plainly(self):
        from constructive_media.reading.http import PLAIN, prompt_for

        self.assertEqual(prompt_for("mlx-community/PaddleOCR-VL-1.6-5bit"), "OCR:")
        self.assertEqual(prompt_for("glm-ocr:latest"), "Text Recognition:")
        self.assertEqual(prompt_for("LightOnOCR-3-1B"), "Convert this page to markdown.")
        self.assertEqual(prompt_for("a-vision-model"), PLAIN)

    def test_a_prompt_set_for_the_server_is_the_prompt_and_changes_the_recipe(self):
        self.says("words")
        own = self.reader(CONSTRUCTIVE_MEDIA_EXTRA_READING='{"prompt": "Read it.", "max_tokens": 99}')
        own.read(self.page)
        body = self.server.asked[0][1]
        self.assertEqual(body["messages"][0]["content"][1]["text"], "Read it.")
        self.assertEqual(body["max_tokens"], 99)
        self.assertNotIn("prompt", body)
        self.assertNotEqual(own.recipe, self.reader().recipe)

    def test_a_model_that_ran_out_of_room_is_said_to_have_been_cut_off(self):
        self.says("again again again", finish="length")
        self.assertTrue(self.reader().read(self.page).cut_off)

    def test_without_a_server_nothing_is_sent_and_the_setting_is_named(self):
        from constructive_media.reading.http import PageServer

        with self.assertRaises(ReadingError) as raised:
            PageServer(settings=Settings.from_env({}))
        self.assertIn("CONSTRUCTIVE_MEDIA_URL_READING", str(raised.exception))
        self.assertEqual(self.server.asked, [])

    def test_a_reader_named_with_its_server_needs_no_setting(self):
        self.says("words")
        got = reading.reader(f"http:a-vision-model@{self.url}", settings=Settings.from_env({})).read(self.page)
        self.assertEqual((got.text, got.reader, got.model), ("words", "http", "a-vision-model"))


class CommandTest(unittest.TestCase):
    def test_media_read_prints_each_line_with_where_it_is(self):
        import contextlib
        import io

        from constructive_media.cli import main

        got = Reading("ONE\nTWO", (Line("ONE", (0.1, 0.2, 0.3, 0.05), 0.91), Line("TWO")), "onnx", "m")
        stand_in = mock.Mock(read=mock.Mock(return_value=got))
        with tempfile.TemporaryDirectory() as folder:
            page = Path(folder) / "page.png"
            page.write_bytes(b"made up")
            printed = io.StringIO()
            with mock.patch("constructive_media.reading.reader", return_value=stand_in) as chosen, \
                    contextlib.redirect_stdout(printed):
                self.assertEqual(main(["read", str(page), "--lines", "--reader", "onnx"]), 0)
            self.assertEqual(chosen.call_args.args, ("onnx",))
            self.assertEqual(printed.getvalue().splitlines(),
                             ["== page 1: onnx m", "0.100 0.200 0.300 0.050  0.91  ONE", "-  -  TWO"])
            printed = io.StringIO()
            with mock.patch("constructive_media.reading.reader", return_value=stand_in), \
                    contextlib.redirect_stdout(printed), contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(main(["read", str(Path(folder) / "missing.png")]), 1)
            # A reading cut off short fails the command, printed as JSON or not.
            stand_in.read.return_value = Reading("again again", (), "http", "m", cut_off=True)
            with mock.patch("constructive_media.reading.reader", return_value=stand_in), \
                    contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(main(["read", str(page), "--json"]), 1)


if __name__ == "__main__":
    unittest.main()
