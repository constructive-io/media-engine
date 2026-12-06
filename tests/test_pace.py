"""How fast a line is said: asked for, made so, and measured.

No model speaks or listens here. A stand-in writes made-up talk at a pace of
its own, another is told how fast to speak, and a tone stands for a voice
where its pitch is what matters.
"""

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from constructive_media.speech import GivenVoices, SpeechError, Voice

from .support import HAVE_NUMPY, Listener, Speaker, needs_ffmpeg, needs_numpy

if HAVE_NUMPY:
    import numpy as np

    from constructive_media.audio import line, pace, pcm

LINE = "The lantern under the harbour wall is lit at dusk."
LONG = ("The lantern under the harbour wall is lit at dusk. Nobody saw who lit it. It burns until the boats are in, "
        "and then the keeper comes down the steps to put it out. Mind the step! Is the tide in tonight? It is.")
ADA = Voice("ada")
VOICES = GivenVoices([Voice("ada", engine="stand-in", profile="ada-plain")])


class Told(Speaker):
    """A stand-in for a voice that can be told how fast to speak: it keeps what it was told."""

    paces = True

    def __init__(self):
        super().__init__()
        self.speeds = []

    def say(self, text, target, *, voice, seed=None, speed=1.0):
        self.speeds.append(speed)
        return super().say(text, target, voice=voice, seed=seed)


def text(words, **overrides):
    return {"type": "text", "text": words, "overrides": overrides}


def pitch(samples, rate):
    """How many times a second a sound crosses zero: twice its pitch, for a tone."""
    signs = np.signbit(samples)
    return float(np.count_nonzero(signs[1:] != signs[:-1])) * rate / len(samples) / 2


class Sentences(unittest.TestCase):
    @needs_numpy
    def test_a_long_line_is_cut_at_its_sentences_and_gathered_to_so_many_words(self):
        self.assertEqual(pace.sentences(LONG, 1), [
            "The lantern under the harbour wall is lit at dusk.", "Nobody saw who lit it.",
            "It burns until the boats are in, and then the keeper comes down the steps to put it out.",
            # A sentence of three words or fewer is never said by itself.
            "Mind the step! Is the tide in tonight? It is.",
        ])
        self.assertEqual(pace.sentences(LONG, 20), [
            "The lantern under the harbour wall is lit at dusk. Nobody saw who lit it.",
            "It burns until the boats are in, and then the keeper comes down the steps to put it out.",
            "Mind the step! Is the tide in tonight? It is.",
        ])
        self.assertEqual(pace.sentences(LONG, 200), [LONG])
        self.assertEqual(" ".join(pace.sentences(LONG)), LONG)

    @needs_numpy
    def test_what_is_not_the_end_of_a_sentence_is_left_alone(self):
        for whole in (LINE, "no full stop anywhere", "It cost 3.5 million, e.g. more than v1.2 did.", ""):
            with self.subTest(whole):
                self.assertEqual(pace.sentences(whole, 1), [whole])
        self.assertEqual(pace.sentences('She said "Mind the step." Then the lantern under the wall went out.', 1),
                         ['She said "Mind the step."', "Then the lantern under the wall went out."])
        # Too short to be said alone, at either end.
        self.assertEqual(pace.sentences("Yes. The lantern under the wall is lit. No.", 1),
                         ["Yes. The lantern under the wall is lit. No."])

    @needs_numpy
    def test_each_piece_of_a_cut_run_asks_for_what_the_run_asked_for(self):
        pieces = [text(LONG, emotion="warm"), {"type": "break", "seconds": 0.5}, text(LINE)]
        cut = pace.in_sentences(pieces, 20)
        self.assertEqual([piece["type"] for piece in cut], ["text", "text", "text", "break", "text"])
        self.assertEqual([piece.get("overrides") for piece in cut[:3]], [{"emotion": "warm"}] * 3)
        self.assertEqual(" ".join(piece["text"] for piece in cut[:3]), LONG)
        self.assertEqual(pace.in_sentences(pieces, None), pieces)


@needs_numpy
class Measured(unittest.TestCase):
    def test_a_pace_is_words_over_the_time_between_the_first_sound_and_the_last(self):
        self.assertEqual(pace.count("It's the keeper's lantern, lit at 5."), 7)
        self.assertEqual(pace.words_a_minute(LINE, 4.0), 150)
        self.assertIsNone(pace.words_a_minute("...", 4.0))
        self.assertIsNone(pace.words_a_minute(LINE, 0.0))
        sound = np.concatenate([np.zeros(12_000), np.sin(np.arange(48_000) * 0.2) * 0.5, np.zeros(24_000)])
        self.assertAlmostEqual(pace.spoken(sound, 24_000), 2.0, delta=0.01)
        self.assertEqual(pace.spoken(np.zeros(100), 24_000), 0.0)

    def test_lines_far_from_the_middle_pace_are_named(self):
        def one(number, wpm, words=LINE):
            return {"line": number, "text": words, "wpm": wpm}

        told = pace.drift([one(1, 160), one(2, 170), one(3, 215), one(4, 165), one(5, 120), one(6, 300, "Yes.")])
        self.assertEqual(told, {"median": 165, "far": [{"line": 3, "wpm": 215}, {"line": 5, "wpm": 120}]})
        # Too few lines to have a middle.
        self.assertEqual(pace.drift([one(1, 160), one(2, 260)]), {"median": None, "far": []})

    def test_a_line_asked_to_be_slower_is_not_far_from_the_rest_for_being_slower(self):
        def one(number, wpm, speed=None, words=LINE):
            return {"line": number, "text": words, "wpm": wpm, **({"speed": speed} if speed else {})}

        # Line 3 was asked for at 0.8 and came out at 0.8 of the others: the voice kept its pace.
        told = pace.drift([one(1, 160), one(2, 170), one(3, 132, 0.8), one(4, 165), one(5, 168)])
        self.assertEqual(told, {"median": 165, "far": []})
        # Line 3 was asked for at 0.8 and hurried all the same; line 4 was asked to be faster and was not.
        told = pace.drift([one(1, 160), one(2, 170), one(3, 168, 0.8), one(4, 165, 1.5), one(5, 168)])
        self.assertEqual(told["far"], [{"line": 3, "wpm": 168, "speed": 0.8}, {"line": 4, "wpm": 165, "speed": 1.5}])
        # Every line slower by the same: none is far, and the middle is the pace as it is heard.
        told = pace.drift([one(n, wpm, 0.9) for n, wpm in enumerate((144, 153, 149, 150), 1)])
        self.assertEqual(told, {"median": 150, "far": []})

    def test_the_speed_asked_of_a_line_is_that_of_its_words_taken_together(self):
        def text(words, **overrides):
            return {"type": "text", "text": words, "overrides": overrides}

        whole = [text("one two three four")]
        self.assertEqual((pace.asked(whole), pace.asked(whole, 0.8), pace.asked([], 0.8)), (1.0, 0.8, 0.8))
        # Two words at the line's speed and two at half of it take three words' time between them.
        pieces = [text("one two"), {"type": "break", "seconds": 1.0}, text("three four", speed=0.5)]
        self.assertEqual(pace.asked(pieces), round(4 / 6, 3))
        self.assertEqual(pace.asked([text("one two", speed=1), text("three four", emotion="warm")], 0.5), round(4 / 6, 3))
        with self.assertRaisesRegex(SpeechError, "a speed is a number from 0.5 to 2"):
            pace.asked([text("one two", speed="fast")])

    def test_a_speed_is_a_number_a_line_can_be_said_at(self):
        self.assertEqual((pace.speed(None), pace.speed(1), pace.speed("0.9"), pace.speed(2)), (1.0, 1.0, 0.9, 2.0))
        for wrong in (0.4, 2.5, "fast", True, 0):
            with self.subTest(wrong), self.assertRaisesRegex(SpeechError, "a speed is a number from 0.5 to 2"):
                pace.speed(wrong)


@needs_numpy
@needs_ffmpeg
class Said(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.speaker = Speaker()

    def speak(self, words=LINE, **how):
        return line.speak(words, ADA, self.folder, synthesizer=self.speaker, transcriber=Listener(self.speaker),
                          **{"seed": 500, **how})

    def test_a_recording_is_stretched_in_time_and_keeps_its_pitch(self):
        tone = np.sin(2 * np.pi * 220 * np.arange(2 * 24_000) / 24_000) * 0.5
        for speed, seconds in ((0.8, 2.5), (1.25, 1.6), (0.5, 4.0), (2.0, 1.0)):
            with self.subTest(speed=speed):
                path = pcm.write(self.folder / "tone.wav", tone, 24_000)
                self.assertEqual(pace.stretch(path, speed), path)
                slower = pcm.read(path, stereo=False)
                self.assertEqual(pcm.shape(path), (1, 24_000))
                self.assertAlmostEqual(len(slower) / 24_000, seconds, delta=0.05)
                self.assertAlmostEqual(pitch(slower, 24_000), 220, delta=4)

    def test_a_voice_that_keeps_its_own_pace_is_stretched_and_still_passes(self):
        plain = self.speak(name="plain")
        for speed in (0.85, 1.2):
            with self.subTest(speed=speed):
                take = self.speak(speed=speed, name=f"at_{speed}")
                self.assertEqual((take.status, take.attempts, take.verdict.reason), (line.CLEAN, 1, "clean"))
                self.assertAlmostEqual(pcm.seconds(take.path), pcm.seconds(plain.path) / speed, delta=0.08)
        # It was never told a speed: it has nowhere to be told one.
        self.assertEqual(self.speaker.asked, [(LINE, ADA, 500)] * 3)

    def test_a_stretched_take_is_listened_to_for_a_stutter_as_the_voice_said_it(self):
        # A stretch lays a sound over itself to make it longer: that is not the voice stuttering.
        plain = pcm.seconds(self.speak(name="plain").path)
        heard = []

        def stutter(samples, rate=16_000, **how):
            heard.append(len(samples) / rate)
            return None

        with mock.patch.object(line.listen, "stutter", stutter):
            take = self.speak(speed=0.8, name="slow")
        self.assertEqual(take.status, line.CLEAN)
        self.assertAlmostEqual(heard[0], plain, delta=0.02)
        self.assertAlmostEqual(pcm.seconds(take.path), plain / 0.8, delta=0.08)
        # A voice that does stutter is still caught, and where is told in the take as it is kept.
        self.speaker = Speaker(lambda words, seed: "stutter")
        take = self.speak(speed=0.8, attempts=1, more_seeds=0, name="twice")
        self.assertEqual((take.status, take.verdict.reason), (line.NEEDS_REVIEW, line.STUTTER))
        self.assertAlmostEqual(take.repeat.first_s, 1.0 / 0.8, delta=0.06)
        self.assertAlmostEqual(take.repeat.gap_s, 0.24 / 0.8, delta=0.03)

    def test_a_take_that_stops_in_the_middle_of_a_sound_is_caught_at_any_speed(self):
        for speed in (0.8, 0.9, 1.25):
            with self.subTest(speed=speed):
                self.speaker = Speaker(lambda words, seed: "cut")
                take = self.speak(speed=speed, attempts=1, more_seeds=0, name=f"cut_{speed}")
                self.assertEqual((take.status, take.verdict.reason), (line.NEEDS_REVIEW, line.CUT_OFF))
                self.speaker = Speaker()
                take = self.speak(speed=speed, name=f"whole_{speed}")
                self.assertEqual((take.status, take.notes), (line.CLEAN, ()))

    def test_in_sentences_each_piece_is_judged_by_its_own_ending_and_a_join_is_no_pause(self):
        said = self.perform([text(LONG)], sentences=20, speed=0.9, name="line_007")
        self.assertEqual((said.take.status, said.take.notes), (line.CLEAN, ()))
        # The last piece stopped short: the line is as good as that piece.
        last = pace.sentences(LONG, 20)[-1]
        self.speaker = Speaker(lambda words, seed: "cut" if words == last else None)
        said = self.perform([text(LONG)], sentences=20, speed=0.9, name="line_008", attempts=1, more_seeds=0)
        self.assertEqual((said.take.status, said.take.verdict.reason), (line.NEEDS_REVIEW, line.CUT_OFF))

    def test_a_voice_that_can_be_told_how_fast_is_told_and_not_stretched(self):
        self.speaker = Told()
        plain = self.speak(name="plain")
        told = self.speak(speed=0.85, name="told")
        self.assertEqual(self.speaker.speeds, [1.0, 0.85])
        self.assertAlmostEqual(pcm.seconds(told.path), pcm.seconds(plain.path), delta=0.01)

    def test_at_its_own_pace_a_voice_is_asked_as_it_always_was(self):
        asked = []

        class Old(Speaker):
            def say(self, text, target, **how):
                asked.append(sorted(how))
                return super().say(text, target, **how)

        self.speaker = Old()
        for speed in (None, 1, 1.0):
            self.speak(speed=speed)
        self.assertEqual(asked, [["seed", "voice"]] * 3)
        with self.assertRaisesRegex(SpeechError, "a speed is a number"):
            self.speak(speed=3)

    def test_a_take_that_failed_is_stretched_no_less_and_one_with_nothing_in_it_is_left(self):
        self.speaker = Speaker(lambda words, seed: "empty")
        take = self.speak(speed=0.9, attempts=1, more_seeds=0)
        self.assertEqual((take.status, take.verdict.reason), (line.NEEDS_REVIEW, line.ERROR))

    def perform(self, segments, **how):
        return line.perform(segments, self.folder, persona="ada", voices=VOICES, synthesizer=lambda engine: self.speaker,
                            transcriber=Listener(self.speaker), **{"seed": 500, **how})

    def test_a_piece_with_a_speed_of_its_own_is_said_at_it_and_the_rest_at_the_line_s(self):
        self.speaker = Told()
        said = self.perform([text("The lantern is lit."), text("Come closer now.", speed=0.7), text("Mind the step.")],
                            speed=0.9)
        self.assertEqual(self.speaker.speeds, [0.9, 0.7, 0.9])
        self.assertEqual(said.effects, ())
        self.perform([text(LINE)], speed=1.1)
        self.assertEqual(self.speaker.speeds[-1], 1.1)

    def test_a_long_line_is_said_a_few_sentences_at_a_time(self):
        said = self.perform([text(LONG)], sentences=20, name="line_002")
        self.assertEqual([words for words, _, _ in self.speaker.asked], pace.sentences(LONG, 20))
        self.assertEqual([seed for _, _, seed in self.speaker.asked], [500, 507, 514])
        self.assertEqual((said.text, said.take.spoken, said.take.status), (LONG, LONG, line.CLEAN))
        self.assertEqual(said.take.path.name, "line_002.wav")
        # A line of one sentence is the one take it always was.
        self.speaker.asked.clear()
        said = self.perform([text(LINE)], sentences=20, name="line_003")
        self.assertEqual((len(self.speaker.asked), said.take.path.name), (1, "line_003_a1.wav"))


if __name__ == "__main__":
    unittest.main()
