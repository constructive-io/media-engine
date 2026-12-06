"""A voice, from a recording to a line.

The recordings are written here, of made-up talk that says nothing. No model
speaks or listens: a stand-in writes the takes and another says what it heard.
"""

import base64
import tempfile
import unittest
from pathlib import Path

from constructive_media.settings import Settings
from constructive_media.speech import GivenVoices, SpeechError, Voice
from constructive_media.speech.http import SpeechServer, filled
from constructive_media.transcription import Segment

from .support import HAVE_FFMPEG, HAVE_NUMPY, Listener, Speaker, make_tone, needs_ffmpeg, needs_numpy, syllables
from .test_cli import run
from .test_text import Served

if HAVE_NUMPY:
    import numpy as np

    from constructive_media.audio import check, pcm, voice

SAID = "The tide tables are kept in the drawer under the lamp."
ADA = Voice("ada", profile="ada-plain")


class Heard:
    """A stand-in for a speech-to-text model that hears the same thing in everything."""

    def __init__(self, text):
        self.text, self.listened = text, []

    def transcribe(self, audio, *, language="en", prompt=None):
        self.listened.append(Path(audio))
        return [Segment(0.0, 1.0, self.text)]


class FilledTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.clip = Path(folder.name) / "ada.flac"
        self.clip.write_bytes(b"not really sound")
        self.ada = Voice("ada", "warm", profile="ada-plain", reference_audio=str(self.clip), reference_text=SAID)

    def test_what_a_value_names_of_the_voice_is_put_in(self):
        asked = {"ref_audio": "{reference:base64}", "ref_path": "{reference}", "ref_text": "{said}",
                 "who": "{persona} when {emotion}", "speed": 1.1, "seed": None, "plain": "as it is"}
        self.assertEqual(filled(asked, self.ada), {
            "ref_audio": base64.b64encode(b"not really sound").decode(), "ref_path": str(self.clip.resolve()),
            "ref_text": SAID, "who": "ada when warm", "speed": 1.1, "seed": None, "plain": "as it is"})

    def test_it_is_put_in_however_deep_it_is(self):
        asked = {"voice": {"clips": [{"audio": "{reference}", "text": "{said}"}], "id": None}}
        self.assertEqual(filled(asked, self.ada),
                         {"voice": {"clips": [{"audio": str(self.clip.resolve()), "text": SAID}], "id": None}})

    def test_what_names_something_the_voice_lacks_is_left_out(self):
        asked = {"ref_audio": "{reference:base64}", "ref_text": "{said}", "who": "{persona}", "clips": ["{reference}"]}
        self.assertEqual(filled(asked, ADA), {"who": "ada", "clips": []})

    def test_braces_that_name_nothing_are_left_alone(self):
        self.assertEqual(filled({"prompt": "say {this} as {written}"}, ADA), {"prompt": "say {this} as {written}"})

    def test_a_recording_that_has_gone_is_told(self):
        gone = Voice("ada", profile="ada-plain", reference_audio=str(self.clip.with_name("gone.flac")))
        with self.assertRaises(SpeechError) as raised:
            filled({"ref_audio": "{reference:base64}"}, gone)
        self.assertIn("is not there", str(raised.exception))
        self.assertIn("gone.flac", str(raised.exception))


class ReferenceSentTest(Served):
    @needs_ffmpeg
    def test_the_recording_and_its_words_go_with_every_line_when_the_setting_asks(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        clip = make_tone(Path(folder.name) / "ada.wav", 0.3)
        self.server.answer = (200, clip.read_bytes())
        settings = Settings.from_env({
            "CONSTRUCTIVE_MEDIA_URL_SPEECH": self.url, "CONSTRUCTIVE_MEDIA_MODEL_SPEECH": "made-up-speaker",
            "CONSTRUCTIVE_MEDIA_EXTRA_SPEECH": '{"voice": null, "ref_audio": "{reference:base64}", "ref_text": "{said}"}'})
        speaker = SpeechServer(settings=settings)
        cloned = Voice("ada", profile="ada-plain", reference_audio=str(clip), reference_text=SAID)
        speaker.say("The lantern is lit.", Path(folder.name) / "line.wav", voice=cloned, seed=3)
        speaker.say("The lantern is lit.", Path(folder.name) / "line.wav", voice=ADA, seed=3)
        (_, _, with_clip), (_, _, without) = self.server.asked
        self.assertEqual(with_clip, {"model": "made-up-speaker", "input": "The lantern is lit.",
                                     "response_format": "wav", "seed": 3, "ref_text": SAID,
                                     "ref_audio": base64.b64encode(clip.read_bytes()).decode()})
        self.assertEqual(without, {"model": "made-up-speaker", "input": "The lantern is lit.",
                                   "response_format": "wav", "seed": 3})


@needs_numpy
@needs_ffmpeg
class ReferenceTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def recording(self, seconds, *, quiet=1.0, rate=48_000, name="recording.wav"):
        """Talk with quiet before and after it, in two channels."""
        hush = np.zeros(int(quiet * rate), dtype=np.float32)
        talk = np.concatenate([hush, syllables(seconds, rate), hush])
        return pcm.write(self.folder / name, np.stack([talk, talk], axis=1), rate, bits=16)

    def test_a_recording_is_measured(self):
        measured = voice.measure(self.recording(20.0))
        self.assertEqual((measured["seconds"], measured["channels"], measured["rate"]), (22.0, 2, 48_000))
        self.assertLess(measured["loudness"], -10)
        self.assertLess(measured["peak"], 0)
        self.assertEqual(voice.fit(measured), ([], ["it has 2 channels; a clip to clone from has one"]))

    def test_what_is_wrong_with_a_recording_is_said(self):
        def fit(seconds, **more):
            return voice.fit({"seconds": seconds, "channels": 1, "rate": 24_000, "loudness": -19.0, **more})

        self.assertEqual(fit(20.0), ([], []))
        (stop,), notes = fit(41.0)
        self.assertIn("41.0 seconds", stop)
        self.assertIn("--from and --to", stop)
        self.assertEqual(notes, [])
        self.assertIn("too little of a voice", fit(8.0)[1][0])
        self.assertIn("15 to 28 is what clones best", fit(13.0)[1][0])
        self.assertIn("15 to 28 is what clones best", fit(29.0)[1][0])
        self.assertIn("16000 Hz", fit(20.0, rate=16_000)[1][0])
        self.assertIn("nothing to hear", fit(20.0, loudness=None)[0][0])

    def test_a_recording_that_is_not_there_or_holds_nothing_is_refused(self):
        with self.assertRaises(SpeechError) as raised:
            voice.measure(self.folder / "gone.wav")
        self.assertIn("no such file", str(raised.exception))

    def test_a_clip_is_cut_to_the_shape_a_voice_is_cloned_from(self):
        told = voice.reference(self.recording(20.0), self.folder / "voices" / "ada" / "neutral.flac", said=SAID)
        clip = self.folder / "voices" / "ada" / "neutral.flac"
        self.assertEqual(told["output"], str(clip))
        self.assertEqual(pcm.shape(clip), (1, 24_000))
        # The second of quiet at either end is gone, all but a breath of it.
        self.assertAlmostEqual(told["is"]["seconds"], 20.3, delta=0.4)
        self.assertAlmostEqual(told["is"]["loudness"], voice.LOUDNESS, delta=0.6)
        self.assertLessEqual(told["is"]["peak"], voice.TRUE_PEAK + 0.3)
        self.assertEqual(told["from"]["seconds"], 22.0)
        self.assertEqual((told["said"], told["heard"], told["notes"]), (SAID, False, []))
        self.assertEqual(clip.with_suffix(".txt").read_text(), SAID + "\n")

    def test_a_part_of_a_long_recording_is_taken(self):
        long = self.recording(50.0)
        with self.assertRaises(SpeechError) as raised:
            voice.reference(long, self.folder / "all.flac")
        self.assertIn("cannot be a clip to clone from", str(raised.exception))
        self.assertIn("past 30", str(raised.exception))
        self.assertFalse((self.folder / "all.flac").exists())
        told = voice.reference(long, self.folder / "part.wav", start=5.0, end=25.0)
        self.assertAlmostEqual(told["is"]["seconds"], 20.0, delta=0.3)
        self.assertEqual((told["said"], told["said_file"]), (None, None))
        self.assertFalse((self.folder / "part.txt").exists())
        with self.assertRaises(SpeechError) as raised:
            voice.reference(long, self.folder / "part.wav", start=9.0, end=4.0)
        self.assertIn("--to must be later", str(raised.exception))

    def test_the_words_are_heard_in_the_clip_as_cut_and_a_short_clip_is_remarked_on(self):
        listens = Heard(" The tide tables are kept. ")
        clip = self.folder / "short.wav"
        told = voice.reference(self.recording(9.0), clip, transcriber=listens)
        self.assertEqual(listens.listened, [clip])
        self.assertEqual((told["said"], told["heard"]), ("The tide tables are kept.", True))
        self.assertEqual(clip.with_suffix(".txt").read_text(), "The tide tables are kept.\n")
        self.assertIn("too little of a voice", told["notes"][0])
        # Words that are given are not listened for.
        told = voice.reference(self.recording(9.0), clip, said=SAID, transcriber=listens)
        self.assertEqual((len(listens.listened), told["said"], told["heard"]), (1, SAID, False))

    def holed(self, hole=5.0, rate=24_000):
        """Talk, a long quiet, and more talk, with quiet after it."""
        hush = np.zeros(int(rate), dtype=np.float32)
        talk = np.concatenate([syllables(8.0, rate), np.zeros(int(hole * rate), dtype=np.float32),
                               syllables(8.0, rate, seed=2), hush])
        return pcm.write(self.folder / "holed.wav", talk, rate, bits=16)

    def test_a_long_pause_is_remarked_on_and_the_quiet_a_recording_ends_in_is_not_one(self):
        measured = voice.measure(self.holed())
        self.assertAlmostEqual(measured["pause"], 5.0, delta=0.3)
        (note,) = voice.fit(measured)[1]
        self.assertIn("a pause of", note)
        self.assertIn("--tighten", note)
        # Four seconds of quiet after the last word is where it ends, and no pause.
        ending = pcm.write(self.folder / "ending.wav", np.concatenate(
            [syllables(16.0), np.zeros(4 * 24_000, dtype=np.float32)]), 24_000, bits=16)
        self.assertLess(voice.measure(ending)["pause"], voice.LONG_PAUSE_S)

    def test_the_middle_of_a_long_pause_is_taken_out_and_nothing_else(self):
        recording = self.holed()
        taken = voice.tightened(recording, self.folder / "tight.wav", 0.8)
        self.assertAlmostEqual(taken, 4.2, delta=0.3)
        self.assertAlmostEqual(pcm.seconds(self.folder / "tight.wav"), pcm.seconds(recording) - taken, delta=0.05)
        self.assertAlmostEqual(max(voice.pauses(self.folder / "tight.wav")), 0.8, delta=0.3)
        # What was said after the pause is all still there, to its last sample.
        before, after = pcm.read(recording, stereo=False), pcm.read(self.folder / "tight.wav", stereo=False)
        np.testing.assert_allclose(after[-24_000 * 5:], before[-24_000 * 5:], atol=1e-4)

    def test_a_clip_is_cut_with_its_pauses_shortened_when_asked(self):
        told = voice.reference(self.holed(), self.folder / "ada.flac", said=SAID, tighten=0.8)
        self.assertAlmostEqual(told["is"]["seconds"], 16.9, delta=0.6)
        self.assertEqual(told["notes"], [])
        with self.assertRaises(SpeechError) as raised:
            voice.reference(self.holed(), self.folder / "ada.flac", said=SAID, tighten=0.1)
        self.assertIn("0.25 seconds or more", str(raised.exception))

    def spoken(self, *parts, rate=24_000, name="spoken.wav"):
        """Phrases and the quiets between them: a number is seconds of talk, and one in a list seconds of quiet."""
        made = [np.zeros(int(part[0] * rate), dtype=np.float32) if isinstance(part, list)
                else syllables(part, rate, seed=number + 1) for number, part in enumerate(parts)]
        return pcm.write(self.folder / name, np.concatenate(made), rate, bits=16)

    def test_where_a_long_recording_could_be_cut_is_found(self):
        # A comma, two ends of sentences, a hole where somebody else spoke, and the quiet it ends in.
        long = self.spoken(6, [0.3], 10, [0.8], 9, [0.6], 12, [4.0], 5, [1.0])
        cuts = voice.cuts(long)
        # The most talk that begins at a phrase and ends after a sentence; then the next that is mostly other talk.
        self.assertEqual(len(cuts), 2, cuts)
        for cut, (start, end, pause, quiet) in zip(cuts, ((0.0, 26.4, 0.8, 0.6), (17.0, 39.0, 0.6, 4.0))):
            self.assertAlmostEqual(cut["from"], start, delta=0.1)
            self.assertAlmostEqual(cut["to"], end, delta=0.1)
            self.assertAlmostEqual(cut["pause"], pause, delta=0.1)
            self.assertAlmostEqual(cut["quiet"], quiet, delta=0.1)
            self.assertAlmostEqual(cut["seconds"], cut["to"] - cut["from"], delta=0.01)
        self.assertAlmostEqual(cuts[0]["talk"], 25.3, delta=0.3)
        self.assertEqual([cut["from"] for cut in voice.cuts(long, most=1)], [cuts[0]["from"]])
        # Nothing that has the hole in the middle of it is offered, and a comma is not somewhere to stop.
        self.assertFalse([cut for cut in cuts if cut["from"] > 20 or abs(cut["to"] - 6.3) < 0.5])

    def test_a_long_recording_is_cut_where_that_is_likeliest_when_asked_to_choose(self):
        long = self.spoken(6, [0.3], 10, [0.8], 9, [0.6], 12, [4.0], 5, [1.0])
        with self.assertRaises(SpeechError):
            voice.reference(long, self.folder / "ada.flac", said=SAID)
        told = voice.reference(long, self.folder / "ada.flac", said=SAID, choose=True)
        self.assertAlmostEqual(told["chosen"]["to"], 26.4, delta=0.1)
        self.assertAlmostEqual(told["is"]["seconds"], 26.2, delta=0.4)
        # Where to cut was said, so nothing is chosen; and a recording short enough is taken whole.
        self.assertIsNone(voice.reference(long, self.folder / "ada.flac", start=17, end=26.4, choose=True)["chosen"])
        self.assertIsNone(voice.reference(self.recording(20.0), self.folder / "ada.flac", choose=True)["chosen"])
        # Talk with no quiet in it has nowhere to begin and nowhere to stop.
        endless = self.recording(50.0, quiet=0.0, name="endless.wav")
        self.assertEqual(voice.cuts(endless), [])
        with self.assertRaises(SpeechError) as raised:
            voice.reference(endless, self.folder / "no.flac", choose=True)
        self.assertIn("nowhere in it", str(raised.exception))
        self.assertFalse((self.folder / "no.flac").exists())

    def test_words_heard_that_do_not_end_a_sentence_are_remarked_on(self):
        half = "The tide tables are kept dry. They are in the drawer under the"
        told = voice.reference(self.recording(20.0), self.folder / "ada.flac", transcriber=Heard(half))
        self.assertEqual(len(told["notes"]), 1)
        self.assertIn("do not end a sentence (“… the drawer under the”)", told["notes"][0])
        self.assertEqual(voice.reference(self.recording(20.0), self.folder / "ada.flac",
                                         transcriber=Heard(SAID))["notes"], [])
        # A listener that writes no ends of sentences says nothing by leaving the last one out.
        self.assertEqual(voice.reference(self.recording(20.0), self.folder / "ada.flac",
                                         transcriber=Heard("the tide tables are kept in the drawer,"))["notes"], [])
        # Words a person gave are theirs to end as they like.
        self.assertEqual(voice.reference(self.recording(20.0), self.folder / "ada.flac", said=half)["notes"], [])

    def test_a_recording_that_stops_in_the_middle_of_a_sound_is_remarked_on(self):
        whole = syllables(20.0)
        stopped = pcm.write(self.folder / "stopped.wav", whole[:len(whole) - 2_000], 24_000, bits=16)
        measured = voice.measure(stopped)
        self.assertTrue(measured["cut_off"])
        (note,) = voice.fit(measured)[1]
        self.assertIn("stops in the middle of a sound", note)
        self.assertIn("--to", note)
        self.assertFalse(voice.measure(self.recording(20.0))["cut_off"])
        # And the clip cut from it is told the same: cutting does not put an ending on it.
        told = voice.reference(stopped, self.folder / "stopped.flac", said=SAID)
        self.assertTrue(any("stops in the middle of a sound" in note for note in told["notes"]))

    def test_how_alike_two_recordings_are_is_what_the_speaker_model_says(self):
        class Hears:
            def embed(self, sounds):
                self.heard = [len(sound) for sound in sounds]
                return [[0.6, 0.8], [0.8, 0.6]]

        hears = Hears()
        one, other = self.recording(3.0, name="one.wav"), self.recording(2.0, name="other.wav")
        self.assertAlmostEqual(voice.alike(one, other, embedder=hears), 0.96)
        self.assertEqual(hears.heard, [5 * 16_000, 4 * 16_000])       # each as one channel, at the rate it listens at


@needs_numpy
@needs_ffmpeg
class SayTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.voices = GivenVoices([ADA, Voice("ada", "whisper", profile="ada-quiet"),
                                   Voice("grace", profile="grace-plain", reference_text=SAID)])

    def stand_ins(self, wrong=None, hears=None):
        speaker = Speaker(wrong)
        return speaker, {"voices": self.voices, "synthesizer": lambda engine: speaker,
                         "transcriber": Listener(speaker, hears)}

    def test_words_are_said_in_the_voice_named_and_written_where_asked(self):
        speaker, how = self.stand_ins()
        told = voice.say("The lantern is lit.", self.folder / "out" / "one.wav", persona="ada", **how)
        self.assertEqual({key: told[key] for key in ("persona", "emotion", "profile", "seed", "attempts", "status")},
                         {"persona": "ada", "emotion": "neutral", "profile": "ada-plain", "seed": voice.SEED,
                          "attempts": 1, "status": "clean"})
        self.assertEqual(pcm.shape(self.folder / "out" / "one.wav"), (1, 24_000))
        self.assertEqual([(text, said.profile, seed) for text, said, seed in speaker.asked],
                         [("The lantern is lit.", "ada-plain", voice.SEED)])
        self.assertEqual(sorted(path.name for path in (self.folder / "out").iterdir()), ["one.wav"])

    def test_the_emotion_the_seed_and_the_kind_of_file_are_as_asked(self):
        speaker, how = self.stand_ins()
        told = voice.say("Quietly now.", self.folder / "two.flac", persona="ada", emotion="whisper", seed=9, **how)
        self.assertEqual((told["emotion"], told["profile"], told["seed"]), ("whisper", "ada-quiet", 9))
        self.assertGreater(pcm.seconds(self.folder / "two.flac"), 1.0)
        self.assertEqual((self.folder / "two.flac").read_bytes()[:4], b"fLaC")

    def test_a_take_that_fails_is_said_again(self):
        speaker, how = self.stand_ins(hears=lambda text, seed: "ba ko mi ru te" if seed == voice.SEED else text)
        told = voice.say("The lantern is lit at dusk.", self.folder / "three.wav", persona="ada", **how)
        self.assertEqual((told["attempts"], told["status"]), (2, "healed"))

    def test_what_is_worth_a_listen_in_a_take_that_passed_is_told(self):
        _, how = self.stand_ins()
        self.assertEqual(voice.say("The lantern is lit.", self.folder / "plain.wav", persona="ada", **how)["listen"], [])
        _, how = self.stand_ins(wrong=lambda text, seed: "trails")
        told = voice.say("The lantern is lit.", self.folder / "trails.wav", persona="ada", **how)
        note, = told["listen"]
        self.assertEqual((told["status"], note["what"]), ("clean", "ending"))
        self.assertAlmostEqual(note["end_db"], -40.0, delta=1.0)
        # The settings it is given are the ones a take is judged by.
        louder = Settings.from_env({"CONSTRUCTIVE_MEDIA_LISTEN_UNSURE_DB": "-38"})
        told = voice.say("The lantern is lit.", self.folder / "louder.wav", persona="ada", settings=louder, **how)
        self.assertEqual((told["status"], told["listen"]), ("clean", []))
        # A take that did not pass is listened to anyway.
        _, how = self.stand_ins(wrong=lambda text, seed: "pause", hears=lambda text, seed: "ba ko mi ru te")
        told = voice.say("The lantern is lit at dusk.", self.folder / "bad.wav", persona="ada", attempts=1, **how)
        self.assertEqual((told["status"], told["listen"]), ("needs_review", []))

    def test_the_command_says_what_is_worth_a_listen_in_the_words_it_was_given(self):
        from unittest import mock

        def said(wrong, *more):
            speaker = Speaker(wrong)
            with mock.patch.object(voice, "StoredVoices", lambda: self.voices), \
                    mock.patch.object(voice, "speech_adapter", lambda engine, settings=None: speaker), \
                    mock.patch.object(voice, "transcription_adapter", lambda settings=None: Listener(speaker)):
                return run("say", "--voice", "ada", "I am on my way over there now.", str(self.folder / "said.wav"),
                           *more)

        status, out, err = said(None)
        self.assertEqual((status, err), (0, ""))
        self.assertRegex(out, r"^ada/neutral seed \d+, 1 take, clean: \S+said\.wav\n$")
        status, out, err = said(lambda text, seed: "trails")
        self.assertEqual((status, err), (0, ""))
        self.assertRegex(out, r"1 take, clean: \S+said\.wav\n  worth a listen \(it may stop early: -40 dB at its end\)\n$")
        status, out, err = said(lambda text, seed: "pause")
        self.assertEqual((status, err), (0, ""))
        self.assertRegex(out, r"\n  worth a listen \(a pause of 0\.[23]\d seconds at 0\.4\d*, after 'my' and before 'way'\)\n$")
        # The marks are the environment's, as every setting is.
        with mock.patch.dict("os.environ", {"CONSTRUCTIVE_MEDIA_LISTEN_PAUSE_S": "0.5"}):
            status, out, err = said(lambda text, seed: "pause")
        self.assertEqual((status, err), (0, ""))
        self.assertNotIn("worth a listen", out)
        with mock.patch.dict("os.environ", {"CONSTRUCTIVE_MEDIA_LISTEN_PAUSE_S": "long"}):
            status, out, err = said(lambda text, seed: "pause")
        self.assertEqual(status, 1)
        self.assertIn("CONSTRUCTIVE_MEDIA_LISTEN_PAUSE_S is a length in seconds", err)

    def test_nobody_and_nothing_are_refused(self):
        _, how = self.stand_ins()
        with self.assertRaises(SpeechError) as raised:
            voice.say("Hello.", self.folder / "x.wav", persona="nobody", **how)
        self.assertIn("nobody", str(raised.exception))
        with self.assertRaises(SpeechError) as raised:
            voice.say("  ", self.folder / "x.wav", persona="ada", **how)
        self.assertIn("no words", str(raised.exception))

    def test_an_audition_says_every_line_once_and_counts_what_passed(self):
        speaker, how = self.stand_ins()
        told = voice.audition("ada", self.folder / "audition", **how)
        self.assertEqual((told["good"], told["of"], told["bled"], told["passed"]), (8, 8, [], True))
        self.assertEqual(len(speaker.asked), 8)
        self.assertEqual(len({seed for _, _, seed in speaker.asked}), 8)
        self.assertEqual(sorted(path.name for path in (self.folder / "audition").iterdir()),
                         [f"line_{number:02d}.wav" for number in range(1, 9)])
        self.assertEqual(told["lines"][4]["text"], "Wait.")

    def test_a_voice_that_says_the_end_of_its_clip_first_fails_its_audition(self):
        said = []
        speaker, how = self.stand_ins(hears=lambda text, seed: ("the lamp " if text.startswith("Could") else "") + text)
        told = voice.audition("grace", self.folder / "audition", tell=said.append, **how)
        self.assertEqual((told["good"], told["of"], told["bled"], told["passed"]), (7, 8, [2], False))
        self.assertEqual((told["lines"][1]["reason"], told["lines"][1]["bled"]), (check.REFERENCE_BLEED, "the lamp"))
        self.assertIn("began with `the lamp`", said[1])
        self.assertEqual(said[0], "  [01] ok")
        self.assertEqual(len(speaker.asked), 8)   # no second try

    def test_a_voice_that_garbles_too_much_fails_and_lines_can_be_given(self):
        lines = ["One line about the harbour wall.", "", "Another about the tide.", "A third about the lamp."]
        speaker, how = self.stand_ins(hears=lambda text, seed: "ba ko mi ru te" if "tide" in text else text)
        told = voice.audition("ada", self.folder / "audition", lines=lines, **how)
        self.assertEqual((told["good"], told["of"], told["bled"], told["passed"]), (2, 3, [], False))
        with self.assertRaises(SpeechError):
            voice.audition("ada", self.folder / "audition", lines=[" "], **how)


class CommandsTest(unittest.TestCase):
    def test_the_voice_commands_are_registered(self):
        out = run("--help")[1]
        for command in ("reference", "audition"):
            self.assertIn(command, out)
        self.assertIn("--voice", run("say", "--help")[1])

    def test_what_belongs_to_a_script_is_refused_with_a_voice_and_the_other_way_round(self):
        status, _, err = run("say", "--voice", "ada", "Some words.", "out.wav", "--stems")
        self.assertEqual(status, 2)
        self.assertIn("--stems is for a script", err)
        status, _, err = run("say", "scene.conv", "out.wav", "--emotion", "warm")
        self.assertEqual(status, 2)
        self.assertIn("go with --voice", err)

    def test_a_recording_is_only_cut_when_there_is_somewhere_to_write_the_clip(self):
        status, _, err = run("reference", "recording.wav", "--from", "3")
        self.assertEqual(status, 2)
        self.assertIn("give the clip to write", err)
        status, _, err = run("reference", "recording.wav", "--tighten")
        self.assertEqual(status, 2)
        self.assertIn("give the clip to write", err)
        status, _, err = run("reference", "no-such-recording.wav")
        self.assertEqual(status, 1)
        self.assertIn("no such file", err)

    @unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
    def test_a_recording_is_measured_and_cut_from_the_command_line(self):
        with tempfile.TemporaryDirectory() as folder:
            talk = np.concatenate([syllables(18.0, 24_000), np.zeros(12_000, dtype=np.float32)])
            recording = pcm.write(Path(folder) / "recording.wav", talk, 24_000, bits=16)
            status, out, _ = run("reference", str(recording))
            self.assertEqual(status, 0)
            self.assertIn("18.5 seconds, 1 channel at 24000 Hz", out)
            self.assertIn("fit to clone a voice from", out)
            clip = Path(folder) / "ada.flac"
            status, out, _ = run("reference", str(recording), str(clip), "--said", SAID)
            self.assertEqual(status, 0)
            self.assertIn(f"its words are in {clip.with_suffix('.txt')}", out)
            self.assertEqual(clip.with_suffix(".txt").read_text(), SAID + "\n")
            long = pcm.write(Path(folder) / "long.wav", syllables(40.0, 24_000), 24_000, bits=16)
            status, out, _ = run("reference", str(long))
            self.assertEqual(status, 1)
            self.assertIn("cut 15 to 28 seconds of it", out)
            self.assertIn("nowhere in it do 15 to 28 seconds of talk begin after a quiet", out)
            hush = np.zeros(24_000, dtype=np.float32)
            phrased = np.concatenate([syllables(12.0, 24_000), hush, syllables(12.0, 24_000, seed=2), hush[:12_000],
                                      syllables(12.0, 24_000, seed=3), hush])
            phrased = pcm.write(Path(folder) / "phrased.wav", phrased, 24_000, bits=16)
            status, out, _ = run("reference", str(phrased))
            self.assertEqual(status, 1)
            self.assertIn("where it could be cut, the likeliest first:", out)
            # After the end of one sentence, to the end of the last: a start after a breath is the lesser one.
            self.assertRegex(out, r"likeliest first:\n  --from 12\.9\d? --to 37\.8\d?    24\.9 seconds, 24 of them talk, "
                                  r"its longest pause 0\.5, ending in 1\.0 of quiet\n")
            status, out, _ = run("reference", str(phrased), str(clip), "--said", SAID)
            self.assertEqual(status, 0)
            self.assertRegex(out, r"cut from 12\.9\d? to 37\.8\d?: 24\.9 seconds")

    def test_an_audition_needs_its_lines_to_be_there(self):
        status, _, err = run("audition", "ada", "--lines", "no-such-lines.txt")
        self.assertEqual(status, 2)
        self.assertIn("no such file", err)
