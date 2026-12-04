"""Shorts picked from a take: what was said once, from the microphone that heard it loudest, and which camera
shows each line, held.

The made-up shoot is the one in test_shorts_take: CAM1 (the primary, 0-10 s), CAM2 (4-12 s), LAV1 worn by Jo
Host (-1-11 s) and LAV2 worn by Sam Guest (0.5-9.5 s).
"""

import importlib.util
import tempfile
import unittest
from pathlib import Path

from .support import HAVE_FFMPEG
from .test_shorts_take import loud_between, make_camera, make_mic, shoot

HAVE_PIL = importlib.util.find_spec("PIL") is not None
HAVE_NUMPY = importlib.util.find_spec("numpy") is not None


def face(x, h, y=0.3):
    from constructive_media.faces import Face

    return Face(x=x, y=y, w=h * 0.6, h=h, score=0.9)


def said(start, end, text, **more):
    words, at = [], start
    step = (end - start) / len(text.split())
    for word in text.split():
        words.append({"start": round(at, 3), "end": round(at + step * 0.8, 3), "text": word})
        at += step
    return {"start": start, "end": end, "text": text, "words": words, **more}


# Both microphones wrote down both lines, each in its own time; the camera wrote down a line nobody's mic won.
TRANSCRIPTS = {
    "LAV1": [said(3.0, 4.0, "So what changed?"), said(4.0, 6.5, "We stopped shipping on Fridays.")],     # +-1 s
    "LAV2": [said(1.5, 2.5, "So what changed?"), said(2.5, 5.0, "We stopped shipping on Fridays.",
                                                          voice="SPEAKER_01")],                          # +0.5 s
    "CAM1": [said(8.0, 9.0, "And then quiet.", named="Jo Host"), said(3.1, 5.0, "We stopped shipping.")],
}


def levels_for(recording):
    """LAV1 hears the question loudest (take 2-3 s), LAV2 the answer (take 3-5.5 s)."""
    return {"LAV1": loud_between(3.0, 4.0), "LAV2": loud_between(2.5, 5.0)}.get(recording.label)


@unittest.skipUnless(HAVE_NUMPY, "numpy is needed")
class WhatWasSaid(unittest.TestCase):
    def test_each_line_once_from_the_microphone_that_heard_it_loudest(self):
        from constructive_media.shorts import cameras

        made = shoot(levels=levels_for)
        lines = cameras.transcript(made, lambda r: TRANSCRIPTS.get(r.label))
        told = [(line["who"], line["start"], line["end"], line["text"], line["heard"]) for line in lines]
        self.assertEqual(told, [
            ("Jo Host", 2.0, 3.0, "So what changed?", "LAV1"),                         # LAV1's, in take time
            ("Sam Guest", 3.0, 5.5, "We stopped shipping on Fridays.", "LAV2"),      # its wearer, before the voice
            ("Jo Host", 8.0, 9.0, "And then quiet.", "CAM1"),                        # nobody's: from the camera
        ])
        self.assertEqual(lines[0]["words"][0], {"start": 2.0, "end": 2.267, "text": "So"})

    def test_lines_no_camera_saw_are_left_out_and_a_character_has_its_wearers_mic(self):
        from constructive_media.shorts import cameras

        made = shoot(levels=levels_for)
        lines = cameras.transcript(made, lambda r: {"LAV1": [said(-0.8, -0.2, "Before any camera.")]}.get(r.label))
        self.assertEqual(lines, [])
        cast = cameras.characters([{"who": "Jo Host"}, {"who": "SPEAKER_01"}, {"who": "3rd voice"}], made)
        self.assertEqual(cast, {"JO_HOST": {"persona": "jo-host", "who": "Jo Host", "mic": "LAV1"},
                                "SPEAKER_01": {"persona": "speaker-01", "who": "SPEAKER_01"},
                                "S_3RD_VOICE": {"persona": "3rd-voice", "who": "3rd voice"}})


@unittest.skipUnless(HAVE_PIL, "Pillow is needed")
class WhichCamera(unittest.TestCase):
    LINES = [{"who": "HOST", "start": 0.0, "end": 6.0}, {"who": "GUEST", "start": 7.5, "end": 8.5},
             {"who": "HOST", "start": 8.6, "end": 9.4}, {"who": "GUEST", "start": 9.5, "end": 10.5}]
    TIGHT = [[face(0.45, 0.4)]] * 6                                 # one big face
    WIDE = [[face(0.2, 0.12), face(0.45, 0.12), face(0.7, 0.12)]] * 6  # three small ones

    def graded(self):
        from constructive_media.shorts import cameras

        return {"TIGHT": cameras.grade(self.TIGHT, 0.32), "WIDE": cameras.grade(self.WIDE, 0.32)}

    def test_tight_on_someone_talking_alone_and_wide_when_the_talk_goes_back_and_forth(self):
        from constructive_media.shorts import cameras

        graded = self.graded()
        self.assertGreater(graded["TIGHT"]["face"], graded["WIDE"]["face"])
        self.assertEqual(graded["WIDE"]["faces"], 3)
        self.assertTrue(cameras.alone(self.LINES, 0))
        self.assertFalse(cameras.alone(self.LINES, 1))
        pieces = [{"who": "GUEST", "start": 0.0, "end": 1.5}, {"who": "GUEST", "start": 1.7, "end": 3.2},
                  {"who": "HOST", "start": 6.0, "end": 6.5}]
        self.assertTrue(cameras.alone(pieces, 0))                 # one answer, cut in two by the transcript
        self.assertFalse(cameras.alone(pieces[:1] + pieces[2:], 0))
        unknown = [pieces[0], {"who": "speaker", "start": 1.6, "end": 2.0}, {**pieces[1], "start": 2.1}]
        self.assertTrue(cameras.alone(unknown, 1))                # a piece nobody was named for, inside an answer
        self.assertEqual(cameras.prefer(self.LINES, 0, graded),
                         ("TIGHT", "tight on HOST talking alone: a face 40% of the picture's height"))
        self.assertEqual(cameras.prefer(self.LINES, 2, graded),
                         ("WIDE", "wide: the talk goes back and forth, 3 faces in frame"))
        self.assertEqual(cameras.prefer(self.LINES, 2, {"WIDE": graded["WIDE"]}), ("WIDE", "the one camera rolling"))

    def test_a_camera_is_held_and_never_cut_to_for_a_flash(self):
        from constructive_media.shorts import cameras

        lines = [{"start": 0.0, "end": 4.0}, {"start": 4.0, "end": 4.8}, {"start": 4.8, "end": 8.0},
                 {"start": 8.0, "end": 8.5}, {"start": 8.5, "end": 12.0}]
        preferred = [("A", "a"), ("B", "b"), ("A", "a"), ("B", "b"), ("B", "b")]
        both = [["A", "B"]] * 5
        held = cameras.hold(lines, preferred, both, shortest=2.0)
        self.assertEqual([c for c, _ in held], ["A", "A", "A", "B", "B"])
        self.assertEqual(held[1][1], "held: B would be on 0.8 s, under 2 s")
        # A camera that was not rolling through a line is never held over it.
        held = cameras.hold(lines, preferred, [["A", "B"], ["B"], ["A", "B"], ["A", "B"], ["A", "B"]], shortest=2.0)
        self.assertEqual([c for c, _ in held], ["A", "B", "B", "B", "B"])
        self.assertTrue(held[2][1].startswith("held: B has been on 0.8 s"))


class Written(unittest.TestCase):
    def test_the_script_says_each_lines_camera_and_sound_and_why_and_reads_back(self):
        from constructive_media.conv import parse
        from constructive_media.shorts import cameras

        chosen = {"title": "So what changed", "lines": [{"who": "Jo Host", "start": -2.5, "end": -1.0, "text": "So what changed?"},
                                                        {"who": "SPEAKER_01", "start": 61.0, "end": 63.0, "text": "We [stopped]."}]}
        cast = {"JO_HOST": {"persona": "jo-host", "who": "Jo Host", "mic": "LAV 1"}}
        with tempfile.TemporaryDirectory() as folder:
            written = cameras.write(Path(folder) / "short-01.conv", take="panel-01", chosen=chosen, cast=cast,
                                    seen=[("WIDE", "the one camera rolling"), ("CAM [2]", "tight on SPEAKER_01")],
                                    heard=[("LAV 1", "JO_HOST's mic:"), ("LAV2", "heard it loudest, by 9 dB")],
                                    aspect="9:16", size=(1080, 1920), loud=-14, captions=True)
            text = written.read_text(encoding="utf-8")
        self.assertIn('JO_HOST: { persona: jo-host, mic: "LAV 1" }', text)
        self.assertIn("# WIDE: the one camera rolling; heard through LAV 1: JO_HOST's mic:", text)
        self.assertIn("JO_HOST[start:-2.50, end:-1.00, camera:WIDE, sound:LAV.1]: So what changed?", text)
        scene = parse(text)
        lines = [item for item in scene["items"] if item["type"] == "line"]
        self.assertEqual([(l["overrides"]["start"], l["overrides"]["camera"], l["overrides"]["sound"]) for l in lines],
                         [(-2.5, "WIDE", "LAV.1"), (61.0, "CAM.[2]", "LAV2")])        # patterns that fit them
        self.assertEqual(scene["characters"]["JO_HOST"]["mic"], "LAV 1")


class Finder:
    """A stand-in face finder: CAM2's picture (blue-tinted) shows one big face, CAM1's three small ones."""

    def find(self, images, confidence=0.6):
        from PIL import Image

        out = []
        for image in images:
            red = Image.open(image).convert("YCbCr").getpixel((10, 10))[2]
            out.append([face(0.45, 0.4)] if red < 128 else [face(0.2, 0.12), face(0.45, 0.12), face(0.7, 0.12)])
        return out


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class Picked(unittest.TestCase):
    def test_shorts_from_a_take_are_picked_written_and_made(self):
        from constructive_media.conv import parse
        from constructive_media.shorts import cameras

        transcripts = {"LAV1": [said(1.2, 3.0, "Here is a question for you, my friend?"),
                                said(8.2, 12.0, "That is the whole story then, and we never once looked back.")],
                       "LAV2": [said(2.0, 5.5, "The first version shipped with no tests at all, and it broke.")]}
        lav1 = loud_between(1.2, 3.0)
        lav1[820:1200] = 0.3
        levels = {"LAV1": lav1, "LAV2": loud_between(2.0, 5.5)}       # each in its own time, 100 a second
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            from dataclasses import replace

            make_camera(root / "cam1.mp4", 12, 200, 100)
            make_camera(root / "cam2.mp4", 8, 60, 3)
            make_mic(root / "lav1.wav", 12, "880")
            make_mic(root / "lav2.wav", 9, "330")
            made = shoot(root, levels=lambda r: levels.get(r.label))
            made.recordings[0] = replace(made.recordings[0], seconds=12.0)
            told = cameras.make("panel-01", root / "out", count=1, shortest=4, longest=12, captions=False,
                                aspect="1:1", finder=Finder(), shoot=made, shortest_shot=1.0,
                                said=lambda r: transcripts.get(r.label))
            (short,) = told["shorts"]
            self.assertTrue(Path(short["file"]).is_file())
            self.assertEqual(told["video"], "take:panel-01")
            script = (root / "out" / "script.conv").read_text(encoding="utf-8")
            self.assertIn("[source take:panel-01]", script)
            text = Path(short["script"]).read_text(encoding="utf-8")
            scene = parse(text)
            lines = [item for item in scene["items"] if item["type"] == "line"]
            self.assertEqual([l["speaker"] for l in lines], ["JO_HOST", "SAM_GUEST", "JO_HOST"])
            self.assertEqual([l["overrides"]["sound"] for l in lines], ["LAV1", "LAV2", "LAV1"])
            self.assertEqual(lines[0]["overrides"]["camera"], "CAM1")            # CAM2 was not rolling yet
            self.assertEqual(lines[1]["overrides"]["camera"], "CAM1")            # it started inside the line
            self.assertEqual(lines[2]["overrides"]["camera"], "CAM2")            # alone at length: the tight one
            self.assertIn("# CAM2: tight on JO_HOST", text)
            self.assertEqual([h["sound"] for h in short["heard"]], ["LAV1", "LAV2", "LAV1"])


class Command(unittest.TestCase):
    def test_a_take_is_named_take_colon_and_its_lines_are_told(self):
        import contextlib
        import io
        from unittest import mock

        from constructive_media.cli import main
        from constructive_media.shorts import cameras

        asked = {}

        def make(take, folder, **how):
            asked.update(take=take, folder=folder, **how)
            return {"shorts": [{"file": "out/short-01.mp4", "seconds": 30, "title": "A title", "why": ["opens a thought"],
                                "lines": [{"who": "JO_HOST", "start": 62.5, "camera": "WIDE", "camera_why": "the one camera rolling",
                                           "sound": "LAV1", "sound_why": "JO_HOST's mic:"}], "notes": []}],
                    "left_out": [], "folder": "out"}

        out = io.StringIO()
        with mock.patch.object(cameras, "make", make), contextlib.redirect_stdout(out):
            main(["shorts", "take:panel-01", "out", "--shortest-shot", "3", "--count", "1"])
        self.assertEqual((asked["take"], asked["folder"], asked["shortest_shot"], asked["count"]), ("panel-01", "out", 3.0, 1))
        self.assertIn("1:02.5 JO_HOST: WIDE (the one camera rolling), heard through LAV1 (JO_HOST's mic:)", out.getvalue())


if __name__ == "__main__":
    unittest.main()
