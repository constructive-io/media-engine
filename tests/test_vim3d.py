"""Vim3D: drawing moved by channels, a render job's frames, and the export to glTF.

Most tests run a stand-in for the vim3d program that reads a scene the way
Vim3D does and writes frames (as grey as a channel, or as the frame number)
and exports (the bridge's own example), so they run anywhere. The last tests
run the real Vim3D on a cube, a camera and a light, when one is found (on
the PATH, or as VIM3D) and a screen is there for its window.
"""

import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path

from .support import HAVE_FFMPEG, HAVE_NUMPY

STAND_IN = r'''#!{python}
import json, pathlib, sys
scene = pathlib.Path(sys.argv[1]).read_text().splitlines()
import os
if os.environ.get("VIM3D_SEEN"):
    pathlib.Path(os.environ["VIM3D_SEEN"]).write_text(os.getcwd() + "\n" + "\n".join(scene))
chans, last = {{}}, None
for line in scene:
    parts = line.split()
    if parts[:2] == ["load", "channel"]:
        last = [float(l.split()[1]) for l in pathlib.Path(parts[2]).read_text().splitlines()]
    elif parts[:1] == ["name"] and last is not None:
        chans[parts[1]] = last; last = None
    elif parts[:1] == ["record"]:
        folder, count, w, h = parts[1], int(parts[2]), int(parts[3]), int(parts[4])
        for k in range(min(count, {short})):
            grey = int(255 * chans["bass"][k]) if "bass" in chans else (k * 37) % 256
            pathlib.Path(folder, f"frame{{k:06d}}.ppm").write_bytes(
                f"P6\n{{w}} {{h}}\n255\n".encode() + bytes([grey]) * (3 * w * h))
    elif parts[:1] == ["export"]:
        example = json.loads(pathlib.Path({example!r}).read_text())
        example["samples"] = (example["samples"] * 100)[:int(parts[2])]
        example["frames"] = int(parts[2])
        pathlib.Path(parts[1]).write_text(json.dumps(example))
sys.exit({code})
'''

CUBE = """add cube
name box
compute
diffuse 0.9 0.3 0.2 1
load channel spin.chan
name spin
register box ry spin 1 1 0

add light
name lamp
m 20 40 -30
diffuse 1 1 1 1
ambient 0.3 0.3 0.3 1

s Cam0
fovy 45
position 25 25 -40
camera lookat 5 5 5
up 0 1 0
"""


def real_vim3d():
    found = os.environ.get("VIM3D") or shutil.which("vim3d")
    return found if found and Path(found).is_file() else None


class Stand(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def program(self, *, short=10 ** 9, code=0):
        from constructive_media.render import gltf

        example = self.root / "example.json"
        example.write_text(json.dumps(gltf.example(3)))
        program = self.root / "vim3d"
        program.write_text(STAND_IN.format(python=sys.executable, short=short, code=code, example=str(example)))
        program.chmod(program.stat().st_mode | stat.S_IEXEC)
        return program

    def adapter(self, program, **render):
        from constructive_media.settings import Settings
        from constructive_media.vim3d import Vim3D

        env = {"CONSTRUCTIVE_MEDIA_EXTRA_VISUALS": json.dumps({"binary": str(program)})}
        if render:
            env["CONSTRUCTIVE_MEDIA_EXTRA_RENDER"] = json.dumps({"vim3d": render})
        return Vim3D(settings=Settings.from_env(env))

    def scene(self, text=CUBE, name="cube.vim3d"):
        held = self.root / "scenes" / name
        held.parent.mkdir(exist_ok=True)
        held.write_text(text)
        (held.parent / "spin.chan").write_text("0 0\n1 -25\n2 -50\n")
        return held


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
class Draw(Stand):
    def channels(self, frames=12):
        from constructive_media import visuals

        return {name: [k / (frames - 1) for k in range(frames)] for name in visuals.CHANNELS}

    def test_each_value_a_frame_with_the_channels_loaded_by_name(self):
        from constructive_media import ffmpeg

        made = self.adapter(self.program()).draw(self.channels(), self.root / "out.mp4", fps=12, width=64, height=36)
        found = ffmpeg.probe(made)
        self.assertEqual((found.medium, found.width, found.height), ("video", 64, 36))
        self.assertAlmostEqual(found.duration_s, 1.0, delta=0.1)

    def test_a_scene_from_its_own_folder_without_its_own_record(self):
        from unittest import mock

        scene = self.scene("add sphere\nname ball\nregister ball ty bass 1 10 2\nrecord elsewhere 5 10 10\n")
        with mock.patch.dict(os.environ, {"VIM3D_SEEN": str(self.root / "seen.vim3d")}):
            self.adapter(self.program()).draw(self.channels(), self.root / "out.mp4", fps=12, width=64, height=36,
                                              scene=scene)
        ran_in, _, seen = (self.root / "seen.vim3d").read_text().partition("\n")
        self.assertEqual(Path(ran_in).resolve(), scene.parent.resolve())
        self.assertIn("register ball ty bass 1 10 2", seen)
        self.assertNotIn("record elsewhere", seen)
        names = [line.split()[1] for line in seen.splitlines() if line.startswith("name ")]
        self.assertEqual(names[:6], ["loudness", "bass", "mid", "treble", "onset", "travel"])
        self.assertTrue(seen.rstrip().splitlines()[-1].endswith("12 64 36"))

    def test_what_goes_wrong_is_told(self):
        from constructive_media.visuals import VisualsError

        with self.assertRaisesRegex(VisualsError, "drew 3 of 12"):
            self.adapter(self.program(short=3)).draw(self.channels(), self.root / "o.mp4", fps=12, width=64,
                                                     height=36)
        with self.assertRaisesRegex(VisualsError, "exit 2"):
            self.adapter(self.program(code=2)).draw(self.channels(), self.root / "o.mp4", fps=12, width=64,
                                                    height=36)
        with self.assertRaisesRegex(VisualsError, "no vim3d program there"):
            self.adapter(self.root / "nowhere").draw(self.channels(), self.root / "o.mp4", fps=12, width=64,
                                                     height=36)


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
class Render(Stand):
    def job(self, scene, **settings):
        from constructive_media.render import RenderJob, RenderSettings

        return RenderJob(scene=scene, folder=self.root / "out",
                         settings=RenderSettings(**{"width": 64, "height": 36, **settings}))

    def test_a_range_as_png_frames_named_by_their_number(self):
        from constructive_media import render

        told = render.run(self.job(self.scene(), start=2, end=4, samples=8), renderer=self.adapter(self.program()))
        self.assertEqual(told["status"], "done", told["errors"])
        self.assertEqual([Path(f["path"]).name for f in told["frames"]],
                         ["frame_000002.png", "frame_000003.png", "frame_000004.png"])
        self.assertTrue(any("samples" in note for note in told["notes"]))
        self.assertTrue(any("from frame 0" in note for note in told["notes"]))

    def test_a_scene_that_does_not_say_how_long_it_is(self):
        from constructive_media import render

        told = render.run(self.job(self.scene()), renderer=self.adapter(self.program()))
        self.assertEqual(told["errors"][0]["code"], "settings")

    def test_limits_and_failures_in_the_contracts_shape(self):
        from constructive_media import render

        told = render.run(self.job(self.scene(), start=0, end=9), renderer=self.adapter(self.program(),
                                                                                        limits={"frames": 5}))
        self.assertEqual(told["errors"][0]["code"], "limit")
        told = render.run(self.job(self.scene(), start=0, end=2), renderer=self.adapter(self.program(code=1)))
        self.assertEqual(told["errors"][0]["code"], "renderer")

    def test_the_export_keeps_to_the_frame_limit_and_a_relative_binary_is_found(self):
        from constructive_media.render import RenderError

        with self.assertRaises(RenderError) as caught:
            self.adapter(self.program(), limits={"frames": 2}).export(self.scene(), self.root / "x.glb",
                                                                       frames=(1, 2), fps=30, aspect=1.0)
        self.assertEqual(caught.exception.code, "limit")
        # Named relative to where the engine was started: found there, and run from the scene's folder by its
        # whole path.
        program = self.program()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(program.parent)
        found = self.adapter(program).binary(program.name)
        self.assertEqual(found, program.resolve())

    def test_the_export_to_a_glb(self):
        from constructive_media.render import gltf

        made = self.adapter(self.program()).export(self.scene(), self.root / "cube.glb", frames=(1, 2), fps=30,
                                                   aspect=16 / 9)
        self.assertEqual((made["start"], made["end"]), (1, 2))
        document, _ = gltf.read(self.root / "cube.glb")
        self.assertEqual(document["nodes"][0]["name"], "cube")


@unittest.skipUnless(real_vim3d() and HAVE_FFMPEG and HAVE_NUMPY,
                     "the real Vim3D is not here: build it from https://github.com/pyramation/vim3d and put it on "
                     "the PATH or in VIM3D, on a machine with a screen")
class Real(Stand):
    """A cube, a camera and a light, three frames, by the real Vim3D."""

    def test_three_frames_that_differ(self):
        from constructive_media import render
        from constructive_media.render import RenderJob, RenderSettings

        renderer = self.adapter(real_vim3d())
        told = render.run(RenderJob(scene=self.scene(), folder=self.root / "out",
                                    settings=RenderSettings(width=320, height=180, start=0, end=2)), renderer=renderer)
        self.assertEqual(told["status"], "done", told["errors"])
        frames = [Path(f["path"]) for f in told["frames"]]
        self.assertEqual(len(frames), 3)
        self.assertEqual(sorted(p.name for p in (self.root / "out" / "frames").iterdir()), [p.name for p in frames])
        self.assertTrue(all(render._size(p) == (320, 180) for p in frames))
        pictures = [_pixels(p) for p in frames]
        self.assertNotEqual(pictures[0], pictures[1])
        self.assertNotEqual(pictures[1], pictures[2])

    def test_a_mistake_is_told_by_its_line_in_the_scene(self):
        from constructive_media import render, vim3d
        from constructive_media.render import RenderJob, RenderSettings

        if not vim3d.abilities(Path(real_vim3d()).resolve())["check"]:
            self.skipTest("this vim3d is older than vim3d --check")
        scene = self.scene(CUBE.replace("register box ry spin 1 1 0", "registr box ry spin 1 1 0"), "bad.vim3d")
        wrong = CUBE.splitlines().index("register box ry spin 1 1 0") + 1
        told = render.run(RenderJob(scene=scene, folder=self.root / "out", channels={"bass": [0, 1]},
                                    settings=RenderSettings(width=64, height=36, start=0, end=1)),
                          renderer=self.adapter(real_vim3d()))
        self.assertEqual(told["errors"][0]["code"], "scene")
        self.assertIn(f"bad.vim3d:{wrong}:", told["errors"][0]["message"])
        self.assertNotIn("run.vim3d", told["errors"][0]["message"])

    def test_the_real_export_carries_the_cube_turning(self):
        from constructive_media.render import gltf

        made = self.adapter(real_vim3d()).export(self.scene(), self.root / "cube.glb", frames=(0, 2), fps=30,
                                                 aspect=16 / 9)
        document, _ = gltf.read(self.root / "cube.glb")
        self.assertEqual(made["lights"], 1)
        names = [n["name"] for n in document["nodes"]]
        self.assertIn("box", names)
        turned = [c["target"] for c in document["animations"][0]["channels"]]
        self.assertIn({"node": names.index("box"), "path": "rotation"}, turned)


def _pixels(path):
    from constructive_media import ffmpeg

    return ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
                      binary=True).stdout
