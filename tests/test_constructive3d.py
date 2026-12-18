"""Constructive3D: drawing moved by channels, and a render job's frames.

Most tests run a stand-in for the constructive-3d program that reads a scene
the way Constructive3D does and writes frames (as grey as a channel, or as the
frame number), so they run anywhere. The last tests run the real
constructive-3d on a cube, a camera and a light, when one is found (on the
PATH, or as CONSTRUCTIVE_3D).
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
import os, pathlib, struct, sys, zlib
command, scene, rest = sys.argv[1], pathlib.Path(sys.argv[2]), sys.argv[3:]
given = dict(zip(rest[::2], rest[1::2]))

def read(path):
    lines = []
    for number, line in enumerate(path.read_text().splitlines(), start=1):
        parts = line.split()
        if parts[:1] == ["include"]:
            lines += read(path.parent / parts[1].strip('"'))
        else:
            lines.append((path, number, line))
    return lines

placed = read(scene)
lines = [line for _, _, line in placed]
if os.environ.get("CONSTRUCTIVE_3D_SEEN"):
    pathlib.Path(os.environ["CONSTRUCTIVE_3D_SEEN"]).write_text(" ".join(sys.argv[1:]) + "\n" + "\n".join(lines))
if command == "check":
    for path, number, line in placed:
        if line.startswith("registr "):
            print(f"{{path}}:{{number}}: [unsupported-command] Unsupported scene command: registr", file=sys.stderr)
            sys.exit(1)
    sys.exit(0)
chans, last = {{}}, None
for line in lines:
    parts = line.split()
    if parts[:2] == ["load", "channel"]:
        last = [float(l.split()[1]) for l in (scene.parent / parts[2].strip('"')).read_text().splitlines()]
    elif parts[:1] == ["name"] and last is not None:
        chans[parts[1]] = last; last = None

def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

first, last = (int(n) for n in given["--frames"].split("-"))
w, h = (int(n) for n in given["--size"].split("x"))
folder = pathlib.Path(given["--out"])
folder.mkdir(parents=True, exist_ok=True)
for k, frame in enumerate(range(first, last + 1), start=1):
    if k > {short}:
        break
    grey = int(255 * chans["bass"][frame]) if "bass" in chans else (frame * 37) % 256
    rows = b"".join(b"\0" + bytes([grey]) * (3 * w) for _ in range(h))
    (folder / f"shot-{{k:04d}}.png").write_bytes(
        b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b""))
sys.exit({code})
'''

CUBE = """add cube
name box
diffuse 0.9 0.3 0.2 1
load channel spin.chan
name spin
register box ry spin 1 1 0

add light
name lamp
light directional
light intensity 3
rotate -40 1 0 0
rotate 150 0 1 0

select Cam0
fovy 45
position 25 25 -40
camera lookat 5 5 5
up 0 1 0
"""


def real_constructive_3d():
    found = os.environ.get("CONSTRUCTIVE_3D") or shutil.which("constructive-3d")
    return found if found and Path(found).is_file() else None


class Stand(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def program(self, *, short=10 ** 9, code=0):
        program = self.root / "constructive-3d"
        program.write_text(STAND_IN.format(python=sys.executable, short=short, code=code))
        program.chmod(program.stat().st_mode | stat.S_IEXEC)
        return program

    def adapter(self, program, **render):
        from constructive_media.constructive3d import Constructive3D
        from constructive_media.settings import Settings

        env = {"CONSTRUCTIVE_MEDIA_EXTRA_VISUALS": json.dumps({"binary": str(program)})}
        if render:
            env["CONSTRUCTIVE_MEDIA_EXTRA_RENDER"] = json.dumps({"constructive-3d": render})
        return Constructive3D(settings=Settings.from_env(env))

    def scene(self, text=CUBE, name="cube.c3d"):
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

    def test_a_scene_is_drawn_as_written_after_the_channels(self):
        from unittest import mock

        scene = self.scene("add sphere\nname ball\nregister ball ty bass 1 10 2\n")
        with mock.patch.dict(os.environ, {"CONSTRUCTIVE_3D_SEEN": str(self.root / "seen.txt")}):
            self.adapter(self.program()).draw(self.channels(), self.root / "out.mp4", fps=12, width=64, height=36,
                                              scene=scene)
        asked, _, seen = (self.root / "seen.txt").read_text().partition("\n")
        self.assertIn("register ball ty bass 1 10 2", seen)
        names = [line.split()[1] for line in seen.splitlines() if line.startswith("name ")]
        self.assertEqual(names[:6], ["loudness", "bass", "mid", "treble", "onset", "travel"])
        self.assertIn("--frames 0-11", asked)
        self.assertIn("--size 64x36", asked)
        self.assertIn("--fps 12", asked)

    def test_what_goes_wrong_is_told(self):
        from constructive_media.visuals import VisualsError

        with self.assertRaisesRegex(VisualsError, "drew 3 of 12"):
            self.adapter(self.program(short=3)).draw(self.channels(), self.root / "o.mp4", fps=12, width=64,
                                                     height=36)
        with self.assertRaisesRegex(VisualsError, "exit 2"):
            self.adapter(self.program(code=2)).draw(self.channels(), self.root / "o.mp4", fps=12, width=64,
                                                    height=36)
        with self.assertRaisesRegex(VisualsError, "no constructive-3d program there"):
            self.adapter(self.root / "nowhere").draw(self.channels(), self.root / "o.mp4", fps=12, width=64,
                                                     height=36)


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

    def test_a_mistake_is_told_by_its_line_in_the_scene(self):
        from dataclasses import replace

        from constructive_media import render

        scene = self.scene(CUBE.replace("register box", "registr box"), "bad.c3d")
        wrong = CUBE.splitlines().index("register box ry spin 1 1 0") + 1
        job = replace(self.job(scene, start=0, end=1), channels={"bass": [0, 1]})
        told = render.run(job, renderer=self.adapter(self.program()))
        self.assertEqual(told["errors"][0]["code"], "scene")
        self.assertIn(f"bad.c3d:{wrong}:", told["errors"][0]["message"])
        self.assertNotIn("run.c3d", told["errors"][0]["message"])
        self.assertEqual([p.name for p in scene.parent.glob(".*")], [])

    def test_a_binary_named_from_where_the_engine_was_started_is_found(self):
        program = self.program()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(program.parent)
        self.assertEqual(self.adapter(program).binary(program.name), program.absolute())


@unittest.skipUnless(real_constructive_3d() and HAVE_FFMPEG,
                     "the real Constructive3D is not here: npm install -g constructive-3d, or say where it is in "
                     "CONSTRUCTIVE_3D, on a machine with Chrome or Chromium")
class Real(Stand):
    """A cube, a camera and a light, three frames, by the real constructive-3d."""

    def test_three_frames_that_differ(self):
        from constructive_media import render
        from constructive_media.render import RenderJob, RenderSettings

        renderer = self.adapter(real_constructive_3d())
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
        from constructive_media import render
        from constructive_media.render import RenderJob, RenderSettings

        scene = self.scene(CUBE.replace("register box ry spin 1 1 0", "registr box ry spin 1 1 0"), "bad.c3d")
        wrong = CUBE.splitlines().index("register box ry spin 1 1 0") + 1
        told = render.run(RenderJob(scene=scene, folder=self.root / "out", channels={"bass": [0, 1]},
                                    settings=RenderSettings(width=64, height=36, start=0, end=1)),
                          renderer=self.adapter(real_constructive_3d()))
        self.assertEqual(told["errors"][0]["code"], "scene")
        self.assertIn(f"bad.c3d:{wrong}:", told["errors"][0]["message"])
        self.assertNotIn("run.c3d", told["errors"][0]["message"])
        self.assertEqual([p.name for p in scene.parent.glob(".*")], [])

    def test_the_stage_moves_with_the_channels(self):
        from constructive_media import visuals

        channels = {name: [k / 5 for k in range(6)] for name in visuals.CHANNELS}
        made = self.adapter(real_constructive_3d()).draw(channels, self.root / "stage.mp4", fps=6, width=320,
                                                         height=180)
        self.assertTrue(made.is_file())

    def test_every_scene_in_the_library_passes_the_check(self):
        from constructive_media.constructive3d import beside, check, loaded, writing

        music = loaded({name: [0.0, 1.0] for name in writing.CHANNELS}, self.root)
        for example in writing.library():
            with self.subTest(scene=example.path.name):
                held = self.root / example.path.name
                held.write_text(writing.expand(example.text))
                run = beside(held, music if example.path == writing.STAGE else [], self.root)
                self.assertEqual(check(Path(real_constructive_3d()), held, run), [])


def _pixels(path):
    from constructive_media import ffmpeg

    return ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "rgb24", "-",
                      binary=True).stdout
