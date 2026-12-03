"""A short as a script: what a script asks for, worked out, and shorts made from scripts and measured.

The recording the shorts are made from says where in it you are: its brightness runs from black at the left
to white at the right, its colour turns from green to purple at 5 s, and its tone goes from 440 Hz to 880 Hz
at 5 s. So a frame of a short says where its window was, and how wide; and its sound says when it was cut.
"""

import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from .support import HAVE_FFMPEG

HAVE_PIL = importlib.util.find_spec("PIL") is not None
HAVE_NUMPY = importlib.util.find_spec("numpy") is not None

HEAD = "@characters\nA: { persona: a }\nB: { persona: b }\n---\n[source talk.mp4]\n"


def write(folder, body, head=HEAD):
    script = Path(folder) / "short.conv"
    script.write_text(head + body, encoding="utf-8")
    return script


class Plans(unittest.TestCase):
    def plan(self, body, head=HEAD):
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            return edit.plan(write(folder, body, head))

    def test_lines_play_in_the_order_written_trimmed_and_short_pauses_kept(self):
        made = self.plan("A[start:10, end:14, in:11]: one two three\n"
                         "B[start:14.5, end:16]: four five\n"
                         "A[start:2, end:4, out:3.5]: six seven\n")
        clips = made["clips"]
        self.assertEqual([(c["a"], c["b"]) for c in clips], [(11, 14.5), (14.5, 16), (2, 3.5)])  # a pause played
        self.assertEqual([c["at"] for c in clips], [0.0, 3.5, 5.0])
        self.assertEqual(made["seconds"], 6.5)
        self.assertEqual((made["aspect"], made["loud"], made["captions"]["style"]), ("9:16", -14.0, "pop"))

    def test_leads_and_trails_never_cross(self):
        made = self.plan("A[start:0, end:1]: one\n[cut trail:0.75]\nB[start:10, end:11]: two\n"
                         "[cut lead:0.75]\nA[start:20, end:21]: three\n")
        sounds = [c["sound"] for c in made["clips"]]
        self.assertTrue(all(s["seconds"] > 0 for s in sounds), sounds)
        self.assertTrue(all(a["at"] <= b["at"] for a, b in zip(sounds, sounds[1:])), sounds)

    def test_sound_keeps_with_its_picture_when_a_lead_reaches_before_the_recording(self):
        made = self.plan("A[start:10, end:12]: one\n[cut lead:0.4]\nB[start:0, end:2]: two\n")
        sound = made["clips"][1]["sound"]
        self.assertEqual(sound["from"], 0.0)
        self.assertAlmostEqual(sound["at"], 2.0, places=2)            # the picture's own start: none to lead with

    def test_ordered_edit_points_are_left_where_they_are(self):
        made = self.plan("A[start:0, end:0.01]: a\n[cut]\nB[start:10, end:10.01]: b\n[cut]\nA[start:20, end:21]: c\n")
        third = made["clips"][2]
        self.assertAlmostEqual(third["sound"]["from"] - 20, third["sound"]["at"] - third["at"], places=3)
        self.assertLess(third["sound"]["from"], 20.0)

    def test_expressions_stay_shallow_however_many_steps(self):
        from constructive_media.shorts import edit

        made = edit.steps([(n * 0.25, n % 7 / 10) for n in range(400)], "t", 0.5)
        depth = most = 0
        for ch in made:
            depth += ch == "("
            depth -= ch == ")"
            most = max(most, depth)
        self.assertLess(most, 40)
        keys = [{"property": "zoom", "value": 1 + n % 5 / 10, "at": n * 0.1, "ease": "linear"} for n in range(300)]
        self.assertLess(edit.expression(keys, "zoom", 0.0, 30.0, "t").count("if("), 300)

    def test_a_pause_plays_unless_it_is_cut(self):
        made = self.plan("A[start:10, end:14]: one\nB[start:17, end:21]: two\n[cut]\nA[start:23, end:25]: three\n")
        self.assertEqual([(c["a"], c["b"]) for c in made["clips"]], [(10, 17), (17, 21), (23, 25)])
        self.assertEqual(made["seconds"], 13.0)
        self.assertEqual([c["join"] for c in made["clips"][1:]], [{"kind": "cut"}, {"kind": "cut"}])

    def test_a_transition_overlaps_two_pictures_and_a_j_cut_moves_the_sound(self):
        made = self.plan("A[start:10, end:14]: one\n[join dissolve for:0.5]\nB[start:20, end:24]: two\n"
                         "[cut lead:0.4]\nA[start:30, end:33]: three\n")
        a, b, c = made["clips"]
        self.assertEqual((b["at"], b["overlap"]), (3.5, 0.5))           # the dissolve starts 0.5 s early
        self.assertEqual(c["at"], 7.5)
        self.assertAlmostEqual(a["sound"]["at"] + a["sound"]["seconds"], 3.75 + 0.25, places=3)
        self.assertAlmostEqual(c["sound"]["at"], 7.5 - 0.4 - 0.04, places=3)    # heard 0.4 s before it is seen
        self.assertAlmostEqual(c["sound"]["from"], 30 - 0.44, places=3)
        self.assertEqual(made["seconds"], 10.5)

    def test_keys_on_one_timeline_from_lines_words_and_frames(self):
        from constructive_media.shorts import edit

        keys = self.plan("[frame 9:16 centre zoom:1->1.4]\nA[start:0, end:4]: aa\nB[start:10, end:14]: bb\n")["keys"]
        zooms = [(k["at"], k["value"], k["ease"]) for k in keys if k["property"] == "zoom"]
        self.assertEqual(zooms, [(0.0, 1, "hold"), (8.0, 1.4, "in-out")])          # a frame moves until the end
        self.assertAlmostEqual(edit.value_at(keys, "zoom", 4.0), 1.2, places=6)
        self.assertEqual(edit.value_at(keys, "follow", 1.0), "centre")
        # Words take the line's time by their letters: "one " is 4 of the 19 letters of four seconds.
        keys = self.plan("B[start:10, end:14, offset:-0.5/0->0.5/0]: one <key zoom:2> two <frame zoom:3> three "
                         "four\n")["keys"]
        zooms = [(k["at"], k["value"], k["ease"]) for k in keys if k["property"] == "zoom"]
        self.assertEqual(zooms, [(round(4 * 4 / 19, 4), 2, "in-out"), (round(4 * 8 / 19, 4), 3, "hold")])
        self.assertAlmostEqual(edit.value_at(keys, "x", 2.0), 0.0, places=6)        # half way through the pan
        self.assertAlmostEqual(edit.value_at(keys, "zoom", 1.0), 2.0)               # eased to by "two", held
        self.assertAlmostEqual(edit.value_at(keys, "zoom", 1.8), 3.0)               # punched in at "three"

    def test_a_first_key_later_than_the_start_is_eased_to_and_a_value_holds_across_lines(self):
        from constructive_media.shorts import edit

        made = self.plan("A[start:0, end:4, zoom:2@2, ease:linear]: one\nB[start:10, end:12]: two\n")
        self.assertAlmostEqual(edit.value_at(made["keys"], "zoom", 1.0), 1.5)
        self.assertAlmostEqual(edit.value_at(made["keys"], "zoom", 5.0), 2.0)       # held into the next line

    def test_eases(self):
        from constructive_media.shorts import edit

        self.assertEqual([round(edit.ease(e, 0.5), 3) for e in ("linear", "in", "out", "in-out")],
                         [0.5, 0.25, 0.75, 0.5])
        self.assertLess(edit.ease("in-out", 0.1), 0.1)

    def test_what_cannot_be_made_is_said(self):
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            for body, said in (("A: no time\n", "start:"), ("[frame zoom:9]\nA[start:0, end:1]: x\n", "out of range"),
                               ("", "no line")):
                with self.subTest(body=body), self.assertRaisesRegex(edit.EditError, said):
                    edit.plan(write(folder, body))
            with self.assertRaisesRegex(edit.EditError, "no such video"):
                edit.render(write(folder, "A[start:0, end:1]: x\n"), Path(folder) / "out.mp4")


class Writing(unittest.TestCase):
    def test_a_short_that_follows_whoever_talks_follows_each_lines_speaker(self):
        from constructive_media.shorts import edit

        chosen = {"title": "Talk", "lines": [{"who": "HOST", "start": 1.0, "end": 3.0, "text": "Why?"},
                                             {"who": "GUEST", "start": 3.2, "end": 6.0, "text": "Because."}]}
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "talk.mp4").write_bytes(b"")
            script = edit.write(Path(folder) / "s.conv", video=Path(folder) / "talk.mp4", chosen=chosen, characters={},
                                aspect="9:16", size=(1080, 1920), loud=-14, captions=False, framing="speaker")
            made = edit.plan(script)
        follows = [(k["value"], k["at"]) for k in made["keys"] if k["property"] == "follow"]
        self.assertEqual(follows[-2:], [("HOST", 0.0), ("GUEST", 2.2)])

    def test_the_script_of_a_short_reads_back_as_the_same_cut(self):
        from constructive_media.shorts import edit

        chosen = {"title": "Postgres", "lines": [
            {"who": "HOST", "start": 6.2, "end": 14.0, "text": "Postgres [was] built <at> Berkeley."},
            {"who": "GUEST", "start": 8.0, "end": 9.0, "text": "Right."},
            {"who": "GUEST", "start": 13.5, "end": 20.0, "text": "Because it was."}]}
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "talk [1].mp4").write_bytes(b"")
            out = Path(folder) / "shorts"
            out.mkdir()
            (Path(folder) / "brand font.ttf").write_bytes(b"")
            script = edit.write(out / "short-01.conv", video=Path(folder) / "talk [1].mp4", chosen=chosen,
                                characters={"HOST": {"persona": "dan"}}, aspect="9:16", size=(1080, 1920), loud=-14,
                                captions=True, framing="group", font=Path(folder) / "brand font.ttf")
            text = script.read_text()
            made = edit.plan(script)
        self.assertIn("[source ../talk %5B1%5D.mp4]", text)
        self.assertIn("HOST: { persona: dan }", text)
        self.assertIn("[frame follow:group]", text)
        self.assertEqual(made["captions"]["font"], str((Path(folder) / "brand font.ttf").resolve()))
        self.assertIn("# GUEST, said over the line before", text)
        self.assertEqual([(c["who"], c["a"], c["b"]) for c in made["clips"]], [("HOST", 6.2, 14.0), ("GUEST", 14.0, 20.0)])
        self.assertEqual(made["clips"][0]["words"], "Postgres (was) built (at) Berkeley.".split())
        self.assertTrue(made["video"].endswith("talk [1].mp4"))
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "talk.mp4").write_bytes(b"")
            script = Path(folder) / "s.conv"
            script.write_text("# edited by hand\n")
            edit.write(script, video=Path(folder) / "talk.mp4", chosen=chosen, characters={}, aspect="9:16",
                       size=(1080, 1920), loud=-14, captions=False, framing="face")
            self.assertEqual((Path(folder) / "s.before.conv").read_text(), "# edited by hand\n")


def make_room(path: Path, seconds: float = 10.0) -> Path:
    """The recording: brightness left to right, green then purple at 5 s, 440 Hz then 880 Hz at 5 s."""
    from constructive_media import ffmpeg

    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
               "-f", "lavfi", "-i", f"nullsrc=s=640x360:r=24:d={seconds}",
               "-f", "lavfi", "-i", f"aevalsrc='0.5*sin(2*PI*if(lt(t,5),440,880)*t)':s=48000:d={seconds}",
               "-vf", "geq=lum='X/W*255':cb='if(lt(T,5),60,200)':cr=128,format=yuv420p",
               "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-c:a", "aac", "-shortest", path)
    return path


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class Made(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        make_room(self.root / "talk.mp4")

    def frame(self, video, at):
        import numpy as np

        from constructive_media import ffmpeg

        raw = ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", f"{at}", "-i", video, "-frames:v", "1",
                         "-f", "rawvideo", "-pix_fmt", "yuv444p", "-", binary=True).stdout
        found = ffmpeg.probe(video)
        return np.frombuffer(raw, dtype=np.uint8).reshape(3, found.height, found.width).astype(float)

    def where(self, video, at):
        """Where the window was, from a frame: the middle's place in the room and how much of it is seen."""
        y = self.frame(video, at)[0]
        middle = y.shape[0] // 2
        row = y[middle, 4:-4]
        return row[len(row) // 2] / 255, (row[-1] - row[0]) / 255 * len(y[middle]) / len(row)

    def render(self, body, **how):
        from constructive_media.shorts import edit

        return edit.render(write(self.root, body), self.root / "short.mp4", **how)

    def test_a_push_in_and_a_pan_are_seen_in_the_frames(self):
        told = self.render("[output 1:1 size:360x360]\n[captions off]\n[frame centre]\n"
                           "A[start:1, end:3, zoom:1->2]: one two three\n[cut]\n"
                           "B[start:6, end:9, zoom:2, offset:-1/0->1/0, ease:linear]: four five six\n")
        self.assertEqual((told["size"], told["seconds"]), ([360, 360], 5.0))
        middle, seen = self.where(told["output"], 0.05)
        self.assertAlmostEqual(seen, 360 / 640, delta=0.04)               # zoom 1: a square as tall as the room
        self.assertAlmostEqual(middle, 0.5, delta=0.03)
        _, seen = self.where(told["output"], 1.95)
        self.assertAlmostEqual(seen, 180 / 640, delta=0.03)               # zoom 2: half as wide
        left, _ = self.where(told["output"], 2.1)
        right, _ = self.where(told["output"], 4.9)
        self.assertAlmostEqual(left, 90 / 640 + 0.03 * 0.72, delta=0.05)  # from the left of the room ...
        self.assertAlmostEqual(right, 550 / 640, delta=0.05)              # ... to the right, linearly

    def test_word_keys_push_in_hold_and_punch(self):
        told = self.render("[output 1:1 size:360x360]\n[captions off]\n[frame centre]\n"
                           "A[start:0, end:4]: aaa <key zoom:1.5 ease:linear> bbb ccc <key zoom:3 ease:hold> ddd\n")
        seen = [self.where(told["output"], t)[1] * 640 / 360 for t in (0.04, 0.5, 1.5, 2.9, 3.1)]
        self.assertAlmostEqual(1 / seen[0], 1.0, delta=0.05)
        self.assertAlmostEqual(1 / seen[1], 1.25, delta=0.08)    # half way to "bbb"
        self.assertAlmostEqual(1 / seen[2], 1.5, delta=0.06)     # held
        self.assertAlmostEqual(1 / seen[3], 1.5, delta=0.06)
        self.assertAlmostEqual(1 / seen[4], 3.0, delta=0.2)      # punched at "ddd"

    def test_a_dissolve_blends_and_a_j_cut_is_heard_first(self):
        import numpy as np

        from constructive_media import ffmpeg

        told = self.render("[output 1:1 size:360x360]\n[captions off]\n"
                           "A[start:1, end:3]: one\n[cut lead:0.4]\nB[start:6, end:8]: two\n"
                           "[join dissolve for:0.6]\nA[start:1, end:3]: three\n")
        self.assertEqual(told["joins"], [{"kind": "cut", "lead": 0.4}, {"kind": "dissolve", "for": 0.6}])
        colour = lambda at: self.frame(told["output"], at)[1].mean()  # noqa: E731
        self.assertLess(colour(1.0), 90)                                  # green
        self.assertGreater(colour(3.0), 170)                              # purple
        self.assertTrue(100 < colour(3.7) < 160, colour(3.7))             # half way through the dissolve
        pcm = np.frombuffer(ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-i", told["output"], "-ac", "1", "-ar", "16000",
                                       "-f", "f32le", "-", binary=True).stdout, dtype=np.float32)

        def pitch(at):
            piece = pcm[int(at * 16000):int((at + 0.15) * 16000)]
            return np.sum(np.abs(np.diff(np.sign(piece))) > 0) / 2 / 0.15

        self.assertAlmostEqual(pitch(1.2), 440, delta=40)
        self.assertAlmostEqual(pitch(1.75), 880, delta=60)                 # B is heard before it is seen at 2 s
        self.assertAlmostEqual(pitch(2.5), 880, delta=60)

    def test_a_face_is_followed_and_a_named_person_needs_to_be_told_from_the_others(self):
        from .test_shorts import Finder

        told = self.render("[output 9:16 size:360x640]\n[captions off]\n[frame follow:faces]\n"
                           "A[start:1, end:3]: one\n[cut]\nB[start:6, end:8, follow:B]: two\n", finder=Finder())
        middle, _ = self.where(told["output"], 1.0)
        self.assertAlmostEqual(middle, 0.68, delta=0.04)                   # on the stand-in's face
        self.assertEqual(len(told["notes"]), 1)
        self.assertIn("B followed by the faces", told["notes"][0])

        asked = []

        def look(source, first, seconds, rate, width, height, finder, detector, settings):
            asked.append(finder)
            seen = types.SimpleNamespace(x=0.15, y=0.3, w=0.1, h=0.2, track=7, cx=0.2)
            return [[seen] for _ in range(int(seconds * rate))]

        reframe = types.SimpleNamespace(_look=look, _tracks=lambda looks: None, _mouths=lambda looks: None,
                                        _voices=lambda looks, said, rate: {"B": [7]})
        with mock.patch.dict(sys.modules, {"constructive_media.reframe": reframe}):
            told = self.render("[output 9:16 size:360x640]\n[captions off]\n"
                               "A[start:1, end:3]: one\n[cut]\nB[start:6, end:8, follow:B]: two\n", finder=Finder())
        self.assertEqual(told["notes"], [])
        self.assertIsInstance(asked[0], Finder)                           # the caller's finder, passed on
        middle, _ = self.where(told["output"], 3.0)
        self.assertAlmostEqual(middle, 0.2, delta=0.05)                    # on B's face, told by their voice

    def test_too_big_is_refused_and_a_failed_render_leaves_the_last_one(self):
        from constructive_media.shorts import edit

        with self.assertRaisesRegex(edit.EditError, "at most 4096"):
            self.render("[output size:8000x8000]\nA[start:1, end:2]: one\n")
        (self.root / "short.mp4").write_bytes(b"the last one")
        with mock.patch.object(edit, "_graph_file", lambda script: ["-filter_complex", "nonsense["]), \
                self.assertRaises(Exception):
            self.render("[captions off]\nA[start:1, end:2]: one\n")
        self.assertEqual((self.root / "short.mp4").read_bytes(), b"the last one")
        self.assertEqual(list(self.root.glob(".*part*")), [])

    def test_captions_and_what_was_made_are_told(self):
        told = self.render("[output 1:1 size:360x360]\n[captions pop colour:#ffff00 size:40]\n"
                           "A[start:1, end:3]: hello there friend\n")
        y = self.frame(told["output"], 0.5)
        self.assertGreater(((y[0] > 200) & (y[1] < 100)).sum(), 200)       # yellow words
        self.assertEqual(told["lines"], 1)
        json.dumps(told)


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL, "ffmpeg and Pillow are needed")
class FromShorts(unittest.TestCase):
    def test_each_short_has_its_script_and_it_makes_the_short_again(self):
        from constructive_media import ffmpeg, shorts
        from constructive_media.shorts import edit

        from .test_shorts import TALK, Finder
        from .support import make_video

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video = make_video(root / "talk.mp4", colours=("0x305080",), seconds=66.0, size="640x360")
            script = root / "talk.conv"
            script.write_text("@characters\nHOST: { persona: host }\nGUEST: { persona: guest }\n---\n"
                              "[source talk.mp4]\n" + "\n".join(
                                  f"{l['who']}[start:{l['start']:.2f}, end:{l['end']:.2f}]: {l['text']}" for l in TALK)
                              + "\n")
            told = shorts.make(video, root / "out", script=script, count=1, shortest=10, longest=20, finder=Finder())
            first = told["shorts"][0]
            written = Path(first["script"])
            self.assertEqual(written, Path(first["file"]).with_suffix(".conv"))
            text = written.read_text()
            self.assertIn("[source ../talk.mp4]", text)
            self.assertIn("[frame follow:faces]", text)
            self.assertIn("HOST: { persona: host }", text)
            again = edit.render(written, root / "again.mp4", finder=Finder())
            self.assertAlmostEqual(again["seconds"], first["seconds"], delta=0.3)
            self.assertEqual(ffmpeg.probe(again["output"]).width, 1080)

    def test_the_graph_is_read_from_a_file_as_this_ffmpeg_reads_one(self):
        from constructive_media.shorts import edit

        for said, flag in (("-filter_complex_script <filename>  read complex filtergraph description from a file",
                            "-filter_complex_script"),
                           ("-filter_complex_script <filename>  deprecated, use -/filter_complex instead",
                            "-/filter_complex"),
                           ("-filter_complex <graph_description>  create a complex filtergraph", "-/filter_complex")):
            done = mock.Mock(stdout=said)
            with self.subTest(said=said), mock.patch("subprocess.run", return_value=done):
                self.assertEqual(edit._graph_file(Path("g.txt"))[0], flag)

    def test_the_command(self):
        from .test_cli import run

        with tempfile.TemporaryDirectory() as folder:
            make_room(Path(folder) / "talk.mp4")
            script = write(folder, "[output 1:1 size:360x360]\n[captions off]\n[frame centre]\n"
                                   "A[start:1, end:3]: one\n[join whip:right]\nB[start:6, end:8]: two\n")
            status, out, err = run("shorts", "render", str(script), str(Path(folder) / "out.mp4"))
            self.assertEqual(status, 0, err)
            self.assertIn("joins: whip", out)
            status, _, err = run("shorts", "render", str(script))
            self.assertNotEqual(status, 0)
            self.assertIn("say where the short goes", err)


if __name__ == "__main__":
    unittest.main()
