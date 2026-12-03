"""Rendering: the job's life, its result and its errors, with a stand-in renderer; and the glTF the bridge writes."""

import json
import math
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from .support import HAVE_FFMPEG, HAVE_NUMPY


def png(path: Path, width: int, height: int, grey: int) -> Path:
    """A plain grey PNG, written by hand."""
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    rows = b"".join(b"\0" + bytes([grey]) * (3 * width) for _ in range(height))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
    return path


class Painter:
    """A stand-in renderer: frame N grey N*40, at whatever size it is told (or `wrong`, when set)."""

    name = "painter"
    model = "grey-1"
    kinds = (".scene",)
    engines = ("flat", "shaded")
    formats = ("png",)

    def __init__(self, *, wrong=None, own=(1, 3), fails=None):
        from constructive_media.render import Limits

        self.limits = Limits(frames=50, pixels=640 * 480, bytes=10 ** 7, seconds=10)
        self.wrong, self.own, self.fails, self.asked = wrong, own, fails, []

    def render(self, job, *, engine, frames, progress=None):
        from constructive_media.render import Rendered, RenderError

        self.asked.append({"engine": engine, "frames": frames, "scene": job.scene})
        first, last = frames or self.own
        made = []
        for n in range(first, last + 1):
            if self.fails == n:
                raise RenderError("renderer", "it fell over", n)
            width, height = self.wrong or (job.settings.width, job.settings.height)
            made.append(Rendered(n, png(job.frame_path(n), width, height, (n * 40) % 256), 0.01))
        return made, ["painted"]


class Bridge:
    """A stand-in for a renderer that exports what it reads to a .glb."""

    name = "exporter"

    def __init__(self):
        self.asked = []

    def export(self, scene, target, *, frames, fps, aspect, channels=None):
        self.asked.append((scene, frames, fps, round(aspect, 3)))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(b"glb")
        first, last = frames or (0, 2)
        return {"start": first, "end": last, "notes": ["exported"]}


class Job(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.scene = self.root / "shot.scene"
        self.scene.write_text("a scene")

    def job(self, **settings):
        from constructive_media.render import RenderJob, RenderSettings

        return RenderJob(scene=self.scene, folder=self.root / "out",
                         settings=RenderSettings(**{"width": 64, "height": 36, **settings}))

    def test_a_range_rendered_checked_and_told(self):
        from constructive_media import render

        painter = Painter()
        told = render.run(self.job(start=2, end=4), renderer=painter)
        self.assertEqual(told["status"], "done", told["errors"])
        self.assertEqual([f["frame"] for f in told["frames"]], [2, 3, 4])
        self.assertEqual(painter.asked[0]["engine"], "flat")
        self.assertEqual(painter.asked[0]["frames"], (2, 4))
        for frame in told["frames"]:
            self.assertTrue(Path(frame["path"]).is_file())
            self.assertRegex(Path(frame["path"]).name, r"^frame_00000[234]\.png$")
        written = json.loads((self.root / "out" / "result.json").read_text())
        self.assertEqual(written["status"], "done")
        self.assertEqual((written["renderer"], written["model"]), ("painter", "grey-1"))
        self.assertIn("painted", written["notes"])
        self.assertIn("total", written["timings"])
        self.assertTrue((self.root / "out" / "job.json").is_file())

    def test_one_frame_and_the_scenes_own_range(self):
        from constructive_media import render

        told = render.run(self.job(start=7, end=7), renderer=Painter())
        self.assertEqual([f["frame"] for f in told["frames"]], [7])
        told = render.run(self.job(), renderer=Painter(own=(5, 6)))
        self.assertEqual([f["frame"] for f in told["frames"]], [5, 6])

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg is needed")
    def test_a_video_from_the_frames(self):
        from constructive_media import ffmpeg, render

        told = render.run(self.job(start=1, end=6, video=True, fps=6), renderer=Painter())
        self.assertEqual(told["status"], "done", told["errors"])
        found = ffmpeg.probe(told["video"])
        self.assertEqual((found.width, found.height), (64, 36))
        self.assertAlmostEqual(found.duration_s, 1.0, delta=0.2)

    def test_every_error_has_one_shape(self):
        from constructive_media import render

        cases = [
            ({"engine": "ray"}, Painter(), "settings"),
            ({"format": "exr"}, Painter(), "settings"),
            ({"video": True, "width": 63}, Painter(), "settings"),
            ({"start": 3}, Painter(), "settings"),
            ({"start": 4, "end": 2}, Painter(), "settings"),
            ({"width": 6400, "height": 3600}, Painter(), "limit"),
            ({"start": 0, "end": 99}, Painter(), "limit"),
            ({"start": 1, "end": 2}, Painter(wrong=(32, 32)), "frames"),
            ({"start": 1, "end": 4}, Painter(fails=3), "renderer"),
        ]
        for settings, painter, code in cases:
            with self.subTest(settings=settings, code=code):
                told = render.run(self.job(**settings), renderer=painter)
                self.assertEqual(told["status"], "failed")
                self.assertEqual(set(told["errors"][0]), {"code", "message", "frame"})
                self.assertEqual(told["errors"][0]["code"], code)
                written = json.loads((self.root / "out" / "result.json").read_text())
                self.assertEqual(written["errors"], told["errors"])
        told = render.run(self.job(start=1, end=4), renderer=Painter(fails=3))
        self.assertEqual(told["errors"][0]["frame"], 3)
        self.scene.unlink()
        self.assertEqual(render.run(self.job(), renderer=Painter())["errors"][0]["code"], "scene")

    def test_anything_unexpected_still_ends_the_job_as_failed(self):
        from constructive_media import render

        broken = Painter()
        broken.render = lambda *a, **k: 1 / 0
        told = render.run(self.job(start=1, end=1), renderer=broken)
        self.assertEqual((told["status"], told["errors"][0]["code"]), ("failed", "renderer"))
        self.assertIn("ZeroDivisionError", json.loads((self.root / "out" / "result.json").read_text())["errors"][0]["message"])

    def test_a_scene_the_renderer_cannot_read_goes_by_the_bridge(self):
        from dataclasses import replace

        from constructive_media import render

        other = self.root / "stage.vim3d"
        other.write_text("add cube")
        reads_glb = Painter()
        reads_glb.kinds = (".glb",)
        bridge = Bridge()
        told = render.run(replace(self.job(start=0, end=2), scene=other), renderer=reads_glb, bridge=bridge)
        self.assertEqual(told["status"], "done", told["errors"])
        self.assertEqual(bridge.asked[0][1:], ((0, 2), 30, round(64 / 36, 3)))
        self.assertEqual(reads_glb.asked[0]["scene"].suffix, ".glb")
        self.assertEqual(told["bridge"]["from"], "exporter")
        # With no range given, the range exported is the range rendered.
        render.run(replace(self.job(), scene=other), renderer=reads_glb, bridge=Bridge())
        self.assertEqual(reads_glb.asked[-1]["frames"], (0, 2))

    def test_a_job_file_and_the_settings_by_renderer(self):
        from constructive_media import render
        from constructive_media.render import Limits, RenderError
        from constructive_media.settings import Settings

        held = self.root / "job.json"
        held.write_text(json.dumps({"scene": "shot.scene", "folder": "out", "renderer": "painter",
                                    "settings": {"engine": "shaded", "width": 32, "height": 18, "start": 1, "end": 1}}))
        job = render.load(held)
        self.assertEqual((job.renderer, job.settings.engine, job.scene), ("painter", "shaded", self.scene))
        for wrong in ({"scene": "x", "folder": "y", "settings": {"colour": 1}},
                      {"scene": "x", "folder": "y", "settings": {"width": "64"}},
                      {"scene": "x", "folder": "y", "settings": {"video": 1}},
                      {"scene": "x", "folder": "y", "channels": ["bass"]}):
            held.write_text(json.dumps(wrong))
            with self.subTest(wrong=wrong), self.assertRaises(RenderError):
                render.load(held)
        # A job.json that run wrote loads back.
        render.run(render.RenderJob(scene=self.scene, folder=self.root / "again",
                                    settings=render.RenderSettings(width=32, height=18, start=1, end=1)),
                   renderer=Painter())
        again = render.load(self.root / "again" / "job.json")
        self.assertEqual(again.settings.width, 32)
        # Run from relative paths, the job still loads back to the same scene and folder.
        import os

        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.root)
        render.run(render.RenderJob(scene=Path("shot.scene"), folder=Path("rel"),
                                    settings=render.RenderSettings(width=32, height=18, start=1, end=1)),
                   renderer=Painter())
        back = render.load(self.root / "rel" / "job.json")
        self.assertEqual((back.scene, back.folder), (self.scene.resolve(), (self.root / "rel").resolve()))

        settings = Settings.from_env({"CONSTRUCTIVE_MEDIA_EXTRA_RENDER": json.dumps(
            {"blender": {"engine": "eevee", "limits": {"frames": 9}}, "vim3d": {"binary": "/x"}})})
        mine = render.options(settings, "blender", {"binary": None, "engine": "cycles", "limits": None})
        self.assertEqual(mine["engine"], "eevee")
        self.assertEqual(Limits.given(mine["limits"]).frames, 9)
        self.assertEqual(render.options(settings, "other", {"binary": None}), {"binary": None})
        for wrong in ('{"blender": {"speed": 2}}', "[1]", "{x"):
            with self.subTest(wrong=wrong), self.assertRaises(RenderError):
                render.options(Settings.from_env({"CONSTRUCTIVE_MEDIA_EXTRA_RENDER": wrong}), "blender",
                               {"binary": None})
        with self.assertRaises(RenderError):
            Limits.given({"frames": 0})


@unittest.skipUnless(HAVE_FFMPEG, "ffmpeg is needed")
class Pooled(unittest.TestCase):
    """A range split across two machines, its frames poured into one folder, and encoded."""

    def test_two_parts_make_one_video(self):
        from constructive_media import ffmpeg, render

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            scene = root / "shot.scene"
            scene.write_text("a scene")
            for part, (first, last) in (("here", (0, 5)), ("there", (6, 11))):
                job = render.RenderJob(scene=scene, folder=root / part, settings=render.RenderSettings(
                    width=64, height=36, start=first, end=last))
                self.assertEqual(render.run(job, renderer=Painter())["status"], "done")
            pooled = root / "all" / "frames"
            pooled.mkdir(parents=True)
            for part in ("here", "there"):
                for frame in (root / part / "frames").iterdir():
                    frame.rename(pooled / frame.name)
            made = render.encode(root / "all", fps=12)
            self.assertEqual((made["frames"], made["start"], made["end"], made["size"]), (12, 0, 11, [64, 36]))
            self.assertAlmostEqual(ffmpeg.probe(made["video"]).duration_s, 1.0, delta=0.15)
            (pooled / "frame_000007.png").unlink()
            with self.assertRaisesRegex(render.RenderError, "7 are missing"):
                render.encode(root / "all")
            # Far apart, the gap is told at once, without a range in memory.
            png(pooled / "frame_100000000.png", 64, 36, 9)
            with self.assertRaisesRegex(render.RenderError, "frames 7, 12, .* and 99999979 more"):
                render.encode(root / "all")
            (pooled / "frame_100000000.png").unlink()
            # A frame of another size in the middle is found.
            png(pooled / "frame_000007.png", 32, 36, 9)
            with self.assertRaisesRegex(render.RenderError, r"32x36 \(frame 7\)"):
                render.encode(root / "all")
            with self.assertRaises(render.RenderError):
                render.encode(root / "nowhere")


@unittest.skipUnless(HAVE_NUMPY, "numpy is needed")
class Gltf(unittest.TestCase):
    def test_the_example_as_a_glb(self):
        from constructive_media.render import gltf

        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "cube.glb"
            made = gltf.glb(gltf.example(3), target, fps=30, aspect=16 / 9)
            self.assertEqual((made["start"], made["end"], made["lights"]), (0, 2, 1))
            document, binary = gltf.read(target)
        self.assertEqual(document["asset"]["version"], "2.0")
        names = [n["name"] for n in document["nodes"]]
        self.assertEqual(names, ["cube", "lamp", "lamp-light", "Cam0"])
        self.assertIn("KHR_lights_punctual", document["extensionsUsed"])
        camera = document["nodes"][3]
        self.assertAlmostEqual(document["cameras"][0]["perspective"]["yfov"], math.radians(45))
        # The camera, at (0, 4, -12), looks down its -Z at the origin.
        self.assertEqual(camera["translation"], [0.0, 4.0, -12.0])
        x, y, z, w = camera["rotation"]
        forward = [-(2 * (x * z + w * y)), -(2 * (y * z - w * x)), -(1 - 2 * (x * x + y * y))]
        aim = [0, -4 / math.hypot(4, 12), 12 / math.hypot(4, 12)]
        for got, want in zip(forward, aim):
            self.assertAlmostEqual(got, want, places=4)
        # One channel turns the cube, keyed at 0, 1/30 and 2/30 s.
        animation = document["animations"][0]
        self.assertEqual([c["target"] for c in animation["channels"]], [{"node": 0, "path": "rotation"}])
        times = document["accessors"][animation["samplers"][0]["input"]]
        self.assertEqual((times["count"], times["min"], round(times["max"][0], 4)), (3, [0.0], round(2 / 30, 4)))
        self.assertEqual(len(binary) % 4, 0)

    def test_a_stretch_of_the_frames_and_a_light_whose_colour_changes(self):
        from constructive_media.render import gltf

        exported = gltf.example(5)
        for k, sample in enumerate(exported["samples"]):
            sample["colors"][1] = [k / 4, 1 - k / 4, 0.5, 1]
        with tempfile.TemporaryDirectory() as folder:
            made = gltf.glb(exported, Path(folder) / "part.glb", fps=24, aspect=1.0, start=2, end=4)
            document, _ = gltf.read(Path(folder) / "part.glb")
        self.assertEqual((made["start"], made["end"]), (2, 4))
        times = document["accessors"][document["animations"][0]["samplers"][0]["input"]]
        self.assertAlmostEqual(times["min"][0], 2 / 24, places=5)   # frame 2 keyed at 2/24 s, not at 0
        self.assertTrue(made["notes"])
        self.assertIn("KHR_animation_pointer", document["extensionsUsed"])
        light = document["extensions"]["KHR_lights_punctual"]["lights"][0]
        self.assertAlmostEqual(light["color"][0], 0.2140, places=3)   # 0.5 on the screen, as light
        with self.assertRaises(ValueError):
            gltf.glb(exported, Path("unused.glb"), fps=24, aspect=1.0, start=3, end=9)
