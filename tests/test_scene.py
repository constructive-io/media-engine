"""A script rendered as sound.

No model speaks or listens here: stand-ins do. Every sound is made on the
spot, and where each landed is read back from the track it was put on.
"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from constructive_media import conv
from constructive_media.speech import GivenVoices, SpeechError, Voice

from .support import (HAVE_NUMPY, DatabaseTest, Listener, Speaker, make_still, make_video,
                      needs_ffmpeg, needs_numpy, settings_in)
from .test_cli import run

if HAVE_NUMPY:
    import numpy as np

    from constructive_media.audio import line, mix, pcm, scene

VOICES = GivenVoices([Voice("ada", profile="ada-plain"), Voice("ada", "warm", profile="ada-warm"),
                      Voice("grace", profile="grace-plain")])
CAST = "@characters\nADA: { persona: ada }\nGRACE: { voice: grace }\n"
SOUNDS = ("@sounds\n"
          "DING: { file: sounds/ding.wav }\n"
          "RAIN: { file: sounds/rain.wav }\n"
          "SONG: { file: sounds/song.wav }\n"
          "TUNE: { file: sounds/tune.wav }\n")
MUDDLE = "ba ko mi ru te la no si du fe"


class Foley:
    """A stand-in for whatever makes a sound from a prompt: it writes a tone, and keeps what it was asked."""

    def __init__(self, folder, refuses=None, fails=None, writes=None):
        self.folder, self.refuses, self.fails, self.writes = Path(folder), refuses or {}, fails or {}, writes
        self.asked = []

    def cannot(self, name, spec):
        return self.refuses.get(name)

    def __call__(self, name, spec):
        self.asked.append((name, spec["prompt"]))
        if name in self.fails:
            raise RuntimeError(self.fails[name])
        target = self.folder / "made" / f"{name.lower()}.wav"
        if self.writes is not None:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(self.writes)
            return target
        return pcm.write(target, np.sin(np.arange(int(float(spec.get("duration", 1.0)) * 24_000)) * 0.1,
                                        dtype=np.float32) * 0.4, 24_000)


@needs_numpy
@needs_ffmpeg
class Rendered(unittest.TestCase):
    """A folder with a few sounds in it, a script written into it, and stand-ins to say it."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.here = Path(folder.name).resolve()
        noise = np.random.default_rng(5)
        self.sound("ding", np.sin(np.arange(24_000) * 0.2) * 0.5)                      # half a second
        self.sound("rain", noise.standard_normal(3 * 48_000) * 0.1)                    # three seconds
        self.sound("song", np.sin(np.arange(4 * 48_000) * 0.05) * 0.3)                 # four seconds
        self.sound("tune", np.sin(np.arange(4 * 48_000) * 0.08) * 0.3)
        self.speaker = Speaker()
        self.listener = Listener(self.speaker)
        self.foley = Foley(self.here)
        self.told: list[str] = []

    def sound(self, name, samples, folder="sounds"):
        return pcm.write(self.here / folder / f"{name}.wav", np.asarray(samples, dtype=np.float32), 48_000)

    def script(self, body, head=CAST + SOUNDS, name="night.conv"):
        path = self.here / name
        path.write_text(f"{head}---\n{body}\n", encoding="utf-8")
        return path

    def render(self, body=None, target="out/night.wav", **how):
        if body is not None:
            self.script(body, **{key: how.pop(key) for key in ("head",) if key in how})
        how.setdefault("voices", VOICES)
        how.setdefault("transcriber", self.listener)
        how.setdefault("prompted", self.foley)        # no test asks a model for a sound
        return scene.render(self.here / "night.conv", self.here / target, synthesizer=lambda engine: self.speaker,
                            tell=self.told.append, **how)

    def stem(self, name):
        return pcm.read(self.here / "out/night.stems" / f"{name}.wav")

    def loud(self, name, start, end):
        """How loud a track is between two times, in dB."""
        part = self.stem(name)[int(start * 48_000):int(end * 48_000)]
        return 20 * np.log10(max(float(np.sqrt((part ** 2).mean())) if len(part) else 0.0, 1e-9))

    def placed(self, report, sound):
        return [one for one in report["sound"]["sounds"] if one["sound"] == sound]


class Walking(Rendered):
    def test_lines_follow_one_another_with_a_gap_between(self):
        report = self.render("ADA: The lantern is lit.\nGRACE: I am on my way over.\n[pause 1.5]\nADA: Mind the step.",
                             stems=True, loudness=None)
        first, second, third = report["lines"]
        self.assertEqual([one["line"] for one in report["lines"]], [1, 2, 3])
        self.assertEqual([one["persona"] for one in report["lines"]], ["ada", "grace", "ada"])
        self.assertEqual([one["script_line"] for one in report["lines"]], [10, 11, 13])
        self.assertEqual(first["at"], 0.0)
        self.assertAlmostEqual(second["at"], first["seconds"] + scene.GAP, places=2)
        self.assertAlmostEqual(third["at"], second["at"] + second["seconds"] + scene.GAP + 1.5, places=2)
        self.assertEqual([one["status"] for one in report["lines"]], [line.CLEAN] * 3)
        self.assertEqual(first["text"], "The lantern is lit.")
        # Each line keeps a seed of its own, whatever happens to the others.
        self.assertEqual([one["seed"] for one in report["lines"]], [507, 514, 521])
        for one in report["lines"]:
            self.assertAlmostEqual(pcm.seconds(one["file"]), one["seconds"], places=2)
        self.assertEqual(Path(first["file"]), self.here / "out/night.lines/line_001.wav")
        # Speech where the lines are, quiet in the pause.
        self.assertGreater(self.loud("dialogue", 0.3, first["seconds"] - 0.3), -40)
        self.assertLess(self.loud("dialogue", third["at"] - 1.4, third["at"] - 0.1), -80)
        # The scene lasts to the end of the clock, the last gap and all.
        self.assertAlmostEqual(report["seconds"], third["at"] + third["seconds"] + scene.GAP, places=2)
        self.assertAlmostEqual(pcm.seconds(report["output"]), report["seconds"], places=2)
        self.assertEqual(report["speech"], {"adapters": ["stand-in"], "models": ["made-up-voice"]})
        self.assertEqual(report["listening"], {"adapter": "stand-in", "model": "made-up-ears"})
        self.assertEqual(report["needs_review"], 0)

    def test_the_report_is_written_beside_the_output(self):
        report = self.render("ADA: The lantern is lit.")
        manifest = self.here / "out/night.manifest.json"
        self.assertEqual(report["manifest"], str(manifest))
        self.assertEqual(json.loads(manifest.read_text()), json.loads(json.dumps(report)))
        self.assertEqual(report["label"], "night")
        self.assertEqual(self.render(label="first night")["label"], "first night")

    def test_a_pause_at_the_end_is_kept(self):
        report = self.render("ADA: The lantern is lit.\n[pause 2]", loudness=None)
        self.assertAlmostEqual(report["seconds"], report["lines"][0]["seconds"] + scene.GAP + 2, places=2)

    def test_the_scene_waits_only_for_a_sound_that_holds(self):
        report = self.render("[DING]\nADA: The lantern is lit.\n[DING hold]\nADA: Mind the step.", stems=True)
        first, second = report["lines"]
        early, late = self.placed(report, "DING")
        self.assertEqual((early["at"], early["track"], early["seconds"]), (0.0, "foreground", 0.5))
        self.assertEqual(first["at"], 0.0)                     # nothing waited for the first
        self.assertAlmostEqual(late["at"], first["seconds"] + scene.GAP, places=2)
        self.assertAlmostEqual(second["at"], late["at"] + 0.5, places=2)       # the second was waited for
        self.assertGreater(self.loud("foreground", late["at"], late["at"] + 0.4), -40)
        self.assertLess(self.loud("foreground", 1.0, late["at"] - 0.1), -80)

    def test_a_sound_can_be_put_at_a_time_of_its_own(self):
        report = self.render("[pause 2]\n[DING at:+1.5]\n[DING at:0.25]\n[DING at:-9]")
        self.assertEqual([one["at"] for one in self.placed(report, "DING")], [3.5, 0.25, 0.0])

    def test_a_sound_lasts_as_long_as_it_is_asked_to(self):
        report = self.render("[RAIN for:1]\n[pause 5]", stems=True)
        rain, = self.placed(report, "RAIN")
        self.assertEqual((rain["seconds"], rain["fade_out"]), (1.0, 0.3))
        self.assertLess(self.loud("foreground", 1.1, 4.0), -80)
        # A held sound that is asked to last a while is waited for that long.
        report = self.render("[RAIN for:1 hold]\nADA: The lantern is lit.")
        self.assertEqual(report["lines"][0]["at"], 1.0)

    def test_a_bed_plays_to_the_end_unless_it_is_stopped(self):
        report = self.render("[ambience RAIN]\n[music SONG]\n[pause 10]\n[ambience off]\n[pause 4]", stems=True)
        rain, = self.placed(report, "RAIN")
        song, = self.placed(report, "SONG")
        # The rain is three seconds long, loops, and goes out over the track's own fade when stopped.
        self.assertEqual((rain["at"], rain["seconds"], rain["fade_in"], rain["fade_out"]), (0.0, 11.2, 0.8, 1.2))
        self.assertGreater(self.loud("ambience", 8.0, 9.5), -50)
        self.assertLess(self.loud("ambience", 11.3, 14.0), -80)
        # Nothing stops the music, so it plays out the scene and its tail past it.
        self.assertEqual((song["seconds"], song["fade_out"]), (16.0, 3.0))
        self.assertAlmostEqual(report["seconds"], 16.0, places=2)

    def test_a_stop_can_name_the_sound_it_stops(self):
        report = self.render("[ambience RAIN]\n[ambience SONG]\n[pause 4]\n[ambience off RAIN fade-out:0.5]\n[pause 4]")
        rain, = self.placed(report, "RAIN")
        song, = self.placed(report, "SONG")
        self.assertEqual((rain["seconds"], rain["fade_out"]), (4.5, 0.5))
        self.assertEqual(song["seconds"], 8.0)

    def test_on_a_track_that_plays_one_thing_the_next_takes_over(self):
        report = self.render("[music SONG]\n[pause 5]\n[music TUNE]\n[pause 5]", stems=True)
        song, = self.placed(report, "SONG")
        tune, = self.placed(report, "TUNE")
        # The first goes out over the track's fade from where the second comes in, and the second swells in as long.
        self.assertEqual((song["seconds"], song["fade_out"]), (8.0, 3.0))
        self.assertEqual((tune["at"], tune["fade_in"]), (5.0, 3.0))
        self.assertEqual(tune["seconds"], 7.0)          # to the end of the scene and the music's tail past it

    def test_a_sound_started_partway_through_is_eased_in(self):
        report = self.render("[music SONG start:1 noloop]\n[pause 2]")
        song, = self.placed(report, "SONG")
        self.assertEqual(song["fade_in"], scene.EASED_IN)
        report = self.render("[music SONG start:1 fade-in:0.2]\n[pause 2]")
        self.assertEqual(self.placed(report, "SONG")[0]["fade_in"], 0.2)

    def test_a_fader_is_moved_while_the_scene_plays(self):
        self.render("[music SONG]\n[pause 4]\n[music vol:0.25 ramp:1]\n[pause 5]", stems=True, loudness=None)
        self.assertAlmostEqual(self.loud("music", 6.0, 8.0) - self.loud("music", 1.0, 3.0), -12.04, places=0)

    def test_a_sound_written_inside_a_line_lands_partway_through_it(self):
        report = self.render("ADA: One two three four. <sfx DING> Five six seven eight.", stems=True)
        said, = report["lines"]
        ding, = self.placed(report, "DING")
        self.assertEqual(said["text"], "One two three four. Five six seven eight.")
        self.assertAlmostEqual(ding["at"], said["seconds"] * 19 / 40, places=2)
        self.assertEqual(ding["track"], "foreground")

    def test_a_line_with_nothing_to_say_still_plays_its_sounds(self):
        report = self.render("ADA: <sfx DING> <break 1.5>\nADA: The lantern is lit.")
        self.assertEqual(len(report["lines"]), 1)
        self.assertEqual(report["lines"][0]["at"], 1.5)
        self.assertEqual(self.placed(report, "DING")[0]["at"], 0.0)

    def test_a_voice_on_a_track_of_its_own_still_pulls_the_music_down(self):
        head = CAST.replace("{ voice: grace }", "{ voice: grace, track: remote }") + SOUNDS + "@tracks\nremote: { pan: -0.4 }\n"
        report = self.render("[music SONG]\nGRACE: I am on my way over to you now.\n[pause 3]", head=head, stems=True,
                             loudness=None)
        said, = report["lines"]
        self.assertEqual(said["track"], "remote")
        self.assertEqual(sorted(report["stems"]), ["music", "remote"])
        self.assertEqual(report["sound"]["tracks"]["music"]["ducked_under"], ["remote"])
        self.assertLess(self.loud("music", 0.8, said["seconds"] - 0.3), self.loud("music", said["seconds"] + 1.5, said["seconds"] + 3) - 5)

    def test_marks_land_where_the_clock_stands(self):
        report = self.render("[slide one]\nADA: The lantern is lit.\n[slide two step:1]\nADA: Mind the step.",
                             head=CAST.replace("{ persona: ada }", '{ persona: ada, name: "Ada Field", title: "Keeper" }') + SOUNDS)
        first, second = report["lines"]
        self.assertEqual([(mark["kind"], mark["t"]) for mark in report["marks"]],
                         [("slide", 0.0), ("line", 0.0), ("slide", second["at"]), ("line", second["at"])])
        self.assertEqual(report["marks"][2]["id"], "two")
        spoken = report["marks"][1]
        self.assertEqual((spoken["speaker"], spoken["persona"], spoken["name"], spoken["title"], spoken["seconds"]),
                         ("ADA", "ada", "Ada Field", "Keeper", first["seconds"]))

    def test_a_mark_written_inside_a_line_falls_where_the_words_have_reached(self):
        report = self.render("[slide one]\nADA: One two three four. <slide one step:1> Five six seven eight.\n"
                             "ADA: <slide two> Mind the step.")
        first, second = report["lines"]
        self.assertEqual(first["text"], "One two three four. Five six seven eight.")
        marks = [(mark["kind"], mark.get("id"), mark.get("step"), mark["t"]) for mark in report["marks"]]
        self.assertEqual([mark[:3] for mark in marks], [("slide", "one", 0), ("line", None, None), ("slide", "one", 1),
                                                         ("line", None, None), ("slide", "two", 0)])
        self.assertAlmostEqual(marks[2][3], first["seconds"] * 19 / 40, places=2)
        self.assertEqual(marks[4][3], second["at"])
        self.assertEqual([mark["t"] for mark in report["marks"]], sorted(mark["t"] for mark in report["marks"]))

    def test_a_line_respelt_to_be_said_is_said_one_way_and_kept_as_it_is_shown(self):
        report = self.render("ADA: Our {CVSS|C V S S} score <slide a> fell {19x|nineteen times}.\n"
                             "ADA: Mind the step.", layers="none")
        first, second = report["lines"]
        self.assertEqual([text for text, _, _ in self.speaker.asked],
                         ["Our C V S S score fell nineteen times.", "Mind the step."])
        self.assertEqual((first["text"], first["shown"]), ("Our C V S S score fell nineteen times.",
                                                            "Our CVSS score fell 19x."))
        self.assertNotIn("shown", second)
        line = next(mark for mark in report["marks"] if mark["kind"] == "line")
        self.assertEqual(line["shown"], "Our CVSS score fell 19x.")
        # Kept as it was when only how it is shown has changed, and shown the new way.
        self.speaker.asked.clear()
        again = self.render("ADA: Our {CVSS.|C V S S} score <slide a> fell {19x|nineteen times}.\n"
                            "ADA: Mind the step.", layers="none", keep=True)
        self.assertEqual(self.speaker.asked, [])
        self.assertEqual(again["lines"][0]["shown"], "Our CVSS. score fell 19x.")

    def test_a_clip_takes_the_screen_and_the_scene_waits_for_it(self):
        make_video(self.here / "clips/boat.mp4", colours=("red",), seconds=3.0)
        head = CAST + SOUNDS + "CLIP: { file: clips/boat.mp4 }\n"
        report = self.render("ADA: The lantern is lit.\n[video CLIP start:1 for:1.5]\nADA: Mind the step.", head=head)
        first, second = report["lines"]
        mark = next(mark for mark in report["marks"] if mark["kind"] == "video")
        self.assertEqual((mark["sound"], mark["start"], mark["seconds"]), ("CLIP", 1.0, 1.5))
        self.assertEqual(mark["file"], str(self.here / "clips/boat.mp4"))
        self.assertAlmostEqual(mark["t"], first["seconds"] + scene.GAP, places=2)
        self.assertAlmostEqual(second["at"], mark["t"] + 1.5, places=2)
        # With no length asked for, it is waited for to its end.
        report = self.render("[video CLIP start:1]\nADA: Mind the step.", head=head)
        self.assertAlmostEqual(report["lines"][0]["at"], 2.0, places=1)

    def test_the_old_way_of_playing_a_file_as_music_still_plays_it(self):
        report = self.render("[music: sounds/song.wav vol:0.5]\n[pause 3]")
        song, = self.placed(report, "sounds/song.wav")
        self.assertEqual((song["track"], song["seconds"]), ("music", 5.0))


class Speaking(Rendered):
    def test_a_line_is_said_in_the_voice_for_its_emotion(self):
        report = self.render("ADA[warm]: The lantern is lit.\nADA[whisper]: Mind the step.\nGRACE: I am on my way.")
        self.assertEqual([voice.profile for _, voice, _ in self.speaker.asked], ["ada-warm", "ada-plain", "grace-plain"])
        self.assertEqual([one["emotion"] for one in report["lines"]], ["warm", "neutral", "neutral"])
        self.assertEqual(self.told[0].strip(), "ada has no whisper voice; such lines are said in another of its voices")
        self.assertIn("[001] ada/warm seed 507, 1 take, clean", self.told[1])

    def test_a_characters_effects_are_put_on_its_lines(self):
        head = CAST.replace("{ persona: ada }", "{ persona: ada, gain: -12 }") + SOUNDS
        plain = self.render("ADA: The lantern is lit.", loudness=None, stems=True)
        loud = self.loud("dialogue", 0.2, 1.5)
        quiet = self.render("ADA: The lantern is lit.", head=head, loudness=None, stems=True)
        self.assertIsNone(plain["lines"][0]["effects"])
        self.assertEqual(quiet["lines"][0]["effects"], {"gain": -12})
        self.assertAlmostEqual(self.loud("dialogue", 0.2, 1.5) - loud, -12.0, places=0)

    def test_an_echo_rings_under_the_line_that_follows(self):
        body = "ADA: The lantern is lit.\nGRACE: I am on my way over."
        plain = self.render(body, loudness=None)
        head = CAST.replace("{ persona: ada }", "{ persona: ada, delay: 0.5, delay-mix: 0.5 }") + SOUNDS
        echoed = self.render(body, head=head, loudness=None, stems=True)
        first, second = echoed["lines"]
        # The file holds the echoes; the line is as long as its words.
        self.assertGreater(first["rings"], 0.4)
        self.assertAlmostEqual(first["seconds"], plain["lines"][0]["seconds"], places=2)
        self.assertAlmostEqual(pcm.seconds(first["file"]), first["seconds"] + first["rings"], places=2)
        self.assertEqual((second["rings"], plain["lines"][0]["rings"]), (0.0, 0.0))
        # The next line comes in when the words end, with the echo still sounding.
        self.assertAlmostEqual(second["at"], plain["lines"][1]["at"], places=2)
        self.assertGreater(self.loud("dialogue", first["seconds"] + 0.05, second["at"] - 0.05), -60)
        # Said again for one speaker only, the kept line keeps its place.
        again = self.render(body, head=head, loudness=None, only=["grace"])
        self.assertTrue(again["lines"][0]["reused"])
        self.assertEqual([one["at"] for one in again["lines"]], [first["at"], second["at"]])

    def test_a_line_no_take_of_which_passes_is_kept_and_marked(self):
        self.listener.hears = lambda text, seed: MUDDLE if "step" in text else text
        head = CAST.replace("{ persona: ada }", "{ persona: ada, gain: -12 }") + SOUNDS
        report = self.render("GRACE: I am on my way over.\nADA: Mind the step by the old door.", head=head, attempts=2,
                             more_seeds=0)
        good, bad = report["lines"]
        self.assertEqual((good["status"], bad["status"]), (line.CLEAN, line.NEEDS_REVIEW))
        self.assertEqual(report["needs_review"], 1)
        self.assertEqual((bad["heard"], bad["reason"], bad["word_error"]), (MUDDLE, "garbled", 1.0))
        self.assertGreater(bad["seconds"], 1.0)             # it is in the scene all the same
        self.assertIsNone(bad["effects"])                   # and left as it was said, for whoever listens
        self.assertIn("needs a listen (garbled", self.told[-1])

    def test_what_is_worth_a_listen_in_a_line_that_passed_is_in_the_manifest(self):
        wrongs = {"lantern": "trails", "way": "pause"}
        self.speaker.wrong = lambda text, seed: next((how for word, how in wrongs.items() if word in text), None)
        report = self.render("ADA: The lantern is lit.\nGRACE: I am on my way over there now.\n"
                             "ADA: Mind the step.")
        ends, pauses, plain = report["lines"]
        # Nothing was said again, and nothing needs a listen: these are notes.
        self.assertEqual([one["status"] for one in report["lines"]], [line.CLEAN] * 3)
        self.assertEqual([one["attempts"] for one in report["lines"]], [1, 1, 1])
        self.assertEqual(report["needs_review"], 0)
        note, = ends["listen"]
        self.assertEqual(note["what"], "ending")
        self.assertAlmostEqual(note["end_db"], -40.0, delta=1.0)
        note, = pauses["listen"]
        self.assertEqual((note["what"], note["after"], note["before"]), ("pause", "my", "way"))
        self.assertAlmostEqual(note["seconds"], 0.3, delta=0.05)
        self.assertIsNone(plain["listen"])
        self.assertEqual([one["tail_db"] for one in report["lines"]], [None] * 3)
        told = "\n".join(self.told)
        self.assertIn("clean  worth a listen (it may stop early: -40 dB at its end)", told)
        self.assertRegex(told, r"worth a listen \(a pause of 0\.[23]\d seconds at 0\.4\d*, after 'my' and before 'way'\)")
        # A line kept as it was keeps its notes.
        again = self.render(keep=True)
        self.assertEqual([one["listen"] for one in again["lines"]], [one["listen"] for one in report["lines"]])

    def test_the_marks_a_line_is_listened_back_by_are_the_settings_a_render_is_given(self):
        from constructive_media.settings import Settings

        wrongs = {"lantern": "trails", "way": "pause"}
        self.speaker.wrong = lambda text, seed: next((how for word, how in wrongs.items() if word in text), None)
        body = "ADA: The lantern is lit.\nGRACE: I am on my way over there now."
        tuned = Settings.from_env({"CONSTRUCTIVE_MEDIA_HOME": str(self.here / "home"),
                                   "CONSTRUCTIVE_MEDIA_LISTEN_UNSURE_DB": "-38",
                                   "CONSTRUCTIVE_MEDIA_LISTEN_PAUSE_S": "0.5"})
        report = self.render(body, settings=tuned)
        self.assertEqual([(one["status"], one["listen"]) for one in report["lines"]], [(line.CLEAN, None)] * 2)
        # A voice that is quieter: an ending at -40 dB is a line stopped, in every take of it.
        quieter = Settings.from_env({"CONSTRUCTIVE_MEDIA_HOME": str(self.here / "home"),
                                     "CONSTRUCTIVE_MEDIA_LISTEN_STOPPED_DB": "-42"})
        report = self.render(body, settings=quieter, attempts=1, more_seeds=1)
        stopped, paused = report["lines"]
        self.assertEqual((stopped["status"], stopped["reason"]), (line.NEEDS_REVIEW, line.CUT_OFF))
        self.assertEqual([note["what"] for note in paused["listen"]], ["pause"])

    def test_a_line_cut_off_in_every_take_says_how_loud_it_ended(self):
        self.speaker.wrong = lambda text, seed: "cut" if "step" in text else None
        report = self.render("GRACE: I am on my way over.\nADA: Mind the step by the old door.", attempts=2, more_seeds=1)
        bad = report["lines"][1]
        self.assertEqual((bad["status"], bad["reason"], bad["attempts"]), (line.NEEDS_REVIEW, line.CUT_OFF, 3))
        self.assertGreater(bad["tail_db"], -36)
        self.assertIsNone(bad["listen"])

    def test_when_the_first_line_cannot_be_said_at_all_the_render_stops(self):
        self.speaker.wrong = lambda text, seed: ConnectionError("nobody is answering")
        with self.assertRaises(SpeechError) as raised:
            self.render("ADA: The lantern is lit.\nGRACE: I am on my way over.", attempts=2, more_seeds=1)
        self.assertEqual(str(raised.exception), "the first line could not be said: nobody is answering")
        self.assertEqual({text for text, _, _ in self.speaker.asked}, {"The lantern is lit."})
        self.assertFalse((self.here / "out/night.wav").exists())

    def test_a_later_line_that_cannot_be_said_is_quiet_and_marked(self):
        self.speaker.wrong = lambda text, seed: ConnectionError("gone") if "step" in text else None
        report = self.render("GRACE: I am on my way over.\nADA: Mind the step.\nGRACE: I see it.", attempts=2, more_seeds=1)
        first, second, third = report["lines"]
        self.assertEqual((second["status"], second["reason"], second["seconds"]), (line.NEEDS_REVIEW, line.ERROR, scene.QUIET))
        self.assertAlmostEqual(third["at"], second["at"] + scene.QUIET + scene.GAP, places=2)
        self.assertEqual(third["status"], line.CLEAN)

    def test_every_word_is_kept_with_when_it_was_said_as_the_script_spells_it(self):
        from constructive_media import captions

        # The layers give the voice "C V S S" and "nineteen x", and the stand-in hears what the voice was given.
        report = self.render("ADA: The lantern is lit.\nGRACE: Our CVSS score fell 19x.")
        kept = self.here / "out/night.words.json"
        self.assertEqual(report["words"], str(kept))
        words = captions.load_words(kept)
        self.assertEqual([w["text"] for w in words],
                         ["The", "lantern", "is", "lit.", "Our", "CVSS", "score", "fell", "19x."])
        self.assertEqual({(w["line"], w["speaker"]) for w in words[:4]}, {(1, "ADA")})
        self.assertEqual({(w["line"], w["speaker"]) for w in words[4:]}, {(2, "GRACE")})
        first, second = report["lines"]
        for word, said in ((words[0], first), (words[4], second)):
            self.assertEqual(word["start"], said["at"])
        for word in words:
            said = first if word["line"] == 1 else second
            self.assertGreaterEqual(word["start"], said["at"])
            self.assertLessEqual(word["end"], said["at"] + said["seconds"] + 1e-6)
        # What was heard is in the manifest, from the start of the line, so a line kept is not heard again.
        self.assertEqual([w["text"] for w in second["words"]], "Our C V S S score fell nineteen x.".split())
        self.listener.listened.clear()
        again = self.render(keep=True)
        self.assertEqual(self.listener.listened, [])
        self.assertEqual(captions.load_words(again["words"]), words)

    def test_a_line_kept_from_a_render_that_kept_no_words_is_heard_once_for_them(self):
        from constructive_media import captions

        self.render("ADA: The lantern is lit.")
        manifest = self.here / "out/night.manifest.json"
        old = json.loads(manifest.read_text())
        for one in old["lines"]:
            del one["words"]
        manifest.write_text(json.dumps(old))
        self.listener.listened.clear()
        report = self.render(keep=True)
        self.assertEqual(self.listener.listened, [str(self.here / "out/night.lines/line_001.wav")])
        self.assertEqual([w["text"] for w in captions.load_words(report["words"])], ["The", "lantern", "is", "lit."])

    def test_the_words_of_a_line_said_in_pieces_fall_where_each_piece_was_put(self):
        from constructive_media import captions

        report = self.render("ADA: The lantern is lit. <break 1> {warm: Mind the step.}")
        words = captions.load_words(report["words"])
        self.assertEqual([w["text"] for w in words], ["The", "lantern", "is", "lit.", "Mind", "the", "step."])
        # The stand-in hears each piece over its first second; the second piece starts after the first and the break.
        first = 0.6 + 0.3 * 4
        self.assertAlmostEqual(words[4]["start"], first + 1.0, delta=0.06)

    def test_only_some_lines_are_said_again(self):
        body = "ADA: The lantern is lit.\nGRACE: I am on my way over.\nADA: Mind the step."
        first = self.render(body)
        self.told.clear()
        self.speaker.asked.clear()
        again = self.render(only="grace")
        self.assertEqual([text for text, _, _ in self.speaker.asked], ["I am on my way over."])
        self.assertEqual([one.get("reused", False) for one in again["lines"]], [True, False, True])
        self.assertEqual([one["at"] for one in again["lines"]], [one["at"] for one in first["lines"]])
        self.assertEqual(again["lines"][0]["seed"], first["lines"][0]["seed"])
        self.assertEqual(again["speech"], first["speech"])
        self.assertIn("[001] ada: kept as it was", self.told[0])
        # By number, and several at once.
        self.speaker.asked.clear()
        self.render(only=[1, "3"])
        self.assertEqual([text for text, _, _ in self.speaker.asked], ["The lantern is lit.", "Mind the step."])
        # A line whose words have changed is said again whoever was asked for.
        self.speaker.asked.clear()
        self.render(body.replace("Mind the step.", "Mind the gap."), only="grace")
        self.assertEqual([text for text, _, _ in self.speaker.asked], ["I am on my way over.", "Mind the gap."])

    def test_every_line_said_before_is_kept_when_only_the_sounds_have_changed(self):
        body = "ADA: The lantern is lit.\nGRACE: I am on my way over.\nADA: Mind the step."
        first = self.render(body)
        self.speaker.asked.clear()
        # A pause is new, and no words are: nothing is said, and what follows it lands later.
        again = self.render(body.replace("GRACE:", "[pause 2]\nGRACE:"), keep=True)
        self.assertEqual(self.speaker.asked, [])
        self.assertEqual([one.get("reused", False) for one in again["lines"]], [True, True, True])
        self.assertAlmostEqual(again["lines"][1]["at"], first["lines"][1]["at"] + 2, places=2)
        self.assertEqual(again["speech"], first["speech"])
        # A line whose words have changed is said, and so is one that was never said here.
        self.render(body.replace("Mind the step.", "Mind the gap.") + "\nGRACE: I see it.", keep=True)
        self.assertEqual([text for text, _, _ in self.speaker.asked], ["Mind the gap.", "I see it."])
        # Somebody named is said again all the same.
        self.speaker.asked.clear()
        self.render(body, only="grace", keep=True)
        self.assertEqual([text for text, _, _ in self.speaker.asked], ["I am on my way over.", "Mind the step."])

    def test_keeping_what_was_never_said_says_every_line(self):
        self.render("ADA: The lantern is lit.", keep=True)
        self.assertIn("nothing was rendered here before", self.told[0])
        self.assertEqual([text for text, _, _ in self.speaker.asked], ["The lantern is lit."])

    def test_only_must_name_somebody_or_a_line(self):
        self.script("ADA: The lantern is lit.")
        for wrong in ("grace", "2", "0"):
            with self.subTest(only=wrong), self.assertRaises(SpeechError) as raised:
                self.render(only=wrong)
            self.assertIn("neither somebody who speaks in this script (ada) nor one of its 1 lines", str(raised.exception))
        self.assertEqual(self.speaker.asked, [])
        self.render(only="ada")
        self.assertIn("nothing was rendered here before", self.told[0])

    def test_a_script_with_nothing_said_needs_nothing_that_listens(self):
        report = self.render("[DING]\n[pause 1]", transcriber=None)
        self.assertEqual((report["lines"], report["listening"]), ([], None))
        self.assertEqual(report["speech"], {"adapters": [], "models": []})


class Finishing(Rendered):
    def test_the_stems_add_up_to_the_mix(self):
        report = self.render("[music SONG]\nADA: The lantern is lit.\n[DING hold]\n[pause 1]", stems=True, loudness=None)
        self.assertIsNone(report["loudness"])
        self.assertEqual(sorted(report["stems"]), ["dialogue", "foreground", "music"])
        whole = pcm.read(report["output"])
        together = sum(pcm.read(path) for path in report["stems"].values())
        self.assertEqual(whole.shape, together.shape)
        self.assertLess(float(np.abs(whole - together).max()), 1e-4)
        self.assertIsNone(self.render(loudness=None)["stems"])

    def test_the_whole_is_brought_to_one_loudness(self):
        body = "[music SONG]\nADA: The lantern under the harbour wall is lit at dusk.\nGRACE: I am on my way over to see it."
        report = self.render(body)
        self.assertEqual((report["loudness"]["asked"], report["loudness"]["true_peak"]), (-16.0, -1.5))
        # Turned up whole: nothing about its sound has changed.
        self.assertEqual(report["loudness"]["how"], "gain")
        self.assertAlmostEqual(report["loudness"]["is"], -16.0, delta=0.2)
        self.assertLessEqual(report["loudness"]["peak"], -1.5)
        loud = mix.loudness(pcm.read(report["output"]))
        self.assertEqual(pcm.rate(report["output"]), 48_000)
        quiet = self.render(loudness=-27.0)
        self.assertAlmostEqual(quiet["loudness"]["is"], -27.0, delta=0.2)
        self.assertEqual(quiet["loudness"]["was"], report["loudness"]["was"])
        self.assertAlmostEqual(loud - mix.loudness(pcm.read(quiet["output"])), 11.0, delta=0.1)

    def test_a_mix_whose_peaks_would_pass_the_ceiling_is_squeezed_to_fit(self):
        hiss = np.random.default_rng(9).standard_normal(12 * 48_000) * 0.004
        hiss[::24_000] = 0.9                                 # a click every half second, far above the rest
        mixed = self.sound("clicks", hiss, folder="mixes")
        told = scene.finish(mixed, self.here / "out/clicks.wav")
        self.assertEqual(told["how"], "dynamic")
        self.assertGreater(told["is"], told["was"] + 6)
        self.assertLess(mix.peak(pcm.read(self.here / "out/clicks.wav")), -1.0)
        self.assertEqual(pcm.rate(self.here / "out/clicks.wav"), 48_000)

    def test_a_scene_with_nothing_in_it_is_written_as_it_came(self):
        report = self.render("[pause 2]")
        self.assertIsNone(report["loudness"])
        self.assertAlmostEqual(pcm.seconds(report["output"]), 2.0, places=2)

    def test_the_kind_of_file_is_the_one_the_name_asks_for(self):
        report = self.render("ADA: The lantern is lit.", target="out/night.flac")
        self.assertEqual(Path(report["output"]).read_bytes()[:4], b"fLaC")
        self.assertTrue((self.here / "out/night.lines/line_001.wav").is_file())

    def test_a_kind_of_file_that_cannot_be_written_is_found_out_first(self):
        self.script("ADA: The lantern is lit.")
        for target, said in (("out/night", "does not say what kind of file"),
                             ("out/night.nosuchkind", "cannot write .nosuchkind files")):
            with self.subTest(target=target), self.assertRaises(SpeechError) as raised:
                self.render(target=target)
            self.assertIn(said, str(raised.exception))
        self.assertEqual(self.speaker.asked, [])


class Checking(Rendered):
    def problems(self, body, head=CAST + SOUNDS, **how):
        self.script(body, head=head)
        with self.assertRaises(conv.ConvError) as raised:
            self.render(**how)
        self.assertEqual(self.speaker.asked, [])        # nothing is said for a script that cannot be rendered
        return raised.exception.problems

    def test_everything_missing_is_reported_at_once_by_line(self):
        head = CAST + "BORIS: { persona: boris }\n" + SOUNDS + 'BELL: { file: sounds/bell.wav }\nWIND: { prompt: "wind over water" }\n'
        self.foley.refuses = {"WIND": "there is no model on this boat"}
        found = self.problems("[BELL]\nADA: The lantern is lit. <sfx WIND>\n[BELL]\nBORIS: Is it.\nBORIS: It is.", head=head)
        self.assertEqual([one["line"] for one in found], [13, 14, 16])
        self.assertEqual(found[0]["text"], "[BELL]")
        self.assertIn("`BELL` plays `sounds/bell.wav`, and there is no such file.", found[0]["message"])
        self.assertIn(f"Looked in: {self.here}", found[0]["message"])
        self.assertIn("`WIND` is made from a prompt, and cannot be made here: there is no model on this boat\n"
                      "Give it a `file:`, or render without such sounds", found[1]["message"])
        self.assertEqual(found[2]["message"],
                         "`BORIS` speaks as `boris`, and `boris` has no voice.\nVoices: ada, grace")

    def test_a_voice_that_is_nearly_named_is_pointed_at(self):
        found = self.problems("ADA: The lantern is lit.", head=CAST.replace("persona: ada", "persona: adda") + SOUNDS)
        self.assertIn("`adda` has no voice. Did you mean `ada`?", found[0]["message"])
        found = self.problems("HARBOURMASTER: Who goes there.")
        self.assertIn("`HARBOURMASTER` is not under @characters, so its persona is its name in small letters.",
                      found[0]["message"])

    def test_a_file_must_hold_what_its_track_plays(self):
        make_still(self.here / "sounds/card.png")
        (self.here / "sounds/notes.wav").write_text("not a sound at all")
        make_video(self.here / "clips/silent.mp4", seconds=1.0)
        head = (CAST + SOUNDS + "CARD: { file: sounds/card.png }\nNOTES: { file: sounds/notes.wav }\n"
                "CLIP: { file: clips/silent.mp4 }\n")
        found = self.problems("[CARD]\n[NOTES]\n[video SONG]\n[video CLIP]", head=head)
        self.assertEqual([one["message"] for one in found], [
            "`CARD` plays `sounds/card.png`, which has no sound in it",
            "`NOTES` plays `sounds/notes.wav`, which holds nothing that can be played",
            "`[video SONG]` needs a file with a picture, and `sounds/song.wav` has only sound",
        ])

    def test_sounds_made_from_a_prompt_can_be_left_out(self):
        head = CAST + SOUNDS + 'WIND: { prompt: "wind over water" }\n'
        self.script("[WIND]\nADA: The lantern is lit. <sfx WIND>\n[DING]", head=head)
        report = self.render(without_generated=True)
        self.assertEqual(report["sound"]["left_out"], ["WIND"])
        self.assertEqual([one["sound"] for one in report["sound"]["sounds"]], ["DING"])
        self.assertEqual((self.foley.asked, report["sound"]["from_prompts"]), ([], {}))

    def test_a_sound_made_from_a_prompt_is_made_once_and_played_like_any_other(self):
        head = CAST + SOUNDS + 'WIND: { prompt: "wind over water", duration: 2 }\nGULL: { prompt: "one gull" }\n'
        self.script("[WIND]\nADA: The lantern is lit. <sfx WIND>\n[DING]", head=head)
        report = self.render()
        made = self.here / "made" / "wind.wav"
        # Played twice and made once; a sound that is declared and never played is not made at all.
        self.assertEqual(self.foley.asked, [("WIND", "wind over water")])
        self.assertEqual(report["sound"]["from_prompts"], {"WIND": str(made)})
        self.assertEqual(report["sound"]["left_out"], [])
        self.assertEqual([one["seconds"] for one in self.placed(report, "WIND")], [2.0, 2.0])
        self.assertEqual([one["sound"] for one in report["sound"]["sounds"]], ["WIND", "WIND", "DING"])

    def test_a_sound_is_made_from_its_prompt_only_when_nothing_else_is_wrong(self):
        head = CAST + "BORIS: { persona: boris }\n" + SOUNDS + 'WIND: { prompt: "wind over water" }\n'
        found = self.problems("[WIND]\nBORIS: Is it.", head=head)
        self.assertEqual(len(found), 1)
        self.assertIn("`boris` has no voice", found[0]["message"])
        self.assertEqual(self.foley.asked, [])

    def test_a_sound_that_cannot_be_made_from_its_prompt_is_a_problem_by_line(self):
        head = CAST + SOUNDS + 'WIND: { prompt: "wind over water" }\nGULL: { prompt: "one gull" }\n'
        self.foley.fails = {"WIND": "the made-up model fell over"}
        self.foley.writes = "not a sound at all"
        found = self.problems("ADA: The lantern is lit.\n[WIND]\n[GULL]\n[WIND]", head=head)
        self.assertEqual([(one["line"], one["message"]) for one in found], [
            (13, "`WIND` could not be made from its prompt: the made-up model fell over"),
            (14, f"`GULL` was made from its prompt as `{self.here / 'made' / 'gull.wav'}`, which has no sound in it"),
        ])

    def test_with_nothing_to_make_a_sound_from_its_prompt_it_is_a_problem(self):
        head = CAST + SOUNDS + 'WIND: { prompt: "wind over water" }\n'
        script = self.script("[WIND]", head=head)
        with self.assertRaises(conv.ConvError) as raised:
            scene.ready(conv.load(script), voices=VOICES, among=[self.here])
        self.assertIn("`WIND` is made from a prompt, and nothing was given to make it with.\nGive it a `file:`",
                      raised.exception.problems[0]["message"])

    def test_sound_files_are_looked_for_in_the_folders_given_first(self):
        self.sound("ding", np.zeros(48_000) + 0.2, folder="library/sounds")       # a second long, where the other is half
        self.script("[DING]\n[pause 2]")
        report = self.render(sounds=[self.here / "library"])
        self.assertEqual(self.placed(report, "DING")[0]["seconds"], 1.0)
        self.assertEqual(scene.folders(self.here / "night.conv", [self.here / "library"])[:2],
                         [self.here / "library", self.here])
        self.assertEqual(scene.find(str(self.here / "sounds/ding.wav"), []), self.here / "sounds/ding.wav")
        self.assertIsNone(scene.find(str(self.here / "sounds/none.wav"), [self.here]))

    def test_a_script_that_is_wrong_in_itself_is_reported_as_ever(self):
        self.script("[NOSUCH]")
        with self.assertRaises(conv.ConvError):
            self.render()


class Layered(Rendered):
    """Lines said through layers: the voice is given one thing and the script keeps another."""

    def asked(self):
        return [text for text, _, _ in self.speaker.asked]

    def test_a_line_is_said_through_the_default_layers_and_keeps_its_words(self):
        report = self.render("ADA: In 2020 we moved to FAQ.\nGRACE: I am on my way over.")
        self.assertEqual(self.asked(), ["In twenty twenty we moved to F A Q.", "I am on my way over."])
        first, second = report["lines"]
        self.assertEqual(report["layers"], ["numbers", "web", "acronyms"])
        self.assertEqual(first["text"], "In 2020 we moved to FAQ.")
        self.assertEqual(first["spoken"], "In twenty twenty we moved to F A Q.")
        self.assertEqual(first["said_as"], "In twenty twenty we moved to F A Q.")
        self.assertIsNone(second["spoken"])
        self.assertEqual(first["status"], line.CLEAN)
        # What is heard is compared with what was given.
        self.listener.hears = lambda text, seed: "In 2020 we moved to FAQ."
        self.speaker.asked.clear()
        again = self.render("ADA: In 2020 we moved to FAQ.")
        self.assertEqual((again["lines"][0]["status"], again["lines"][0]["word_error"]), (line.CLEAN, 0.0))

    def test_no_layers_says_the_line_as_it_is_written(self):
        report = self.render("ADA: In 2020 we moved to FAQ.", layers="none")
        self.assertEqual(self.asked(), ["In 2020 we moved to FAQ."])
        self.assertEqual(report["layers"], [])
        self.assertIsNone(report["lines"][0]["spoken"])

    def test_a_line_whose_only_change_is_how_it_is_said_is_said_again(self):
        body = "ADA: Um, the lantern is lit.\nGRACE: I am on my way over."
        self.render(body)
        self.speaker.asked.clear()
        again = self.render(keep=True, layers="default,fillers")
        self.assertEqual(self.asked(), ["The lantern is lit."])
        self.assertEqual([one.get("reused", False) for one in again["lines"]], [False, True])
        self.assertIn("[001] ada: said again, being said differently", self.told[-4] + self.told[-3] + self.told[-2])
        # And with --only for somebody else, the same.
        self.speaker.asked.clear()
        self.render(only="grace", layers="default")
        self.assertEqual(self.asked(), ["Um, the lantern is lit.", "I am on my way over."])

    def test_a_new_break_a_seed_or_an_emotion_says_a_line_again(self):
        self.render("ADA: The lantern is lit. Mind the step.\nGRACE: I am on my way over.")
        for changed, said in [
            ("ADA: The lantern is lit. <break 0.5> Mind the step.", ["The lantern is lit.", "Mind the step."]),
            ("ADA: The lantern is lit. <break 1> Mind the step.", ["The lantern is lit.", "Mind the step."]),
            ("ADA[seed:9]: The lantern is lit. <break 1> Mind the step.", ["The lantern is lit.", "Mind the step."]),
            ("ADA[warm, seed:9]: The lantern is lit. <break 1> Mind the step.",
             ["The lantern is lit.", "Mind the step."]),
            ("ADA[warm, seed:9]: The lantern is lit. <break 1> Mind the step.", []),
        ]:
            with self.subTest(changed=changed):
                self.speaker.asked.clear()
                self.render(changed + "\nGRACE: I am on my way over.", keep=True)
                self.assertEqual(self.asked(), said)

    def test_a_render_from_before_layers_keeps_a_line_the_layers_leave_alone(self):
        body = "ADA: In 2020 we moved to FAQ.\nGRACE: I am on my way over."
        self.render(body, layers="none")
        manifest = self.here / "out/night.manifest.json"
        written = json.loads(manifest.read_text())
        for one in written["lines"]:
            del one["said_as"], one["asked"]
        manifest.write_text(json.dumps(written))
        self.speaker.asked.clear()
        again = self.render(keep=True)
        self.assertEqual(self.asked(), ["In twenty twenty we moved to F A Q."])
        self.assertEqual([one.get("reused", False) for one in again["lines"]], [False, True])

    def test_a_word_list_beside_the_script_is_read_from_there(self):
        (self.here / "words.json").write_text(json.dumps({"heard": {"Lumen": ["loo men"]}}))
        report = self.render("ADA: The loo men lantern is lit.", layers="default,words.json")
        self.assertEqual(self.asked(), ["The Lumen lantern is lit."])
        self.assertEqual(report["layers"], ["words.json", "numbers", "web", "acronyms"])


@needs_numpy
@needs_ffmpeg
class Paced(Rendered):
    """Lines of ten words each, so the stand-in says each in the same time and a speed is all that tells them apart."""

    ONE = "The lantern under the harbour wall is lit at dusk."
    TWO = "Nobody on the quay saw who had lit it tonight."
    HEAD = "@characters\nADA: { persona: ada, speed: 0.8 }\nGRACE: { voice: grace }\n"

    def asked(self):
        return [text for text, _, _ in self.speaker.asked]

    def seconds(self, report):
        return [one["seconds"] for one in report["lines"]]

    def test_the_nearest_speed_wins_a_line_s_then_its_character_s_then_the_render_s(self):
        body = f"GRACE: {self.ONE}\nADA: {self.ONE}\nADA[speed:1]: {self.ONE}\nGRACE[speed:1.25]: {self.ONE}"
        report = self.render(body, head=self.HEAD, loudness=None)
        own = self.seconds(report)[0]
        for seconds, speed in zip(self.seconds(report), (1, 0.8, 1, 1.25)):
            self.assertAlmostEqual(seconds, own / speed, delta=0.08)
        self.assertEqual([one["asked"].get("speed") for one in report["lines"]], [None, 0.8, None, 1.25])
        self.assertEqual([one["status"] for one in report["lines"]], [line.CLEAN] * 4)
        self.assertEqual((report["speed"], report["sentences"]), (1.0, None))
        # The render's own speed is for whoever asks for none: a line or a character that asks is left alone.
        slowed = self.render(target="out/slow.wav", speed=0.9, loudness=None)
        for seconds, speed in zip(self.seconds(slowed), (0.9, 0.8, 1, 1.25)):
            self.assertAlmostEqual(seconds, own / speed, delta=0.08)
        self.assertEqual([one["asked"].get("speed") for one in slowed["lines"]], [0.9, 0.8, None, 1.25])
        self.assertEqual(slowed["speed"], 0.9)

    def test_a_few_words_have_a_speed_of_their_own(self):
        plain = self.render(f"GRACE: {self.ONE} {self.TWO}", loudness=None)
        slow = self.render(f"GRACE: {self.ONE} {{speed:0.5: {self.TWO}}}", target="out/slow.wav", loudness=None)
        self.assertEqual(self.asked()[-2:], [self.ONE, self.TWO])
        self.assertGreater(self.seconds(slow)[0], self.seconds(plain)[0] + 2.0)
        # Half its words at half the speed: three halves of the time, so two thirds of the speed taken together.
        self.assertEqual((plain["lines"][0].get("speed"), slow["lines"][0]["speed"]), (None, round(2 / 3, 3)))
        self.assertIsNone(slow["lines"][0]["piece_effects"])

    def test_a_changed_speed_says_a_line_again_and_the_same_speed_keeps_it(self):
        body = f"ADA: {self.ONE}\nGRACE: {self.TWO}"
        first = self.render(body)
        for head, how, said in [
            (CAST, {}, []),                                                     # nothing asked, as before
            (self.HEAD, {}, [self.ONE]),                                        # her character's
            (self.HEAD, {}, []),
            (self.HEAD, {"speed": 0.9}, [self.TWO]),                            # the render's, for who asks for none
            (self.HEAD, {"speed": 0.9}, []),
            (self.HEAD.replace("0.8", "0.85"), {"speed": 0.9}, [self.ONE]),
            (CAST, {}, [self.ONE, self.TWO]),                                   # and back to the voice's own pace
        ]:
            with self.subTest(head=head, how=how):
                self.speaker.asked.clear()
                again = self.render(body, head=head, keep=True, **how)
                self.assertEqual(self.asked(), said)
        self.assertEqual(self.seconds(again), self.seconds(first))
        # A speed on the line, and on a few of its words.
        for changed, said in [(f"ADA[speed:1.1]: {self.ONE}", [self.ONE]), (f"ADA[speed:1.1]: {self.ONE}", []),
                              (f"ADA[speed:1.1]: The lantern {{speed:0.9: under the harbour wall}} is lit at dusk.",
                               ["The lantern", "under the harbour wall", "is lit at dusk."]),
                              (f"ADA[speed:1]: {self.ONE}", [self.ONE]), (f"ADA: {self.ONE}", [])]:
            with self.subTest(changed=changed):
                self.speaker.asked.clear()
                self.render(f"{changed}\nGRACE: {self.TWO}", keep=True)
                self.assertEqual(self.asked(), said)

    def test_a_render_from_before_there_was_a_speed_keeps_its_lines(self):
        body = f"ADA: {self.ONE}\nGRACE: {self.TWO}"
        self.render(body)
        manifest = self.here / "out/night.manifest.json"
        written = json.loads(manifest.read_text())
        for one in written["lines"]:
            del one["wpm"]
        for key in ("speed", "sentences", "pace"):
            del written[key]
        manifest.write_text(json.dumps(written))
        self.speaker.asked.clear()
        again = self.render(keep=True)
        self.assertEqual(self.asked(), [])
        self.assertTrue(all(one["reused"] and one["wpm"] for one in again["lines"]))

    def test_a_long_line_is_said_in_sentences_only_when_that_is_asked_for(self):
        body = f"ADA: {self.ONE} {self.TWO} {self.ONE}\nGRACE: {self.TWO}"
        whole = self.render(body)
        self.assertEqual(self.asked(), [f"{self.ONE} {self.TWO} {self.ONE}", self.TWO])
        self.speaker.asked.clear()
        cut = self.render(keep=True, sentences=12)
        # Only the line that is cut is said again.
        self.assertEqual(self.asked(), [self.ONE, self.TWO, self.ONE])
        self.assertEqual([one["asked"].get("sentences") for one in cut["lines"]], [12, None])
        self.assertEqual((cut["sentences"], cut["lines"][0]["text"]), (12, whole["lines"][0]["text"]))
        self.assertEqual(cut["lines"][0]["status"], line.CLEAN)
        self.assertEqual([word["text"] for word in json.loads(Path(cut["words"]).read_text())["words"]
                          if word["line"] == 1], f"{self.ONE} {self.TWO} {self.ONE}".split())
        self.speaker.asked.clear()
        self.render(keep=True, sentences=12)
        self.assertEqual(self.asked(), [])
        self.render(keep=True, sentences=25)                # gathered otherwise: other pieces
        self.assertEqual(self.asked(), [f"{self.ONE} {self.TWO}", self.ONE])
        with self.assertRaisesRegex(SpeechError, "sentences are gathered to a number of words"):
            self.render(sentences=0)
        with self.assertRaisesRegex(SpeechError, "a speed is a number from 0.5 to 2"):
            self.render(speed=4)

    def test_the_manifest_says_how_fast_each_line_came_out_and_which_are_far_from_the_rest(self):
        body = "\n".join([f"ADA: {self.ONE}", f"GRACE: {self.TWO}", f"ADA[speed:0.6]: {self.ONE}",
                          f"GRACE: {self.ONE} <break 2> {self.TWO}", "ADA: Mind the step."])
        report = self.render(body, loudness=None)
        paces = [one["wpm"] for one in report["lines"]]
        # The stand-in says ten words in 3.6 seconds, the quiet at its end among them.
        self.assertAlmostEqual(paces[0], 10 * 60 / 3.6, delta=20)
        self.assertAlmostEqual(paces[1], paces[0], delta=8)
        self.assertAlmostEqual(paces[2], paces[0] * 0.6, delta=8)
        # A break written in a line is not part of its pace.
        self.assertAlmostEqual(paces[3], paces[0], delta=12)
        self.assertEqual(report["pace"]["median"], round(sorted(paces[:4])[1] / 2 + sorted(paces[:4])[2] / 2))
        # The line asked to be slower is slower, and is not far from the rest for that.
        self.assertEqual(report["pace"]["far"], [])
        self.assertEqual([one.get("speed") for one in report["lines"]], [None, None, 0.6, None, None])
        written = json.loads((self.here / "out/night.manifest.json").read_text())
        self.assertEqual((written["pace"], [one["wpm"] for one in written["lines"]]), (report["pace"], paces))


class Recording(DatabaseTest, Rendered):
    def setUp(self):
        DatabaseTest.setUp(self)
        Rendered.setUp(self)
        from constructive_media import speech

        speech.keep(Voice("Ada", engine="stand-in", profile="ada-plain"), new=True)
        speech.keep(Voice("Grace", engine="stand-in", profile="grace-plain"), new=True)

    def rows(self, sql, *params):
        return [tuple(row) for row in self.query(sql, params)]

    def test_a_render_is_written_down_with_its_lines_and_what_to_listen_to(self):
        self.listener.hears = lambda text, seed: MUDDLE if "step" in text else text
        report = self.render("GRACE[warm]: I am on my way over.\nADA[ghostly]: Mind the step by the old door.",
                             voices=None, attempts=2, more_seeds=0, label="first night")
        render_id = scene.record(report)
        self.assertEqual(self.rows("SELECT label, script_path, output_path, engine_tts, engine_stt, gap_seconds::float, "
                                   "params->>'needs_review', params->'lines'->1->>'status' "
                                   "FROM media_audio.renders WHERE id = %s", render_id),
                         [("first night", str(self.here / "night.conv"), str(self.here / "out/night.wav"), "stand-in",
                           "stand-in", 0.45, "1", "needs_review")])
        chunks = self.rows("SELECT c.line_no, p.slug, c.emotion, c.text, c.audio_path, c.seconds::float "
                           "FROM media_audio.render_chunks c JOIN media.personas p ON p.id = c.persona_id "
                           "WHERE c.render_id = %s ORDER BY c.line_no", render_id)
        self.assertEqual([row[:4] for row in chunks], [(1, "grace", "neutral", "I am on my way over."),
                                                       (2, "ada", "neutral", "Mind the step by the old door.")])
        self.assertEqual(chunks[0][4:], (report["lines"][0]["file"], report["lines"][0]["seconds"]))
        self.assertEqual(self.rows("SELECT render_label, line_no, intended_text, spoken_text, heard_text, "
                                   "word_error::float, attempts, audio_path, verdict "
                                   "FROM media_audio.review_queue WHERE render_id = %s", render_id),
                         [("first night", 2, "Mind the step by the old door.", "Mind the step by the old door.", MUDDLE,
                           1.0, 2, report["lines"][1]["file"], None)])

    def test_rendered_again_it_takes_the_place_of_what_was_there(self):
        self.listener.hears = lambda text, seed: MUDDLE if "step" in text or "way" in text else text
        report = self.render("GRACE: I am on my way over.\nADA: Mind the step by the old door.", voices=None,
                             attempts=1, more_seeds=0)
        render_id = scene.record(report)
        self.query("UPDATE media_audio.review_queue SET verdict = 'accept', reviewed_at = now() "
                   "WHERE render_id = %s AND line_no = 1 RETURNING id", (render_id,))
        self.listener.hears = lambda text, seed: MUDDLE if "way" in text else text
        again = self.render("GRACE: I am on my way over.\nADA: Mind the step by the old door.\nADA: There.", voices=None,
                            attempts=1, more_seeds=0)
        self.assertEqual(scene.record(again), render_id)
        self.assertEqual(self.rows("SELECT count(*) FROM media_audio.renders"), [(1,)])
        self.assertEqual(self.rows("SELECT count(*) FROM media_audio.render_chunks WHERE render_id = %s", render_id), [(3,)])
        # The line somebody judged keeps its judgement beside the new take; the one that now passes is gone.
        self.assertEqual(self.rows("SELECT line_no, verdict FROM media_audio.review_queue WHERE render_id = %s "
                                   "ORDER BY created_at, verdict NULLS LAST", render_id), [(1, "accept"), (1, None)])

    def test_a_prompted_sound_is_a_request_like_any_other_made_of_a_model(self):
        from constructive_media import generate

        class Bellfounder:
            """A stand-in for a model that makes sounds."""

            name, model = "made-up", "made-up-bells-1"

            def __init__(self):
                self.asked = []

            def check(self, request):
                if request.seconds and request.seconds > 60:
                    raise generate.GenerateError("a made-up bell does not ring that long")

            def make(self, request, target):
                self.asked.append(request)
                return pcm.write(Path(target), np.sin(np.arange(24_000) * 0.2, dtype=np.float32) * 0.4, 24_000)

        class Later(Bellfounder):
            def submit(self, request):
                return "job-1"

        founder, settings = Bellfounder(), settings_in(self.here / "home")
        with mock.patch.object(generate, "maker_for", lambda medium, name=None, settings=None: founder):
            prompted = scene.Prompted(settings, self.told.append)
            bell = {"prompt": "a made-up bell across still water", "duration": 1, "seed": 4}
            self.assertEqual(prompted.cannot("BELL", dict(bell, duration=90)), "a made-up bell does not ring that long")
            self.assertIsNone(prompted.cannot("BELL", bell))
            made = prompted("BELL", bell)
            self.assertEqual((made.parent, made.suffix), (settings.work_dir / "generated", ".wav"))
            self.assertEqual(self.told, ["  BELL: being made from its prompt"])
            # The same words again are the same file, and nothing is made or said.
            self.assertEqual((prompted("BELL", dict(bell)), len(founder.asked), len(self.told)), (made, 1, 1))
            self.assertEqual((founder.asked[0].medium, founder.asked[0].seconds, founder.asked[0].seed), ("audio", 1.0, 4))
            self.assertEqual(self.rows("SELECT medium, status, backend FROM media_video.generations"),
                             [("audio", "succeeded", "made-up")])
            # And a whole script: the sound is made, kept as a file, and played.
            self.script("[BELL]\nADA: The lantern is lit.", head=CAST + SOUNDS + f"BELL: {json.dumps(bell)}\n")
            report = self.render(prompted=prompted)
            self.assertEqual(report["sound"]["from_prompts"], {"BELL": str(made)})
        with mock.patch.object(generate, "maker_for", lambda medium, name=None, settings=None: Later()):
            with self.assertRaisesRegex(generate.GenerateError, "has not made it yet; `media collect` brings it in"):
                scene.Prompted(settings)("GULL", {"prompt": "one made-up gull"})

    def test_nobody_who_makes_sounds_is_said_before_a_word_is_spoken(self):
        from constructive_media import adapters, generate

        def nobody(medium, name=None, settings=None):
            raise adapters.AdapterError("no 'audio' adapter is installed.")

        with mock.patch.object(generate, "maker_for", nobody):
            self.assertEqual(scene.Prompted().cannot("WIND", {"prompt": "wind"}), "no 'audio' adapter is installed.")

    def test_music_is_asked_of_the_music_slot_and_every_other_sound_of_the_audio_slot(self):
        from constructive_media import generate

        asked = []

        class Maker:
            def __init__(self, kind):
                self.kind = kind

            def check(self, request):
                asked.append((self.kind, request.medium, request.prompt))

        with mock.patch.object(generate, "maker_for", lambda kind, name=None, settings=None: Maker(kind)):
            prompted = scene.Prompted()
            self.assertIsNone(prompted.cannot("BED", {"prompt": "a made-up waltz", "track": "music"}))
            self.assertIsNone(prompted.cannot("WIND", {"prompt": "wind", "track": "ambience"}))
            self.assertIsNone(prompted.cannot("GULL", {"prompt": "one gull"}))
        # Music is a sound all the same: the request is for audio, only the maker is another.
        self.assertEqual(asked, [("music", "audio", "a made-up waltz"), ("audio", "audio", "wind"),
                                 ("audio", "audio", "one gull")])

    def test_the_command_says_a_script_and_writes_it_down(self):
        self.listener.hears = lambda text, seed: MUDDLE if "step" in text else text
        self.speaker.wrong = lambda text, seed: "pause" if "way" in text else None
        script = self.script("[DING]\nGRACE: I am on my way over.\nADA: Mind the step by the old door.",
                             head=CAST + SOUNDS + 'WIND: { prompt: "wind over water" }\n')
        target = self.here / "out/night.flac"
        with mock.patch.object(scene, "speech_adapter", lambda engine, settings=None: self.speaker), \
                mock.patch.object(scene, "transcription_adapter", lambda settings=None: self.listener):
            status, out, err = run("say", str(script), str(target), "--stems", "--attempts", "1", "--label", "harbour")
            self.assertEqual((status, err), (0, ""))
            self.assertIn("[001] grace/neutral seed 507, 1 take, clean", out)
            self.assertIn(f"2 lines, {pcm.seconds(target):.1f} seconds: {target}", out)
            self.assertIn("1 need a listen: 2", out)
            self.assertIn("1 passed, worth a listen for an ending or a pause: 1", out)
            self.assertTrue((self.here / "out/night.stems/dialogue.wav").is_file())
            self.assertEqual(self.rows("SELECT engine_tts FROM media_audio.renders WHERE label = 'harbour'"), [("stand-in",)])
            # Only one of them again, as loud as it comes, with the gap wider.
            self.speaker.asked.clear()
            status, out, _ = run("say", str(script), str(target), "--only", "ada", "--as-mixed", "--gap", "1",
                                 "--label", "harbour")
            self.assertEqual(status, 0)
            self.assertIn("[001] grace: kept as it was", out)
            self.assertTrue(all(voice.persona == "ada" for _, voice, _ in self.speaker.asked))
            self.assertEqual(self.rows("SELECT gap_seconds::float, params->>'loudness' FROM media_audio.renders "
                                       "WHERE label = 'harbour'"), [(1.0, None)])
            # Slower, and a few sentences at a time: what was asked for is in the manifest, and the line asking is said.
            self.speaker.asked.clear()
            status, out, _ = run("say", str(script), str(target), "--keep", "--speed", "0.9", "--sentences",
                                 "--attempts", "1", "--label", "harbour")
            self.assertEqual(status, 0)
            written = json.loads((self.here / "out/night.manifest.json").read_text())
            self.assertEqual((written["speed"], written["sentences"]), (0.9, 25))
            self.assertEqual([one["asked"].get("speed") for one in written["lines"]], [0.9, 0.9])
            self.assertEqual(len(self.speaker.asked), 2)

    def test_the_command_reports_what_a_script_lacks(self):
        script = self.script("[WIND]\nBORIS: Is it.", head=CAST + 'BORIS: { persona: boris }\n@sounds\nWIND: { prompt: "wind" }\n')
        refusing = lambda settings=None, tell=None: Foley(self.here, refuses={"WIND": "nothing here makes sounds"})
        with mock.patch.object(scene, "Prompted", refusing):
            status, out, err = run("say", str(script), str(self.here / "out/night.flac"))
        self.assertEqual(status, 1)
        self.assertIn("2 problems", err)
        self.assertIn("`WIND` is made from a prompt, and cannot be made here: nothing here makes sounds", err)
        self.assertIn("`boris` has no voice", err)
        self.assertIn("--without-generated", err)
        status, out, _ = run("say", str(script), str(self.here / "out/night.flac"), "--without-generated")
        self.assertEqual(status, 1)


class Commands(unittest.TestCase):
    def test_what_cannot_be_asked_for_is_said_before_anything_is_done(self):
        status, _, err = run("say", "no-such-script.conv", "out.flac")
        self.assertEqual((status, err), (2, "media: no-such-script.conv: no such file\n"))
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "night.conv"
            script.write_text("---\n[pause 1]\n")
            status, _, err = run("say", str(script), "out.flac", "--loudness", "-20", "--as-mixed")
        self.assertEqual((status, err), (2, "media: --loudness and --as-mixed cannot both be given\n"))
        for speed in ("0.4", "3"):
            status, _, err = run("say", "no-such-script.conv", "out.flac", "--speed", speed)
            self.assertEqual((status, err), (2, "media: --speed is from 0.5 to 2, where 1 is the voice's own pace "
                                                f"and 0.9 a tenth slower; it is {speed}\n"))
        for words in ("-3", "0"):
            status, _, err = run("say", "no-such-script.conv", "out.flac", "--sentences", words)
            self.assertEqual((status, err), (2, "media: --sentences is how many words a piece is gathered to, 1 or "
                                                f"more; it is {words}\n"))
        status, _, err = run("say", "--voice", "ada", "The lantern is lit.", "out.flac", "--sentences")
        self.assertEqual((status, err), (2, "media: --sentences is for a script; --voice says the words it is "
                                            "given\n"))


if __name__ == "__main__":
    unittest.main()
