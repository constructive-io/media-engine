"""A Vim3D scene written from a prompt: the library, retrieval, curves, what the camera sees, and the loop.

The loop runs the real Vim3D, which checks the scenes, with a stand-in for the text model that answers
from a script: so it runs wherever Vim3D does, and skips with a message elsewhere.
"""

import os
import shutil
import tempfile
import unittest
from pathlib import Path


def real_vim3d():
    found = os.environ.get("VIM3D") or shutil.which("vim3d")
    return found if found and Path(found).is_file() else None


GOOD = """```vim3d
add sphere 6
name ball
diffuse 0.9 0.4 0.2 1
ambient 0.3 0.1 0.05 1
curve round circle 0 0 0 30 40
path ball round
add light
name lamp
m 0 60 -60
diffuse 1 1 1 1
light atten 1 0 0
s Cam0
fovy 40
zfar 3000
position 0 40 -120
camera lookat 0 0 0
up 0 1 0
```"""


class Writer:
    """A stand-in text model: answers from a script, one answer a turn, and keeps what it was asked."""

    name = "script"
    model = "scripted-1"

    def __init__(self, answers):
        self.answers, self.asked = list(answers), []

    def reply(self, messages, *, limit=400):
        self.asked.append(messages[-1]["content"])
        yield self.answers.pop(0)


class Words:
    """A stand-in embedder that says a text is about whatever words it shares with 'staircase orb watch'."""

    def embed(self, texts, *, asking=False):
        keys = ("staircase", "orb", "watch", "logo", "music")
        return [[float(k in t.lower()) for k in keys] for t in texts]


class Pieces(unittest.TestCase):
    def test_the_library_says_what_each_scene_is(self):
        from constructive_media.vim3d import writing

        found = writing.library()
        names = [e.path.name for e in found]
        self.assertIn("stage.vim3d", names)
        self.assertIn("spiral-staircase.vim3d", names)
        self.assertTrue(all(len(e.about) > 30 for e in found), [e.about for e in found])

    def test_the_closest_scenes_by_embedding_and_by_words(self):
        from constructive_media.vim3d import writing

        found = writing.library()
        by_words = writing.closest("an orb climbs a spiral staircase", found, 1)
        self.assertEqual(by_words[0].path.name, "spiral-staircase.vim3d")
        by_vector = writing.closest("the logo, please", found, 2, embedder=Words())
        self.assertTrue({e.path.name for e in by_vector} & {"logo-assemble.vim3d", "constructive-mark.vim3d"})

    def test_curves_are_written_out_as_points(self):
        from constructive_media.vim3d import writing

        made = writing.expand("add geo\ncurve way line 0 0 0 10 0 0 5 ease out\ncurve ring circle 0 2 0 10 4\n"
                              "curve up helix 0 0 0 5 20 1 9\n")
        self.assertIn("# curve way line 0 0 0 10 0 0 5 ease out", made)
        blocks = made.split("begin draw\n")[1:]
        way = [line for line in blocks[0].split("end")[0].splitlines() if line]
        self.assertEqual(len(way), 5)
        self.assertEqual(way[0], "0.000 0.000 0.000")
        self.assertEqual(way[-1], "10.000 0.000 0.000")
        self.assertGreater(float(way[1].split()[0]), 2.5)        # easing out: fast first
        ring = [line for line in blocks[1].split("end")[0].splitlines() if line]
        self.assertEqual(ring[0], "10.000 2.000 0.000")
        top = [line for line in blocks[2].split("end")[0].splitlines() if line][-1]
        self.assertAlmostEqual(float(top.split()[1]), 20.0)
        self.assertIn("name ring", made)
        for wrong in ("curve x squiggle 1 2 3", "curve x line 0 0 0 1 1 1 1", "curve x line 0 0 0 1 1 1 5 ease up"):
            with self.subTest(wrong=wrong), self.assertRaises(writing.SceneWriteError):
                writing.expand(wrong)

    def test_what_the_camera_sees(self):
        from constructive_media.vim3d import writing

        cube = [{"positions": [0, 0, 0, 10, 0, 0, 0, 10, 0]}]
        moved = lambda x: [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, x, 0, 0, 1]  # noqa: E731
        exported = {"camera": {"zfar": 500}, "nodes": [{"name": "a", "parent": -1, "mesh": cube},
                                                       {"name": "b", "parent": -1, "mesh": cube}],
                    "samples": [{"matrices": [moved(0), moved(1000)], "eye": [0, 0, -100], "focus": [0, 0, 0],
                                 "up": [0, 1, 0], "fovy": 40},
                                {"matrices": [moved(0), moved(5)], "eye": [0, 0, -100], "focus": [0, 0, 0],
                                 "up": [0, 1, 0], "fovy": 40}]}
        self.assertEqual(writing.seen(exported, aspect=16 / 9), [0.5, 1.0])

    def test_no_vim3d_is_told_in_a_line(self):
        from unittest import mock

        from constructive_media.settings import Settings
        from constructive_media.vim3d import writing

        settings = Settings.from_env({"CONSTRUCTIVE_MEDIA_EXTRA_VISUALS": '{"binary": "/nowhere/vim3d"}'})
        with mock.patch("shutil.which", lambda name: None), \
                self.assertRaisesRegex(writing.SceneWriteError, "no vim3d program there"):
            writing.write("a ball", Path(tempfile.gettempdir()) / "x.vim3d", settings=settings, writer=Writer([]))

    def test_the_scene_in_an_answer(self):
        from constructive_media.vim3d import writing

        self.assertEqual(writing._scene_in("Here:\n```vim3d\nadd cube\n```\nDone."), "add cube\n")
        self.assertEqual(writing._scene_in("add cube"), "add cube\n")


@unittest.skipUnless(real_vim3d(), "the real Vim3D is not here: build it from https://github.com/pyramation/vim3d and "
                                   "put it on the PATH or in VIM3D")
class Loop(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def write(self, answers, **how):
        from constructive_media.vim3d import writing

        self.writer = Writer(answers)
        return writing.write("a ball goes round", self.root / "ball.vim3d", frames=40, writer=self.writer,
                             embedder=None, program=real_vim3d(), **how)

    def test_a_mistake_goes_back_and_comes_back_fixed(self):
        told = self.write([GOOD.replace("path ball round", "path ball"), GOOD])
        self.assertEqual(told["status"], "done", told)
        self.assertEqual(len(told["attempts"]), 2)
        self.assertTrue(told["attempts"][0]["problems"])
        self.assertIn("path", told["attempts"][0]["problems"][0])
        self.assertIn("problems; write the whole scene again", self.writer.asked[1])
        written = (self.root / "ball.vim3d").read_text()
        self.assertIn("begin draw", written)
        self.assertNotIn("curve round", written.replace("# curve round", ""))
        self.assertEqual(told["attempts"][1]["seen"], [1.0, 1.0, 1.0])

    def test_a_slow_model_is_said_to_be_still_going(self):
        from unittest import mock

        from constructive_media.vim3d import writing

        class Slow(Writer):
            def reply(self, messages, *, limit=400):
                import time as clock
                clock.sleep(0.25)
                yield from super().reply(messages, limit=limit)

        said = []
        with mock.patch.object(writing, "EVERY_S", 0.05):
            writing.write("a ball goes round", self.root / "ball.vim3d", frames=40, writer=Slow([GOOD]),
                          embedder=None, program=real_vim3d(), progress=said.append)
        self.assertTrue(any("the model is thinking" in line for line in said), said)

    def test_the_model_is_told_the_language_as_it_is_and_shown_examples(self):
        self.write([GOOD])
        asked = self.writer.asked[0]
        self.assertIn("| `register` |", asked)          # Vim3D's own command table
        self.assertIn("Example: ", asked)
        self.assertIn("a ball goes round", asked)

    def test_a_scene_the_camera_cannot_see_is_sent_back(self):
        away = GOOD.replace("camera lookat 0 0 0", "camera lookat 0 0 -500")
        told = self.write([away, GOOD])
        self.assertIn("the camera sees too little", told["attempts"][0]["problems"][0])
        self.assertEqual(told["status"], "done")

    def test_music_channels_are_there_to_check_against(self):
        music = GOOD.replace("path ball round", "path ball round\nregister ball ty bass 1 10 0")
        told = self.write([music], music=True)
        self.assertEqual(told["status"], "done", told)
        self.assertIn("These channels exist", self.writer.asked[0])

    def test_a_curve_that_cannot_be_written_out_is_still_kept(self):
        told = self.write(["```vim3d\ncurve x line 0 0 0 1 1 1 1\n```"], attempts=1)
        self.assertEqual(told["status"], "failed")
        self.assertIn("curve x line", Path(told["kept"]).read_text())

    def test_a_check_or_a_look_that_fails_is_not_a_pass(self):
        from unittest import mock

        from constructive_media.vim3d import writing

        with mock.patch.object(writing, "_looked", lambda *a, **k: []):
            told = self.write([GOOD], attempts=1)
        self.assertEqual(told["status"], "failed")
        self.assertIn("could not export", told["attempts"][0]["problems"][0])

    def test_out_of_attempts_the_last_try_is_kept(self):
        told = self.write(["```vim3d\nregistr nothing\n```"] * 2, attempts=2)
        self.assertEqual(told["status"], "failed")
        self.assertTrue(Path(told["kept"]).is_file())
        self.assertFalse((self.root / "ball.vim3d").exists())


if __name__ == "__main__":
    unittest.main()
