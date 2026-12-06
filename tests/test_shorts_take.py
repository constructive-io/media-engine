"""A short cut from a take: each line seen through a camera and heard through a microphone of one shoot.

The made-up shoot: two cameras and two worn microphones, none started together.

    CAM1  the primary, 10 s from take time 0; its picture is red-tinted (cr 200)
    CAM2  8 s from take time 4; blue-tinted (cr 60); its own 0-3 s are pale (cb 60), the rest dark (cb 200)
    LAV1  worn by Jo Host, 12 s from take time -1; 880 Hz for its own first 5 s, then 1760 Hz
    LAV2  worn by Sam Guest, 9 s from take time 0.5; 330 Hz

So a frame says which camera it came from and when in that camera's own time it was taken, and the sound says
which microphone it came from and when in its own time.
"""

import importlib.util
import tempfile
import unittest
from pathlib import Path

from .support import HAVE_FFMPEG

HAVE_PIL = importlib.util.find_spec("PIL") is not None
HAVE_NUMPY = importlib.util.find_spec("numpy") is not None

HEAD = ("@characters\nHOST: { persona: jo-host }\nGUEST: { persona: sam-guest }\n---\n"
        "[source take:panel-01]\n[output 1:1 size:240x240]\n[captions off]\n[frame centre]\n")


def recordings(folder=None):
    from constructive_media.shorts.shoot import Recording

    at = (lambda name: Path(folder) / name) if folder else (lambda name: Path(f"/nowhere/{name}"))
    return [
        Recording("CAM1", at("cam1.mp4"), 0.0, 10.0, picture=True, sound=True, primary=True, names=("a/CAM1.mp4",)),
        Recording("CAM2", at("cam2.mp4"), 4.0, 8.0, picture=True, sound=True),
        Recording("LAV1", at("lav1.wav"), -1.0, 12.0, sound=True, role="lav", wearer=("Jo Host", "jo-host")),
        Recording("LAV2", at("lav2.wav"), 0.5, 9.0, sound=True, role="lav", wearer=("Sam Guest", "sam-guest")),
    ]


def shoot(folder=None, *, words=None, levels=None, wearers=True, kept=None):
    from dataclasses import replace

    from constructive_media.shorts.shoot import Shoot

    found = recordings(folder)
    if not wearers:
        found = [replace(r, wearer=()) for r in found]
    if kept is not None:
        found = [r for r in found if r.label in kept]
    return Shoot("panel-01", found, words=words, levels=levels)


def plan(body, made, head=HEAD, **how):
    from constructive_media.shorts import edit

    with tempfile.TemporaryDirectory() as folder:
        script = Path(folder) / "short.conv"
        script.write_text(head + body, encoding="utf-8")
        return edit.plan(script, shoot=made, **how)


def loud_between(start, end, seconds=12.0):
    """A level, `video.loudness.RATE` a second, quiet but for a loud stretch (in the recording's own time)."""
    import numpy as np

    from constructive_media.video.loudness import RATE

    level = np.full(int(seconds * RATE), 0.01)
    level[int(start * RATE):int(end * RATE)] = 0.3
    level[: int(0.5 * RATE)] = 0.3        # a loud moment of its own, so its loud level is not the room
    return level


class Choosing(unittest.TestCase):
    def test_a_label_is_found_as_media_take_finds_one(self):
        from constructive_media.shorts.shoot import ShootError

        made = shoot()
        self.assertEqual(made.find("CAM2").label, "CAM2")
        self.assertEqual(made.find("cam1").label, "CAM1")                  # its name, in any case
        self.assertEqual(made.find("CAM1.mp4").label, "CAM1")              # its file's name
        self.assertEqual(made.find("LAV2").label, "LAV2")
        self.assertEqual(made.find("LAV[2]").label, "LAV2")                # a pattern
        from dataclasses import replace

        spaced = shoot()
        spaced.recordings[1] = replace(spaced.recordings[1], label="CAM [2]")
        self.assertEqual(spaced.find("CAM.[2]").label, "CAM [2]")         # as a line writes it: `.` for the space
        with self.assertRaisesRegex(ShootError, "could be any of LAV1, LAV2"):
            made.find("LAV")
        with self.assertRaisesRegex(ShootError, "no recording called or matching `CAM9`; it has CAM1, CAM2"):
            made.find("CAM9")

    def test_the_primary_unless_a_camera_is_named_and_another_when_it_was_not_rolling(self):
        made = plan("HOST[start:5, end:6]: one\n[camera CAM2]\nGUEST[start:6.5, end:7.5]: two\n"
                    "HOST[start:1, end:2]: three\nGUEST[start:8, end:9, camera:auto]: four\n", shoot())
        seen = [(c["seen"]["recording"].label, c["seen"]["why"]) for c in made["clips"]]
        self.assertEqual(seen, [("CAM1", "the primary"), ("CAM2", "named"), ("CAM1", "the primary"),
                                ("CAM1", "the primary")])
        self.assertEqual(made["notes"], ["line 12: CAM2 was not rolling at 0:01.0-0:02.0; seen through CAM1 "
                                         "(the primary) instead"])

    def test_with_no_picture_on_the_primary_the_camera_rolling_then(self):
        from dataclasses import replace

        from constructive_media.shorts.shoot import Shoot

        found = [replace(r, primary=r.label == "LAV1") for r in recordings()]
        made = plan("HOST[start:5, end:6]: one\n", Shoot("panel-01", found))
        self.assertEqual([(c["seen"]["recording"].label, c["seen"]["why"]) for c in made["clips"]],
                         [("CAM1", "the camera rolling then")])
        with self.assertRaisesRegex(Exception, "no camera of take panel-01 was rolling through all of it"):
            plan("GUEST[start:-0.5, end:0.5]: two\n", shoot())

    def test_a_label_the_take_has_not_and_a_camera_with_no_picture_are_said(self):
        from constructive_media.shorts.edit import EditError

        with self.assertRaisesRegex(EditError, "take panel-01 has no recording called or matching `CAM9`"):
            plan("HOST[start:1, end:2, camera:CAM9]: one\n", shoot())
        with self.assertRaisesRegex(EditError, "LAV1 has no picture"):
            plan("[camera LAV1]\nHOST[start:1, end:2]: one\n", shoot())
        with self.assertRaisesRegex(EditError, "cut from take panel-01, so it takes no other recording"):
            plan("HOST[start:1, end:2]: one\n", shoot(), video="talk.mp4")

    @unittest.skipUnless(HAVE_NUMPY, "numpy is needed")
    def test_a_microphone_by_mic_then_wear_then_loudest_then_the_nearest(self):
        levels = {"LAV1": loud_between(9.0, 10.0), "LAV2": loud_between(3.0, 4.5)}
        made = shoot(levels=lambda r: levels.get(r.label))
        by_mic = HEAD.replace("{ persona: jo-host }", "{ persona: jo-host, mic: LAV2 }")
        heard = lambda body, head=HEAD, made=made: [(c["heard"]["recording"].label if c["heard"]["recording"] else None,  # noqa: E731
                                                     c["heard"]["why"]) for c in plan(body, made, head)["clips"]]
        self.assertEqual(heard("HOST[start:5, end:6]: one\n", by_mic), [("LAV2", "HOST's mic:")])
        self.assertEqual(heard("HOST[start:5, end:6]: one\n"), [("LAV1", "worn by HOST")])
        unworn = shoot(levels=lambda r: levels.get(r.label), wearers=False)
        self.assertEqual(heard("HOST[start:4, end:5]: one\n", made=unworn), [("LAV2", "heard it loudest, by 30 dB")])
        # Neither heard it clearly: a microphone all the same, the one that heard it best, never the camera's own.
        self.assertEqual(heard("HOST[start:6, end:7]: one\n", made=unworn),
                         [("LAV2", "the nearest microphone: none heard it clearly loudest")])
        close = {"LAV1": loud_between(0.5, 1.5), "LAV2": loud_between(0.5, 1.5)}
        close["LAV1"][700:800] = 0.2                    # take 6-7, each against its own loud level of 0.3
        close["LAV2"][550:650] = 0.25
        nearly = shoot(levels=lambda r: close.get(r.label), wearers=False)
        self.assertEqual(heard("HOST[start:6, end:7]: one\n", made=nearly),
                         [("LAV2", "heard it loudest, but by only 2 dB: who said it is not clear")])
        alone = shoot(levels=lambda r: levels.get(r.label), wearers=False, kept=("CAM1", "LAV1"))
        self.assertEqual(heard("HOST[start:6, end:7]: one\n", made=alone),
                         [("LAV1", "the take's one unworn microphone")])

    def test_a_mic_not_recording_gives_way_and_says_so_and_a_named_sound_wins(self):
        head = HEAD.replace("{ persona: sam-guest }", "{ persona: sam-guest, mic: LAV2 }")
        made = plan("GUEST[start:0, end:0.4]: one\nGUEST[start:2, end:3, sound:CAM2]: two\n"
                    "[sound CAM1]\nHOST[start:3, end:4]: three\n", shoot(), head)
        heard = [(c["heard"]["recording"].label, c["heard"]["why"]) for c in made["clips"]]
        # Before GUEST's mic began, HOST's is nearer than a camera: it is heard through that.
        self.assertEqual(heard, [("LAV1", "the one microphone recording then"), ("LAV2", "GUEST's mic:"),
                                 ("CAM1", "named")])
        self.assertIn("line 9: GUEST's mic LAV2 was not recording at 0:00.0-0:00.4", made["notes"])
        self.assertIn("line 10: CAM2 was not recording at 0:02.0-0:03.0", made["notes"])
        # A camera named while a microphone was recording is heard as asked, and warned of.
        self.assertTrue(any(n.startswith("warning: line 12: heard through the camera's own sound (CAM1, named), "
                                         "though LAV1, LAV2 was recording then") for n in made["notes"]), made["notes"])

    def test_a_line_no_microphone_was_recording_is_the_cameras_and_warned_of(self):
        from dataclasses import replace

        from constructive_media.shorts.shoot import Shoot

        # Two files of one worn microphone with a gap between them, as a recorder that starts a new file leaves.
        first = second = replace(recordings()[3], wearer=())
        gapped = Shoot("panel-01", [*[r for r in recordings() if r.picture],
                                    replace(first, label="LAV2-A", seconds=3.0),
                                    replace(second, label="LAV2-B", offset=5.0, seconds=4.0)])
        made = plan("GUEST[start:1, end:2]: one\nGUEST[start:4, end:4.5]: two\n", gapped)
        heard = [(c["heard"]["recording"].label, c["heard"]["why"]) for c in made["clips"]]
        self.assertEqual(heard, [("LAV2-A", "the take's one unworn microphone"), ("CAM1", "the camera's own sound")])
        self.assertEqual([n for n in made["notes"] if n.startswith("warning")],
                         ["warning: line 10: heard through the camera's own sound (CAM1): no microphone of take "
                          "panel-01 could be heard at 0:04.0-0:04.5 (none was recording then)"])
        # Named in the script as it was written, the camera is heard as asked, and warned of all the same.
        named = plan("GUEST[start:4, end:4.5, sound:CAM1]: two\n", gapped)
        self.assertIn("warning: line 9: heard through the camera's own sound (CAM1, named), though take panel-01 has "
                      "microphones (none heard then)", named["notes"])
        # A take with no microphone at all is heard through its camera as it always was, with nothing to warn of.
        bare = Shoot("panel-01", [r for r in recordings() if r.picture])
        made = plan("GUEST[start:4, end:4.5]: two\n", bare)
        self.assertEqual(made["clips"][0]["heard"]["why"], "the camera's own sound")
        self.assertFalse([n for n in made["notes"] if n.startswith("warning")])

    def test_a_microphone_that_is_not_to_be_had_refuses_the_cameras_sound_unless_allowed(self):
        from dataclasses import replace

        from constructive_media.shorts.edit import EditError
        from constructive_media.shorts.shoot import Shoot

        cameras = [r for r in recordings() if r.picture]
        board = Shoot("panel-01", [*cameras, replace(recordings()[2], wearer=(), role="board", here=False)])
        self.assertEqual(board.microphones, [])
        self.assertEqual([r.label for r in board.away], ["LAV1"])
        self.assertIn("LAV1 kept only in the cloud", board.wanting())
        with self.assertRaisesRegex(EditError, "would be heard through the camera's own sound, and its microphone "
                                               "LAV1 kept only in the cloud"):
            plan("HOST[start:5, end:6]: one\n", board)
        allowed = replace(board, camera_sound="allow")
        made = plan("HOST[start:5, end:6]: one\n", allowed)
        self.assertEqual(made["clips"][0]["heard"]["why"], "the camera's own sound")
        self.assertIn("(LAV1 kept only in the cloud)", " ".join(made["notes"]))
        # A microphone `media sync` has not placed: its time is not known, so a line no other covers is refused.
        unplaced = Shoot("panel-01", cameras, unplaced=("LAV9",), unplaced_microphones=("LAV9",))
        self.assertIn("`media sync panel-01` places them", unplaced.wanting())
        with self.assertRaisesRegex(EditError, "its microphone LAV9 not placed on its timeline"):
            plan("HOST[start:5, end:6]: one\n", unplaced)
        # A placed microphone recording then is heard, whatever else is not to be had.
        covered = Shoot("panel-01", [*cameras, recordings()[3]], unplaced=("LAV9",), unplaced_microphones=("LAV9",))
        self.assertEqual(plan("GUEST[start:5, end:6]: one\n", covered)["clips"][0]["heard"]["recording"].label,
                         "LAV2")

    @unittest.skipUnless(HAVE_NUMPY, "numpy is needed")
    def test_a_line_too_short_to_measure_is_measured_with_what_is_around_it(self):
        levels = {"LAV1": loud_between(9.0, 10.0), "LAV2": loud_between(3.0, 4.5)}
        made = shoot(levels=lambda r: levels.get(r.label), wearers=False)
        clip = plan("HOST[start:4.0, end:4.1]: Yes.\n", made)["clips"][0]       # LAV2's own 3.5-3.6
        self.assertEqual((clip["heard"]["recording"].label, clip["heard"]["why"]),
                         ("LAV2", "heard it loudest, by 30 dB"))

    def test_a_script_from_one_cameras_file_is_moved_into_its_take(self):
        from constructive_media.shorts.shoot import as_take

        made = shoot()
        text = ("# A short.\n@characters\nHOST: { persona: host }\n---\n[source /made/up/cam2.mp4]\n"
                "[output 9:16]\n[frame follow:faces]\nHOST[start:1.5, end:3]: One.\n[cut]\n"
                "HOST[start:1:01, end:1:02.5, in:1:01.2]: Two.\n")
        moved = as_take(text, made, made.find("CAM2"))
        self.assertIn("[source take:panel-01]\n[output 9:16]", moved)
        self.assertIn("HOST[start:5.50, end:7.00, camera:CAM2]: One.", moved)
        self.assertIn("HOST[start:1:05.00, end:1:06.50, in:1:05.20, camera:CAM2]: Two.", moved)
        self.assertTrue(moved.startswith("# A short.\n# Cut from take panel-01: CAM2 is a camera of it, +4.00 s"))
        # A script that says what it is heard through, names another file for a line, or has two source marks is
        # left as it was written.
        self.assertIsNone(as_take(text.replace("[output 9:16]", "[output 9:16]\n[sound room.wav]"), made,
                                  made.find("CAM2")))
        self.assertIsNone(as_take(text.replace("in:1:01.2", "source:/made/up/cam2.mp4"), made, made.find("CAM2")))
        self.assertIsNone(as_take(text.replace("[cut]", "[cut]\n[source /made/up/cam2.mp4]"), made,
                                  made.find("CAM2")))

    def test_words_are_the_heard_recordings_moved_into_take_time(self):
        said = {"LAV1": [{"start": 6.0, "end": 6.4, "text": "hello"}, {"start": 6.6, "end": 7.0, "text": "there"}],
                "CAM1": [{"start": 4.5, "end": 4.9, "text": "hello"}, {"start": 5.9, "end": 6.0, "text": "there"}]}
        made = plan("HOST[start:4.8, end:6.2]: Hello there.\n", shoot(words=lambda r: said.get(r.label)))
        clip = made["clips"][0]
        self.assertEqual(clip["heard"]["recording"].label, "LAV1")
        self.assertEqual([(round(a, 2), round(b, 2)) for a, b in clip["timed"]], [(5.0, 5.4), (5.6, 6.0)])
        self.assertEqual(made["timed_by"], "words")
        # Words given are in take time, and win.
        given = [{"start": 4.9, "end": 5.1, "text": "hello"}, {"start": 5.5, "end": 5.9, "text": "there"}]
        clip = plan("HOST[start:4.8, end:6.2]: Hello there.\n", shoot(words=lambda r: said.get(r.label)),
                    words=given)["clips"][0]
        self.assertEqual([round(a, 2) for a, _ in clip["timed"]], [4.9, 5.5])

    def test_a_line_from_before_the_primary_started_keeps_its_sound(self):
        from constructive_media.shorts.shoot import Recording, Shoot

        # Take time is the primary's own: a camera and a microphone that rolled before it are before zero.
        found = recordings() + [
            Recording("CAM0", Path("/nowhere/cam0.mp4"), -30.0, 25.0, picture=True, sound=True),
            Recording("LAV0", Path("/nowhere/lav0.wav"), -40.0, 60.0, sound=True, role="lav",
                      wearer=("Jo Host", "jo-host")),
        ]
        found = [r for r in found if r.label != "LAV1"]
        made = plan("HOST[start:-20, end:-18, camera:CAM0]: one\n[cut lead:0.4]\n"
                    "HOST[start:-12, end:-10, camera:CAM0]: two\n", Shoot("panel-01", found))
        first, second = (c["sound"] for c in made["clips"])
        self.assertEqual((first["at"], first["from"]), (0.0, -20.0))
        self.assertGreater(first["seconds"], 1.5)                         # heard, though take time is before zero
        self.assertAlmostEqual(second["from"], -12 - 0.44, places=3)       # and a lead reaches back as it does after
        self.assertAlmostEqual(first["seconds"] + second["seconds"], 4.0, delta=0.1)

    def test_a_pause_no_camera_saw_is_cut(self):
        from dataclasses import replace

        from constructive_media.shorts.shoot import Shoot

        found = [replace(r, seconds=6.0) if r.label == "CAM1" else r for r in recordings()]
        made = plan("HOST[start:5, end:5.8]: one\nHOST[start:6.5, end:7.5, camera:CAM2]: two\n",
                    Shoot("panel-01", found))
        self.assertEqual([(c["a"], c["b"]) for c in made["clips"]], [(5.0, 5.8), (6.5, 7.5)])
        made = plan("HOST[start:4.5, end:5]: one\nHOST[start:5.5, end:7.5]: two\n", shoot())
        self.assertEqual(made["clips"][0]["b"], 5.5)                      # one camera saw it: played through


def make_camera(path, seconds, cr, switch):
    from constructive_media import ffmpeg

    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
               "-f", "lavfi", "-i", f"nullsrc=s=320x180:r=25:d={seconds}",
               "-f", "lavfi", "-i", f"aevalsrc='0.3*sin(2*PI*220*t)':s=48000:d={seconds}",
               "-vf", f"geq=lum=128:cb='if(lt(T,{switch}),60,200)':cr={cr},format=yuv420p",
               "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-c:a", "aac", "-shortest", path)


def make_mic(path, seconds, tone):
    from constructive_media import ffmpeg

    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
               f"aevalsrc='0.5*sin(2*PI*({tone})*t)':s=48000:d={seconds}", "-c:a", "pcm_s16le", path)


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class Made(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        root = Path(cls.folder.name)
        make_camera(root / "cam1.mp4", 10, 200, 100)
        make_camera(root / "cam2.mp4", 8, 60, 3)
        make_mic(root / "lav1.wav", 12, "if(lt(t,5),880,1760)")
        make_mic(root / "lav2.wav", 9, "330")
        cls.root = root

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def render(self, body, made=None, **how):
        from constructive_media.shorts import edit

        script = self.root / "short.conv"
        script.write_text(HEAD + body, encoding="utf-8")
        return edit.render(script, self.root / "short.mp4", shoot=made or shoot(self.root), **how)

    def frame(self, video, at):
        import numpy as np

        from constructive_media import ffmpeg

        raw = ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", f"{at}", "-i", video, "-frames:v", "1",
                         "-f", "rawvideo", "-pix_fmt", "yuv444p", "-", binary=True).stdout
        found = ffmpeg.probe(video)
        return np.frombuffer(raw, dtype=np.uint8).reshape(3, found.height, found.width).astype(float)

    def pitch(self, video, at):
        import numpy as np

        from constructive_media import ffmpeg

        pcm = np.frombuffer(ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-i", video, "-ac", "1", "-ar", "16000",
                                       "-f", "f32le", "-", binary=True).stdout, dtype=np.float32)
        piece = pcm[int(at * 16000):int((at + 0.2) * 16000)]
        return np.sum(np.abs(np.diff(np.sign(piece))) > 0) / 2 / 0.2

    def test_offsets_are_applied_to_the_picture_and_the_sound(self):
        told = self.render("[cut]\nHOST[start:6, end:7.6, camera:CAM2]: one two\n")
        self.assertEqual(told["take"], "panel-01")
        self.assertEqual([(h["camera"], h["sound"], h["sound_why"]) for h in told["heard"]],
                         [("CAM2", "LAV1", "worn by HOST")])
        early, late = self.frame(told["output"], 0.4), self.frame(told["output"], 1.4)
        self.assertLess(early[2].mean(), 100)                               # CAM2's tint
        self.assertLess(early[1].mean(), 100)                               # its own 2.4 s: before its 3 s switch
        self.assertGreater(late[1].mean(), 150)                             # its own 3.4 s: after
        self.assertAlmostEqual(self.pitch(told["output"], 0.3), 1760, delta=120)   # LAV1's own 7.3 s: after its 5 s
        told = self.render("HOST[start:2.5, end:4.5]: one two\n")
        self.assertGreater(self.frame(told["output"], 0.5)[2].mean(), 150)  # the primary's tint
        self.assertAlmostEqual(self.pitch(told["output"], 0.3), 880, delta=80)     # LAV1's own 3.8 s
        self.assertAlmostEqual(self.pitch(told["output"], 1.6), 1760, delta=120)   # its own 5.1 s

    def test_a_file_of_sound_on_the_takes_timeline_with_the_lines_microphone_under_it(self):
        import numpy as np

        from constructive_media import ffmpeg

        ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                   "aevalsrc='0.5*sin(2*PI*if(lt(t,3),500,1000)*t)':s=48000:d=6", self.root / "cleaned.wav")
        # The file starts at take time 2: the line at 2.5-4.5 hears its own 0.5-2.5 s, the 500 Hz part.
        told = self.render("[sound cleaned.wav at:2 under:-12]\nHOST[start:2.5, end:4.5]: one two\n")
        self.assertEqual(told["dubbed"], [{"line": 10, "who": "HOST", "sound": "cleaned.wav", "under": -12, "at": 2.0,
                                           "own": "LAV1"}])
        self.assertIn("cleaned.wav", told["heard"][0]["sound"])
        pcm = np.frombuffer(ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", "0.5", "-t", "1", "-i", told["output"],
                                       "-ac", "1", "-ar", "48000", "-f", "f32le", "-", binary=True).stdout,
                            dtype=np.float32)
        spectrum = np.abs(np.fft.rfft(pcm * np.hanning(len(pcm))))
        bins = np.fft.rfftfreq(len(pcm), 1 / 48000)
        at = lambda hertz: float(spectrum[np.abs(bins - hertz) < 15].max())  # noqa: E731
        self.assertGreater(at(500), at(1000) * 10)          # the file, from where it was laid
        self.assertGreater(at(880), at(500) / 30)           # LAV1 (its own 3.5-5.5 s: 880 Hz) under it ...
        self.assertLess(at(880), at(500) / 2)               # ... well under

    def test_shots_are_told_in_take_time(self):
        from .test_shorts import Finder

        told = self.render("[frame follow:faces]\nHOST[start:6, end:7.6, camera:CAM2]: one two\n", finder=Finder())
        self.assertTrue(told["framed"][0]["told"].startswith("face 0:06.00-"), told["framed"])    # not 0:02, its own

    def test_a_camera_that_was_not_rolling_falls_back_and_says_so(self):
        told = self.render("GUEST[start:1, end:2, camera:CAM2]: one\n")
        self.assertGreater(self.frame(told["output"], 0.5)[2].mean(), 150)  # the primary's picture
        self.assertIn("line 9: CAM2 was not rolling at 0:01.0-0:02.0; seen through CAM1 (the primary) instead",
                      told["notes"])
        self.assertAlmostEqual(self.pitch(told["output"], 0.5), 330, delta=40)     # GUEST's own microphone

    def test_the_microphones_mixed(self):
        told = self.render("[sound mix]\nHOST[start:2, end:4]: one two\n")
        self.assertEqual(told["heard"][0]["sound"], "the microphones mixed")
        self.assertIn("LAV1", told["heard"][0]["sound_why"])
        told = self.render("[sound mix]\nHOST[start:2, end:4]: one two\n",
                           made=shoot(self.root, kept=("CAM1", "CAM2", "LAV1")))
        self.assertEqual(told["heard"][0]["sound"], "LAV1")                 # one microphone: nothing to mix
        self.assertTrue(any("fewer than two microphones" in n for n in told["notes"]), told["notes"])

    def test_two_microphones_are_evened_out(self):
        told = self.render("HOST[start:2, end:3]: one\n[cut]\nGUEST[start:3, end:4]: two\n")
        self.assertEqual([h["sound"] for h in told["heard"]], ["LAV1", "LAV2"])
        self.assertTrue(all("to even it" not in h["sound_why"] for h in told["heard"]))    # alike already

    def test_the_command_says_what_each_line_was_seen_and_heard_through(self):
        import contextlib
        import io
        from unittest import mock

        from constructive_media.cli import shorts as command
        from constructive_media.shorts import shoot as shooting

        script = self.root / "said.conv"
        script.write_text(HEAD + "HOST[start:6, end:7, camera:CAM2]: one\n", encoding="utf-8")
        out = io.StringIO()
        with mock.patch.object(shooting.Shoot, "load", classmethod(lambda cls, name: shoot(self.root))), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
            from constructive_media.cli import main

            main(["shorts", "render", str(script), str(self.root / "said.mp4")])
        self.assertIn("line 9 (HOST): seen through CAM2 (named), heard through LAV1 (worn by HOST)", out.getvalue())
        self.assertTrue(command)


if __name__ == "__main__":
    unittest.main()
