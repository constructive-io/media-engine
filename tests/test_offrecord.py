"""Words that say what follows is not for everyone, looked for in text and in timed words."""

import importlib.util
import unittest

HAVE_NUMPY = importlib.util.find_spec("numpy") is not None


class Phrases(unittest.TestCase):
    def test_each_phrase_is_found_however_it_is_said(self):
        from constructive_media import offrecord

        said = {
            "This part is off the record.": "off the record",
            "A little secret: we don’t talk about this publicly, but": "don't talk about this publicly",
            "We do not talk about it in public yet.": "don't talk about this publicly",
            "Just between you and me, it was late.": "between us",
            "Please don't share this with anyone.": "don't share this",
            "The new engine is not public yet.": "not public yet",
            "It hasn't been announced yet.": "not public yet",
            "Keep this quiet for a week.": "keep this quiet",
            "We are under NDA with them.": "under NDA",
            "That's strictly confidential.": "confidential",
        }
        for text, phrase in said.items():
            with self.subTest(text=text):
                self.assertEqual([found.phrase for found in offrecord.found(text)], [phrase])

    def test_plain_talk_is_not_flagged(self):
        from constructive_media import offrecord

        for text in ("The gap between us and the others is small.", "Confidential computing is a field of its own.",
                     "We talk about this publicly all the time.", "The record shows it shipped in the spring."):
            with self.subTest(text=text):
                self.assertEqual(offrecord.found(text), [])

    def test_in_timed_words_it_says_when(self):
        from constructive_media import offrecord

        words = [{"start": k * 0.5, "end": k * 0.5 + 0.4, "text": w}
                 for k, w in enumerate("So, and this is off the record, Quillstore ships in May.".split())]
        found = offrecord.found_in_words(words)
        self.assertEqual(len(found), 1)
        self.assertEqual((found[0].start, found[0].end), (2.0, 3.4))

    @unittest.skipUnless(HAVE_NUMPY, "numpy is needed")
    def test_media_fillers_notes_it_in_the_words_kept(self):
        from constructive_media.fillers.pipeline import _off_record
        from constructive_media.fillers.transcript import Token

        tokens = [Token("word", k * 0.5, k * 0.5 + 0.4, w) for k, w in enumerate("We don't share this widely.".split())]
        self.assertEqual(len(_off_record(tokens, set())), 1)
        self.assertEqual(_off_record(tokens, {1}), [])          # the words taken out are not said


class InWordsAsInText(unittest.TestCase):
    def test_do_not_and_is_not_said_as_two_words_are_found_in_timed_words(self):
        from constructive_media import offrecord

        for text in ("Please do not share this with anyone.", "The engine is not public yet.",
                     "We cannot talk about it in public."):
            with self.subTest(text=text):
                words = [{"start": k * 0.5, "end": k * 0.5 + 0.4, "text": w} for k, w in enumerate(text.split())]
                self.assertEqual([f.phrase for f in offrecord.found_in_words(words)],
                                 [f.phrase for f in offrecord.found(text)])
                self.assertTrue(offrecord.found_in_words(words))
