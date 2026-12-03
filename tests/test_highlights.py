"""Highlights: words into sentences, what is measured on them, and a stand-in model's picks put in order."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock


def words_of(lines):
    """Words from (speaker, start, text) lines, a word every 0.4 s from the start."""
    out = []
    for speaker, start, text in lines:
        for k, word in enumerate(text.split()):
            out.append({"start": round(start + 0.4 * k, 2), "end": round(start + 0.4 * k + 0.3, 2), "text": word,
                        "speaker": speaker})
    return out


TALK = words_of([
    ("VOICE1", 0.0, "Hey everyone, welcome back."),
    ("VOICE1", 3.0, "Thanks for having us."),
    ("VOICE2", 6.0, "Here is a claim: most databases are tested wrong?"),
    ("VOICE1", 10.0, "Really, why do you say that?"),
    ("VOICE2", 13.0, "Because nobody tests the migrations, only the code, and that is where it breaks."),
    ("VOICE2", 20.0, "We lost a whole week to one migration once."),
    ("VOICE1", 24.0, "Um, uh, so, um, yeah."),
    ("VOICE3", 27.0, "And then the pager went off at three in the morning and everyone laughed about it later."),
])


class Writer:
    """A stand-in model: answers from a script, in order, and keeps what it was asked."""

    name = "script"
    model = "scripted-1"

    def __init__(self, answers):
        self.answers, self.asked = [json.dumps(a) if not isinstance(a, str) else a for a in answers], []

    def reply(self, messages, *, limit=400):
        self.asked.append(messages[-1]["content"])
        yield self.answers.pop(0) if self.answers else "{}"


class Sentences(unittest.TestCase):
    def test_ended_by_a_stop_a_new_speaker_or_a_pause(self):
        from constructive_media import highlights

        said = highlights.sentences(TALK)
        self.assertEqual([s.speaker for s in said[:4]], ["VOICE1", "VOICE1", "VOICE2", "VOICE1"])
        self.assertEqual(said[2].text, "Here is a claim: most databases are tested wrong?")
        paused = highlights.sentences([{"start": 0, "end": 0.3, "text": "one", "speaker": "A"},
                                       {"start": 3, "end": 3.3, "text": "two", "speaker": "A"}])
        self.assertEqual(len(paused), 2)

    def test_what_is_measured_from_the_words(self):
        from constructive_media import highlights

        said = highlights.sentences(TALK)
        highlights.measure(said, None)
        self.assertTrue(said[2].signals["answered"])           # a question someone else answers
        self.assertFalse(said[3].signals["answered"] and said[4].speaker == said[3].speaker)
        self.assertGreater(said[6].signals["fillers"], 0.5)    # "Um, uh, so, um, yeah."

    def test_a_moment_is_whole_sentences_from_shortest_to_longest(self):
        from constructive_media import highlights

        said = highlights.sentences(TALK)
        first, last = highlights._fit(said, 2, 2, 10.0, 30.0)
        self.assertEqual(first, 2)
        self.assertGreaterEqual(said[last].end - said[first].start, 10.0)
        first, last = highlights._fit(said, 0, len(said) - 1, 5.0, 12.0)
        self.assertLessEqual(said[last].end - said[first].start, 12.0)

    def test_a_clip_never_opens_on_a_yeah_and_starts_where_its_hook_does(self):
        from constructive_media import highlights

        said = highlights.sentences(words_of([
            ("VOICE1", 0.0, "Yeah."),
            ("VOICE2", 2.0, "yeah after you like to put it well what I found is ninety percent use Postgres."),
            ("VOICE2", 12.0, "And ninety percent of those don't know what RLS is."),
        ]))
        first, last = highlights._fit(said, 0, 2, 2.0, 30.0)
        self.assertEqual(first, 1)                             # "Yeah." passed over
        begins = highlights._hooked(said, first, "What I found is ninety percent use Postgres")
        self.assertEqual(begins, 2.0 + 0.4 * 8)                # the ninth word, "what"
        shown = highlights._shown(said, {"first": first, "last": last, "begins": begins, "title": "", "hook": "",
                                         "why": "", "score": 1, "sentiment": ""})
        self.assertTrue(shown["text"].startswith("VOICE2: what I found is ninety percent"))
        self.assertIsNone(highlights._hooked(said, first, "something nobody said here"))

    def test_words_kept_and_read_back(self):
        from constructive_media import highlights

        with tempfile.TemporaryDirectory() as folder:
            held = highlights.save_words(TALK, Path(folder) / "w.json")
            self.assertEqual(highlights.load_words(held), TALK)
            (Path(folder) / "list.json").write_text(json.dumps(TALK[:3]))
            self.assertEqual(len(highlights.load_words(Path(folder) / "list.json")), 3)
            for broken in ("nowhere.json", "garbled.json"):
                with self.subTest(broken=broken), self.assertRaises(highlights.HighlightError):
                    if broken == "garbled.json":
                        (Path(folder) / broken).write_text("{not json")
                    highlights.load_words(Path(folder) / broken)
            (Path(folder) / "bad.json").write_text(json.dumps([{"text": "x"}]))
            with self.assertRaises(highlights.HighlightError):
                highlights.load_words(Path(folder) / "bad.json")


class Found(unittest.TestCase):
    def pick(self, answers, **how):
        from constructive_media import highlights

        self.writer = Writer(answers)
        return highlights.find(None, words=TALK, writer=self.writer, shortest=5.0, longest=30.0, **how)

    def test_the_models_picks_in_order_with_the_brief_and_the_people(self):
        told = self.pick([
            {"moments": [
                {"from": 3, "to": 5, "title": "Tested wrong", "hook": "Most databases are tested wrong",
                 "why": "a bold claim, then the reason", "score": 7, "sentiment": "provocative"},
                {"from": 8, "to": 8, "title": "The pager", "hook": "and then the pager went off", "why": "a story",
                 "score": 6, "sentiment": "funny"},
                {"from": 1, "to": 2, "title": "Hello", "hook": "welcome", "why": "", "score": 2, "sentiment": "warm"},
                {"from": "x", "to": 2},
            ]},
            {"scores": {"1": 9, "2": 5, "3": 1}, "characters": {"VOICE1": "the host", "VOICE2": "a skeptic"}},
        ], count=2, brief="the strongest claims about testing")
        self.assertEqual([m["title"] for m in told["highlights"]], ["Tested wrong", "The pager"])
        first = told["highlights"][0]
        self.assertEqual(first["start"], 7.6)                   # where its hook, "Most databases...", is said
        self.assertTrue(first["text"].startswith("VOICE2: most databases are tested wrong?"))
        self.assertEqual(first["speakers"], ["VOICE2", "VOICE1"])
        self.assertTrue(first["signals"]["answered"])
        self.assertEqual(told["characters"]["VOICE2"], "a skeptic")
        self.assertEqual(told["model"], "scripted-1")
        self.assertIn("the strongest claims about testing", self.writer.asked[0])
        self.assertIn("[question, answered]", self.writer.asked[0])

    def test_what_someone_asked_not_to_be_used_is_never_sent_or_picked(self):
        from constructive_media import highlights

        talk = TALK + words_of([("VOICE2", 40.0, "This next bit is off the record, okay."),
                                ("VOICE2", 44.0, "The secret roadmap ships in March.")])
        writer = Writer([{"moments": [{"from": 10, "to": 10, "title": "Secret", "hook": "", "why": "",
                                       "score": 10, "sentiment": ""}]}, {"scores": {}}])
        told = highlights.find(None, words=talk, writer=writer, shortest=2.0, longest=30.0)
        self.assertNotIn("secret roadmap", writer.asked[0].lower())
        self.assertIn("held back", writer.asked[0])
        self.assertEqual(told["highlights"], [])

    def test_a_hook_in_the_next_sentence_starts_the_moment_there(self):
        told = self.pick([{"moments": [{"from": 2, "to": 5, "title": "Tested wrong",
                                        "hook": "most databases are tested wrong", "why": "", "score": 7,
                                        "sentiment": ""}]}, {"scores": {}}])
        first = told["highlights"][0]
        self.assertEqual(first["start"], 7.6)
        self.assertTrue(first["text"].startswith("VOICE2: most databases"), first["text"])

    def test_every_moment_keeps_to_the_limits_after_its_hook(self):
        from constructive_media import highlights

        said = highlights.sentences(words_of([("A", 0.0, " ".join(["word"] * 100) + "."),
                                              ("A", 45.0, "Short one here.")]))
        last, ends = highlights._within(said, 0, 0, None, 5.0, 20.0)      # one 40 s sentence, cut at a word
        self.assertEqual(last, 0)
        self.assertLessEqual(ends, 20.0)
        self.assertIsNone(highlights._within(said, 1, 1, None, 20.0, 60.0))  # too short, nothing after it
        told = self.pick([{"moments": [{"from": 1, "to": 1, "title": "Hello", "hook": "", "why": "", "score": 9,
                                        "sentiment": ""}]}, {"scores": {}}], )
        for moment in told["highlights"]:
            self.assertGreaterEqual(moment["end"] - moment["start"], 5.0)

    def test_the_hook_is_looked_for_only_inside_the_clip(self):
        from constructive_media import highlights

        said = highlights.sentences(TALK)
        self.assertIsNone(highlights._hooked(said, 2, "Really, why do you say that?", last=2))
        self.assertIsNotNone(highlights._hooked(said, 2, "Really, why do you say that?", last=3))

    def test_a_moment_is_never_widened_into_what_was_held_back(self):
        from constructive_media import highlights

        talk = words_of([("A", 0.0, "Here is the big claim about databases right now."),
                         ("B", 5.0, "That part is off the record, okay."), ("B", 9.0, "The secret is March.")])
        told = highlights.find(None, words=talk, shortest=8.0, longest=30.0, writer=Writer([
            {"moments": [{"from": 1, "to": 1, "title": "Claim", "hook": "the big claim about databases",
                          "why": "", "score": 9, "sentiment": ""}]}, {"scores": {}}]))
        self.assertEqual(told["highlights"], [])
        self.assertNotIn("March", json.dumps(told))

    def test_a_moment_cut_at_a_word_shows_only_its_words(self):
        from constructive_media import highlights

        said = highlights.sentences(words_of([("A", 0.0, " ".join(f"w{k}" for k in range(100)) + ".")]))
        last, ends = highlights._within(said, 0, 0, None, 5.0, 20.0)
        moment = {"first": 0, "last": last, "begins": None, "ends": ends, "title": "", "hook": "", "why": "",
                  "score": 1, "sentiment": ""}
        shown = highlights._shown(said, moment)
        self.assertNotIn("w99", shown["text"])
        self.assertNotIn("w99", "\n".join(highlights._clipped(said, moment)))

    def test_overlapping_picks_keep_the_better(self):
        told = self.pick([
            {"moments": [{"from": 3, "to": 5, "title": "A", "hook": "", "why": "", "score": 8, "sentiment": ""},
                         {"from": 3, "to": 6, "title": "B", "hook": "", "why": "", "score": 6, "sentiment": ""}]},
            {"scores": {}},
        ])
        self.assertEqual([m["title"] for m in told["highlights"]], ["A"])

    def test_overlap_is_judged_in_time_not_in_sentences(self):
        from constructive_media import highlights

        said = highlights.sentences(words_of([("VOICE2", 0.0, " ".join(["word"] * 60) + "."),
                                              ("VOICE2", 30.0, "And a short one."), ("VOICE2", 33.0, "And another.")]))
        long_one = {"first": 0, "last": 0, "begins": None, "score": 9}
        inside = {"first": 0, "last": 2, "begins": 10.0, "score": 8}
        self.assertEqual(highlights._apart([long_one, inside], said), [long_one])

    def test_nothing_worth_cutting(self):
        told = self.pick([{"moments": []}])
        self.assertEqual(told["highlights"], [])

    def test_what_cannot_be_done_is_said(self):
        from constructive_media import highlights

        with self.assertRaises(highlights.HighlightError):
            highlights.find(None, words=[], writer=Writer([]))
        with self.assertRaises(highlights.HighlightError):
            highlights.find(None, words=TALK, writer=Writer([]), shortest=30, longest=10)
        with self.assertRaises(highlights.HighlightError):
            highlights.find(None, writer=Writer([]))

    def test_a_slow_model_is_said_to_be_still_going(self):
        from constructive_media import highlights

        class Slow(Writer):
            def reply(self, messages, *, limit=400):
                import time
                time.sleep(0.2)
                yield from super().reply(messages, limit=limit)

        said = []
        with mock.patch.object(highlights, "EVERY_S", 0.05):
            highlights.find(None, words=TALK, writer=Slow([{"moments": []}]), progress=said.append, shortest=5)
        self.assertTrue(any("the model is thinking" in line for line in said), said)


class Written(unittest.TestCase):
    def test_each_word_gets_the_voice_of_the_run_it_is_in(self):
        from constructive_media import highlights
        from constructive_media.speakers import voices

        word = lambda t, s, e: SimpleNamespace(text=t, start=s, end=e)  # noqa: E731
        segments = [SimpleNamespace(start=0.0, end=2.0, text="Is it? Yes.",
                                    words=(word("Is", 0.0, 0.3), word("it?", 0.4, 0.7), word("Yes.", 1.5, 1.8))),
                    SimpleNamespace(start=3.0, end=4.0, text="Okay then", words=())]
        listens = SimpleNamespace(transcribe=lambda path, language="en": segments)
        with mock.patch.object(voices, "lay", lambda spans: ([], [])), \
                mock.patch.object(voices, "cuts", lambda *a, **k: []), \
                mock.patch.object(voices, "tell", lambda *a, **k: SimpleNamespace(voices=[1, 2], spoken_by=[0, 1])), \
                mock.patch.object(voices, "by_word", lambda *a, **k: [
                    [(0, 0.0, 0.7, "Is it?"), (1, 1.5, 1.8, "Yes.")], [(1, 3.0, 4.0, "Okay then")]]):
            words = highlights.transcribe_words("talk.wav", transcriber=listens, embedder=object())
        self.assertEqual([(w["text"], w["speaker"]) for w in words],
                         [("Is", "VOICE1"), ("it?", "VOICE1"), ("Yes.", "VOICE2"), ("Okay then", "VOICE2")])


class Command(unittest.TestCase):
    def test_a_ranked_list_from_kept_words(self):
        from constructive_media import highlights, text
        from constructive_media.cli import main

        writer = Writer([{"moments": [{"from": 3, "to": 5, "title": "Tested wrong", "hook": "Most are tested wrong",
                                       "why": "a claim", "score": 7, "sentiment": "bold"}]},
                         {"scores": {"1": 8}, "characters": {"VOICE2": "a skeptic"}}])
        with tempfile.TemporaryDirectory() as folder:
            clip = Path(folder) / "talk.wav"
            clip.write_bytes(b"not read")
            kept = highlights.save_words(TALK, Path(folder) / "words.json")
            out, err = io.StringIO(), io.StringIO()
            with mock.patch.object(text, "writer", lambda *a, **k: writer), \
                    mock.patch.object(highlights, "_sound", lambda *a, **k: None), \
                    redirect_stdout(out), redirect_stderr(err):
                code = main(["highlights", str(clip), "--words", str(kept), "--shortest", "5", "--longest", "30",
                             "--out", str(Path(folder) / "picks.json")])
            self.assertEqual(code, 0)
            self.assertIn("Tested wrong", out.getvalue())
            self.assertIn("VOICE2: a skeptic", out.getvalue())
            self.assertEqual(json.loads((Path(folder) / "picks.json").read_text())["highlights"][0]["title"],
                             "Tested wrong")
            code = main(["highlights", str(Path(folder) / "none.wav")])
            self.assertEqual(code, 1)


if __name__ == "__main__":
    unittest.main()
