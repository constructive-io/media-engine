"""A second hearing: where two hearings of one stretch disagree."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from constructive_media.transcription import again

from .support import make_tone, needs_ffmpeg
from .test_cli import run


def words(*said, start=0.0, step=0.5):
    """Made-up words, one every `step` seconds from `start`, each 0.4 long."""
    return [{"start": round(start + k * step, 3), "end": round(start + k * step + 0.4, 3), "text": word}
            for k, word in enumerate(said)]


class Ears:
    """A stand-in recogniser: it hears the words it is given, each half a second apart, from the start of the file."""

    name, model = "stand-in", "made-up-big"

    def __init__(self, *said):
        self.said, self.heard = said, []

    def transcribe(self, audio, *, language="en", prompt=None):
        from constructive_media.transcription import Segment, Word

        self.heard.append(Path(audio))
        timed = tuple(Word(0.5 * k, 0.5 * k + 0.4, " " + word, 0.9) for k, word in enumerate(self.said))
        return [Segment(0.0, 0.5 * len(self.said), " ".join(self.said), timed)]


class Compare(unittest.TestCase):
    def test_a_word_heard_two_ways_is_one_place_with_its_time(self):
        first = words("the", "array", "bounds", "are", "checked.", start=10)
        second = words("the", "era", "bounds", "are", "checked.", start=10)
        self.assertEqual(again.compare(first, second),
                         [{"start": 10.5, "end": 10.9, "first": "array", "second": "era"}])

    def test_spelling_case_punctuation_and_numbers_written_another_way_are_no_difference(self):
        first = words("Ninety", "percent", "of", "them,", "the", "Fortune", "five", "hundred.")
        second = words("90%", "of", "them", "The", "Fortune", "500")
        self.assertEqual(again.compare(first, second), [])

    def test_a_word_one_hearing_missed_is_timed_by_the_other(self):
        first = words("we", "cut", "it", start=4)
        second = words("we", "cut", "it", "off", start=4)
        self.assertEqual(again.compare(first, second), [{"start": 5.5, "end": 5.9, "first": "", "second": "off"}])
        self.assertEqual(again.compare(second, first), [{"start": 5.5, "end": 5.9, "first": "off", "second": ""}])

    def test_places_close_together_are_one_to_listen_to(self):
        first = words("a", "red", "big", "bus", "went", "by", "slowly", "today", step=0.3)
        second = words("a", "bed", "big", "bass", "went", "by", "slowly", "to", "day", step=0.3)
        found = again.compare(first, second)
        self.assertEqual(found[0], {"start": 0.3, "end": 1.3, "first": "red big bus", "second": "bed big bass"})
        self.assertEqual(len(found), 2)
        self.assertEqual((found[1]["first"], found[1]["second"]), ("today", "to day"))

    def test_nothing_heard_either_time_agrees(self):
        self.assertEqual(again.compare([], []), [])
        self.assertEqual(len(again.compare(words("hello"), [])), 1)

    def test_a_stretch_of_a_words_file(self):
        kept = words("one", "two", "three", "four")
        self.assertEqual([w["text"] for w in again.within(kept, 0.5, 1.5)], ["two", "three"])
        self.assertEqual(len(again.within(kept, None, None)), 4)


class Built(unittest.TestCase):
    def test_another_recogniser_is_built_with_the_model_asked_for_and_the_setting_is_left_as_it_was(self):
        key = "CONSTRUCTIVE_MEDIA_MODEL_TRANSCRIPTION"
        with mock.patch.dict(os.environ, {key: "small"}):
            self.assertEqual(again.another(model="medium").model, "medium")
            self.assertEqual(os.environ[key], "small")
            self.assertEqual(again.another().model, "small")
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop(key, None)
            again.another(model="medium")
            self.assertNotIn(key, os.environ)


@needs_ffmpeg
class Heard(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.here = Path(scratch.name)
        self.recording = make_tone(self.here / "talk.wav", 6.0)

    def test_a_stretch_is_heard_on_its_own_and_timed_from_the_start_of_the_recording(self):
        ears = Ears("hello", "there")
        found = again.heard(self.recording, transcriber=ears, start=2.0, end=4.0)
        self.assertEqual([(w["text"], w["start"]) for w in found], [("hello", 2.0), ("there", 2.5)])
        self.assertNotEqual(ears.heard[0], self.recording)    # a piece cut from it

    def test_the_command_lists_where_the_hearings_disagree(self):
        from constructive_media import captions

        captions.save_words(words("the", "array", "bounds", start=2.0), self.here / "talk.words.json")
        ears = Ears("the", "era", "bounds")
        with mock.patch.object(again, "another", return_value=ears) as built:
            status, out, err = run("hear-again", str(self.recording), "--model", "large-v3", "--from", "2",
                                   "--to", "4", "--save-words", str(self.here / "again.words.json"))
        self.assertEqual((status, err), (0, ""))
        built.assert_called_once_with(None, model="large-v3")
        self.assertIn("0:02.50-0:02.90  first: array  |  second: era", out)
        self.assertIn("1 place the two hearings disagree on; 3 words heard first (talk.words.json, kept before), "
                      "3 the second time", out)
        self.assertEqual([w["text"] for w in captions.load_words(self.here / "again.words.json")],
                         ["the", "era", "bounds"])

    def test_a_cleaner_copy_is_heard_the_second_time_and_json_says_so(self):
        cleaner = make_tone(self.here / "voice.wav", 6.0)
        first, second = Ears("we", "shipped", "it"), Ears("we", "shipped", "it")
        with mock.patch.object(again, "another", return_value=second), \
                mock.patch("constructive_media.transcription.transcriber", return_value=first):
            status, out, _ = run("hear-again", str(self.recording), "--with", str(cleaner), "--json")
        self.assertEqual(status, 0)
        told = json.loads(out)
        self.assertEqual(told["disagree"], [])
        self.assertEqual(told["first"], {"words": 3, "from": "heard now"})
        self.assertEqual(told["second"]["file"], str(cleaner.resolve()))
        self.assertEqual((first.heard, second.heard), ([self.recording], [cleaner]))

    def test_what_is_asked_wrong_is_said(self):
        for asked, said in (([], "say what hears it the second time"),
                            (["--with", str(self.here / "none.wav")], "no such file"),
                            (["--model", "medium", "--from", "4", "--to", "2"], "comes before")):
            with self.subTest(asked=asked):
                status, _, err = run("hear-again", str(self.recording), *asked)
                self.assertEqual(status, 2)
                self.assertIn(said, err)
