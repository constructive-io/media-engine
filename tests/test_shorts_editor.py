"""The editor: a text model choosing each short's sentences, and everything that keeps it in its place.

No model runs here. A stand-in writer answers as each test tells it to, and one test points the real client at a
small server on this machine (`test_text.Served`).
"""

import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from .support import HAVE_FFMPEG, make_video
from .test_text import Served

HAVE_PIL = importlib.util.find_spec("PIL") is not None


def line(who, start, end, text):
    return {"who": who, "start": start, "end": end, "text": text}


# Each line one sentence. What GUEST says from 24.2 s to 40 s is said off the record.
TALK = [
    line("HOST", 0.0, 6.0, "Thanks so much for having me here today."),
    line("GUEST", 6.2, 14.0, "We spent forty thousand dollars a month on servers nobody used."),
    line("GUEST", 14.2, 22.0, "So we turned half of them off in one weekend."),
    line("HOST", 22.2, 24.0, "Yeah."),
    line("GUEST", 24.2, 32.0, "This is off the record, but the vendor never noticed a thing."),
    line("GUEST", 32.2, 40.0, "The bill dropped by half the very next month."),
    line("HOST", 40.2, 48.0, "Why did nobody catch that any sooner?"),
    line("GUEST", 48.2, 58.0, "Because every team thought another team owned the servers."),
    line("GUEST", 58.2, 66.0, "And so that was the end of the story for us."),
]


class Writer:
    """A stand-in text model: answers with what it is given, and keeps what it was asked."""

    name = "stand-in"

    def __init__(self, *answers, model="made-up-editor"):
        self.answers, self.asked, self.model = list(answers), [], model

    def write(self, prompt, *, limit=200, as_json=False):
        self.asked.append(prompt)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        answer = answer(prompt) if callable(answer) else answer
        return answer if isinstance(answer, str) else json.dumps(answer)


def shown():
    from constructive_media.shorts import editor, off_record, sentences

    found = sentences(TALK)
    return editor.numbered(found, off_record(found)), found


def n(listing, start):
    """The number of the sentence that starts with these words."""
    return next(s["n"] for s in listing if s["text"].startswith(start))


class Shown(unittest.TestCase):
    def test_sentences_are_numbered_without_what_was_said_off_the_record(self):
        from constructive_media.shorts import editor

        listing, _ = shown()
        texts = [s["text"] for s in listing]
        self.assertEqual([s["n"] for s in listing], list(range(len(listing))))
        self.assertFalse([t for t in texts if "vendor" in t or "bill dropped" in t])
        self.assertIn("Why did nobody catch that any sooner?", texts)
        self.assertFalse(next(s for s in listing if s["text"] == "Yeah.")["opens"])
        self.assertTrue(next(s for s in listing if s["text"].startswith("We spent"))["opens"])
        prompt = editor.asked(listing, 2, 20, 40)
        self.assertNotIn("vendor", prompt)
        self.assertIn("[3] 0:22.2 (1.8 s) HOST: Yeah. (no opening)", prompt)
        self.assertIn("4 or fewer", prompt)        # two wanted, and two more to stand in

    def test_a_long_listing_is_read_in_pieces_that_overlap(self):
        from constructive_media.shorts import editor

        many = [{"n": k, "at": k, "start": 10.0 * k, "end": 10.0 * k + 9, "who": "HOST",
                 "text": f"Sentence number {k} is said here and it runs on for a while.", "opens": True}
                for k in range(60)]
        pieces = editor.parts(many, budget=1200, overlap=25)
        self.assertGreater(len(pieces), 2)
        self.assertEqual(pieces[0][0]["n"], 0)
        self.assertEqual(pieces[-1][-1]["n"], 59)
        for one, other in zip(pieces, pieces[1:]):
            self.assertLessEqual(len(editor.listed(one)), 1200)
            self.assertLess(other[0]["n"], one[-1]["n"])          # they overlap
            self.assertGreater(other[0]["n"], one[0]["n"])        # and move on


class Answers(unittest.TestCase):
    def test_spans_are_read_however_they_are_written_and_the_rest_is_left_out(self):
        from constructive_media.shorts import editor

        found = editor.proposals(json.dumps({"shorts": [
            {"title": "  The  bill ", "spans": [[4, 2], "5-6", {"from": 7, "to": 8}, 9], "strength": "8",
             "why": "a number first", "hook": "forty thousand dollars"},
            {"title": "no spans"}, {"spans": [["a", "b"]]}, "not a short"]}))
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0]["spans"], [(2, 4), (5, 6), (7, 8)])          # three at most, each in order
        self.assertEqual((found[0]["title"], found[0]["strength"]), ("The bill", 8.0))
        for nothing in (None, "", "I would rather not.", '{"picks": [1, 2]}', '{"shorts": "two"}'):
            with self.subTest(reply=nothing):
                self.assertEqual(editor.proposals(nothing), [])

    def test_shorts_are_found_wherever_a_model_puts_them(self):
        from constructive_media.shorts import editor

        short = {"title": "The bill", "spans": [[2, 4]]}
        for reply in (json.dumps({"clips": [short]}),                      # another name for the list
                      json.dumps({"short": short}),                        # one short, not in a list
                      json.dumps(short),                                   # one short on its own
                      json.dumps([short]),                                 # a list on its own
                      "```json\n" + json.dumps({"shorts": [short]}) + "\n```",
                      '{"shorts": [' + json.dumps(short) + ', {"title": "Cut off", "spans": [[5,'):   # cut off
            with self.subTest(reply=reply):
                self.assertEqual([(p["title"], p["spans"]) for p in editor.proposals(reply)], [("The bill", [(2, 4)])])
        # Every short written whole is read, not only the first: from a list on its own, and from an answer cut off.
        other = {"title": "The servers", "spans": [[6, 8]]}
        for reply in (json.dumps([short, other]),
                      '{"shorts": [' + json.dumps(short) + ", " + json.dumps(other) + ', {"title": "Cut off", "spa'):
            with self.subTest(reply=reply):
                self.assertEqual([p["title"] for p in editor.proposals(reply)], ["The bill", "The servers"])
        # A span written alone: a pair of numbers is its first and last, not two spans of one sentence each.
        for spans in ([2, 4], "2-4", {"from": 2, "to": 4}, {"first": 2, "last": 4}):
            with self.subTest(spans=spans):
                self.assertEqual(editor.proposals(json.dumps({"shorts": [{"spans": spans}]}))[0]["spans"], [(2, 4)])
        # One short on its own that names its first and last sentence, with no list of spans.
        self.assertEqual(editor.proposals('{"title": "The bill", "first": 2, "last": 4}')[0]["spans"], [(2, 4)])
        # `start` and `end` are as likely seconds as sentences: not read as numbers.
        self.assertEqual(editor.proposals(json.dumps({"shorts": [{"spans": [{"start": 2, "end": 4}]}]})), [])
        self.assertEqual(editor.proposals(json.dumps({"shorts": [{"first": 2, "last": 4}]}))[0]["spans"], [(2, 4)])
        self.assertEqual(editor.proposals(json.dumps({"shorts": [{"spans": [4, 2]}]}))[0]["spans"], [(4, 4), (2, 2)])
        # Its sentences named one by one: each run of numbers that follow one another is a span.
        self.assertEqual(editor.proposals(json.dumps({"shorts": [{"sentences": [3, 4, 5, 9, 10]}]}))[0]["spans"],
                         [(3, 5), (9, 10)])
        self.assertEqual(editor.proposals(json.dumps({"shorts": [{"sentences": [3, 9]}]}))[0]["spans"],
                         [(3, 3), (9, 9)])                             # two sentences, not all from 3 to 9

    def test_why_an_answer_holds_no_short_is_told_without_repeating_it(self):
        from constructive_media.shorts import editor

        for reply, reason, said in (
                (None, editor.BLANK, "an empty answer"), ("  \n", editor.BLANK, "an empty answer"),
                ('{"shorts": []}', editor.CHOSE_NONE, "it chose no short"),
                ("{}", editor.CHOSE_NONE, "an empty JSON object"),
                ("I would rather not say.", editor.UNREAD, "no JSON object in its answer"),
                ('{"shorts": [{"title": "Cut', editor.UNREAD, "its JSON could not be read, or was cut off"),
                ('{"answer": "none", "secret": 1}', editor.UNREAD, "no shorts in it (it holds answer, secret)"),
                ('{"shorts": [{"title": "No spans"}]}', editor.UNREAD, "its shorts name no spans that can be read")):
            with self.subTest(reply=reply):
                self.assertEqual(editor.proposals(reply), [])
                kind, told = editor.unusable(reply)
                self.assertEqual(kind, reason)
                self.assertIn(said, told)
                self.assertNotIn("rather not", told)

    def test_a_model_that_thinks_aloud_is_read_for_its_answer(self):
        from constructive_media.shorts import editor

        reply = ('We must answer as {"shorts": [...]}. Maybe {"spans": [[1, 1]]}? No, longer.\n'
                 '{"shorts": [{"title": "Draft", "spans": [[1, 1]]}]}\nBetter:\n'
                 '{"shorts": [{"title": "Final", "spans": [[1, 2]]}]}')
        self.assertEqual([p["title"] for p in editor.proposals(reply)], ["Final"])

    def test_shorts_written_by_number(self):
        from constructive_media.shorts import editor

        self.assertEqual([p["spans"] for p in editor.spans_said("12-15, 3-4; 40-48;;")], [[(12, 15), (3, 4)], [(40, 48)]])


class Made(unittest.TestCase):
    def made(self, spans, *, shortest=10.0, longest=40.0, taken=()):
        from constructive_media.shorts import editor

        listing, found = shown()
        proposal = {"title": "A short", "spans": [(n(listing, a), n(listing, b)) for a, b in spans], "why": "why",
                    "hook": None, "strength": 7.0}
        return editor.made(proposal, listing, found, TALK, shortest=shortest, longest=longest, taken=taken,
                           by="made-up-editor")

    def test_spans_in_the_order_chosen_opening_on_a_later_line(self):
        short, told = self.made([("Why did nobody", "Because every"), ("We spent", "So we turned")])
        self.assertEqual(told, "")
        self.assertEqual([(s["start"], s["end"]) for s in short["spans"]], [(40.2, 58.0), (6.2, 22.0)])
        self.assertEqual(short["lines"][0]["text"], "Why did nobody catch that any sooner?")
        self.assertAlmostEqual(short["seconds"], 33.6)
        self.assertEqual((short["start"], short["end"]), (6.2, 58.0))
        self.assertIn("edited by made-up-editor", short["why"])

    def test_a_span_across_what_was_not_shown_is_cut_there(self):
        short, _ = self.made([("So we turned", "Why did nobody")], shortest=5)
        self.assertEqual([(s["start"], s["end"]) for s in short["spans"]], [(14.2, 24.0), (40.2, 58.0)])   # on to the answer
        for span in short["spans"]:
            self.assertFalse(span["start"] < 40.0 and 24.2 < span["end"])      # nothing off the record

    def test_it_never_opens_on_a_reply(self):
        short, told = self.made([("Yeah.", "Because every")], shortest=5)
        self.assertEqual(short["lines"][0]["text"], "Why did nobody catch that any sooner?")
        self.assertIn('dropped its opening "Yeah."', told)

    def test_too_long_loses_its_end_too_short_runs_on_and_spans_side_by_side_are_one(self):
        short, told = self.made([("We spent", "Yeah.")], shortest=5, longest=12)
        self.assertEqual([line["text"][:8] for line in short["lines"]], ["We spent"])
        self.assertIn("cut 2 sentences from its end", told)
        short, told = self.made([("Why did nobody", "Why did nobody")], shortest=15)
        self.assertEqual(len(short["lines"]), 2)
        self.assertIn("ran on 1 sentence", told)
        short, _ = self.made([("We spent", "We spent"), ("So we turned", "So we turned")])
        self.assertEqual(len(short["spans"]), 1)

    def test_it_does_not_end_on_a_question_left_hanging(self):
        short, told = self.made([("So we turned", "So we turned"), ("Why did nobody", "Why did nobody")], shortest=10)
        self.assertEqual(short["lines"][-1]["text"], "Because every team thought another team owned the servers.")
        self.assertIn("ran on to the answer", told)
        short, told = self.made([("We spent", "So we turned"), ("Why did nobody", "Why did nobody")], shortest=10,
                                longest=25)
        self.assertEqual(short["lines"][-1]["text"], "So we turned half of them off in one weekend.")
        self.assertIn("left out the question it ended on", told)

    def test_numbers_far_out_of_range_and_spans_that_play_a_moment_twice(self):
        from constructive_media.shorts import editor

        listing, found = shown()
        short, _ = editor.made({"spans": [(0, 10 ** 12)]}, listing, found, TALK, shortest=5, longest=200)
        self.assertEqual(short["lines"][0]["text"], "Thanks so much for having me here today.")
        talk = [line("HOST", 0.0, 10.0, "The first version shipped with no tests at all."),
                line("GUEST", 2.0, 12.0, "Nobody on the team had ever written one before."),
                line("HOST", 12.5, 30.0, "So we wrote them all in one long weekend and it worked.")]
        from constructive_media.shorts import sentences

        found = sentences(talk)
        listing = editor.numbered(found)
        short, told = editor.made({"spans": [(1, 1), (0, 0), (2, 2)]}, listing, found, talk, shortest=5, longest=60)
        self.assertEqual(len(short["spans"]), 2)
        self.assertIn("plays again what an earlier span plays", told)

    def test_a_number_from_outside_its_ask_is_not_used(self):
        from constructive_media.shorts import editor

        listing, found = shown()
        short, told = editor.made({"spans": [(1, 2)], "scope": {5, 6}}, listing, found, TALK, shortest=5, longest=40)
        self.assertIsNone(short)

    def test_what_cannot_be_used_is_not(self):
        from constructive_media.shorts import editor

        short, told = self.made([("Because every", "And so")], shortest=30)
        self.assertIsNone(short)
        self.assertIn("under 30 s", told)
        short, told = self.made([("We spent", "So we turned")], taken=[(20.0, 30.0)])
        self.assertIsNone(short)
        self.assertIn("shares", told)
        listing, found = shown()
        short, told = editor.made({"spans": [(40, 50)]}, listing, found, TALK, shortest=5, longest=40)
        self.assertIsNone(short)


class Chosen(unittest.TestCase):
    def choose(self, by=None, count=2, **more):
        from constructive_media.shorts import editor

        notes = []
        more.setdefault("opening", False)        # the opening pass is tested on its own (Opened)
        picks, how = editor.choose(TALK, count, shortest=10, longest=40, by=by, progress=notes.append, **more)
        return picks, how, notes

    def test_the_editors_shorts_with_its_reasons(self):
        listing, _ = shown()
        writer = Writer({"shorts": [
            {"title": "Who owned the servers", "spans": [[n(listing, "Why did nobody"), n(listing, "Because every")],
                                                         [n(listing, "We spent"), n(listing, "So we turned")]],
             "why": "a question, then what it cost", "hook": "the question", "strength": 9},
            {"title": "Made up", "spans": [[40, 44]]}]})
        picks, how, said = self.choose(writer, count=1)
        self.assertEqual(len(writer.asked), 1)
        self.assertNotIn("vendor", writer.asked[0])
        (short,) = picks
        self.assertEqual((short["title"], short["by"], len(short["spans"])), ("Who owned the servers", "made-up-editor", 2))
        self.assertTrue(how["picked_by"].startswith("made-up-editor (a text model)"))
        self.assertEqual((how["asks"], how["editor"]), (1, "made-up-editor"))
        self.assertTrue(any("asking made-up-editor" in line for line in said))

    def test_with_too_few_of_its_own_the_rest_are_counted(self):
        listing, _ = shown()
        writer = Writer({"shorts": [{"title": "Who owned them", "spans": [[n(listing, "Why did nobody"),
                                                                           n(listing, "And so")]]}]})
        picks, how, _ = self.choose(writer, count=2)
        self.assertEqual([p.get("by") for p in picks], ["made-up-editor", None])
        self.assertIn("1 more picked by counting", " ".join(how["notes"]))
        self.assertFalse(picks[1]["start"] < picks[0]["end"] and picks[0]["start"] < picks[1]["end"])

    def test_without_an_editor_or_when_it_fails_the_picks_are_counted(self):
        from constructive_media.text import TextError

        counted, how, _ = self.choose(None)
        self.assertEqual((how["picked_by"], how["notes"]), ("counting (no model)", []))
        for answer, said in ((TextError("the text model at http://127.0.0.1:9/v1 did not answer"), "could not be asked"),
                             ("I would rather not say.", "nothing made-up-editor chose could be used"),
                             ({"shorts": [{"spans": [[99, 99]]}]}, "nothing made-up-editor chose")):
            with self.subTest(answer=answer):
                picks, how, _ = self.choose(Writer(answer))
                self.assertEqual(how["picked_by"], "counting (no model)")
                self.assertEqual(picks, counted)
                self.assertIn(said, " ".join(how["notes"]))

    def test_shorts_chosen_by_hand_by_number(self):
        listing, _ = shown()
        spans = f"{n(listing, 'Why did nobody')}-{n(listing, 'Because every')}, {n(listing, 'We spent')}"
        picks, how, _ = self.choose(None, count=1, spans=spans)
        self.assertEqual(how["picked_by"], "by hand, by number")
        self.assertEqual([s["start"] for s in picks[0]["spans"]], [40.2, 6.2])

    def test_a_long_recording_is_asked_in_pieces_strongest_first_and_no_more_than_allowed(self):
        from constructive_media.shorts import editor

        talk = [line("GUEST", 10.0 * k, 10.0 * k + 9, f"Point number {k} is a claim that stands up on its own.")
                for k in range(80)]
        def first(prompt):
            import re

            return int(re.search(r"^\[(\d+)\]", prompt, re.M)[1])

        writer = Writer(lambda p: {"shorts": [{"title": "weak", "spans": [[first(p), first(p) + 2]], "strength": 3}]},
                        lambda p: {"shorts": [{"title": "strong", "spans": [[first(p) + 1, first(p) + 3]], "strength": 9}]},
                        {"shorts": []})
        with mock.patch.object(editor, "MOST_ASKS", 2):
            picks, how = editor.choose(talk, 2, shortest=20, longest=40, by=writer, budget=1500, opening=False)
        self.assertEqual(len(writer.asked), 2)
        # A retry counts as an ask: the most asked in all is MOST_ASKS.
        from constructive_media.text import Spent

        retried = Writer(Spent("used all"), {"shorts": []})
        with mock.patch.object(editor, "MOST_ASKS", 2):
            editor.choose(talk, 2, shortest=20, longest=40, by=retried, budget=1500, opening=False)
        self.assertEqual(len(retried.asked), 2)
        self.assertEqual(how["asks"], 2)
        self.assertIn("read 2 of", " ".join(how["notes"]))
        self.assertEqual(picks[0]["title"], "strong")


# A setup said first, the claim a short should open on said later.
SETUP = [
    line("GUEST", 0.0, 8.0, "We started out in a small office a while back."),
    line("GUEST", 8.2, 16.0, "Our builds were slow and the bill kept growing every month."),
    line("GUEST", 16.2, 24.0, "You can't ship a table here unless it has a policy on it."),
    line("GUEST", 24.2, 32.0, "That rule came out of a long weekend of outages."),
    line("GUEST", 32.2, 40.0, "Now every team writes the policy before the table itself."),
]


class Opened(unittest.TestCase):
    def test_what_opens_a_short_well_is_counted(self):
        from constructive_media.shorts import editor

        claim, _ = editor.opening_score("You can't ship a table here unless it has a policy on it.")
        hedged, why = editor.opening_score("So I think there will probably be some other new products.")
        self.assertGreater(claim, hedged)
        self.assertIn("hedges: i think, probably", why)
        asked, _ = editor.opening_score("What would you build if the servers cost nothing?")
        tagged, _ = editor.opening_score("We moved the whole thing over to our own servers, right?")
        self.assertGreater(asked, tagged)                       # "…, right?" asks nothing
        self.assertEqual(editor.opening_score("You can't ship that.", opens=False)[0], -9.0)

    def test_counted_a_short_opens_on_its_claim_then_cuts_back_to_the_setup(self):
        from constructive_media.shorts import editor

        picks, how = editor.choose(SETUP, 1, shortest=30, longest=45)
        (short,) = picks
        self.assertEqual([(s["first"], s["last"]) for s in short["spans"]], [(2, 2), (0, 1), (3, 4)])
        self.assertEqual((short["by"], short["opening"]["by"], short["opening"]["from"]), ("counting", "counting", 0))
        self.assertTrue(short["title"].startswith("You can't ship a table"))
        self.assertIn("then cuts back", " ".join(short["told"]))
        self.assertIn("opens on [2]", " ".join(how["notes"]))
        self.assertEqual(how["openings"], 0)
        # Asked not to, or given by hand, the order is kept.
        kept, _ = editor.choose(SETUP, 1, shortest=30, longest=45, opening=False)
        self.assertNotIn("spans", kept[0])
        by_hand, _ = editor.choose(SETUP, 1, shortest=30, longest=45, spans="0-4")
        self.assertEqual([(s["first"], s["last"]) for s in by_hand[0]["spans"]], [(0, 4)])

    def test_cut_back_by_the_words_heard_each_span_keeps_its_own_side_of_the_room(self):
        from constructive_media.shorts import editor

        heard = []
        for l in SETUP:
            words = l["text"].split()
            step = (l["end"] - l["start"]) / len(words)
            heard += [{"start": l["start"] + k * step, "end": l["start"] + (k + 0.8) * step, "text": w}
                      for k, w in enumerate(words)]
        picks, _ = editor.choose(SETUP, 1, shortest=30, longest=45, heard=heard)
        spans = picks[0]["spans"]
        self.assertEqual([(s["first"], s["last"]) for s in spans], [(2, 2), (0, 1), (3, 4)])
        self.assertLessEqual(spans[1]["end"], spans[0]["start"])         # side by side, not played twice
        self.assertLessEqual(spans[0]["end"], spans[2]["start"])

    def test_a_claim_that_only_asks_to_be_agreed_with_may_open(self):
        from constructive_media.shorts import editor

        talk = [dict(l) for l in SETUP]
        talk[2]["text"] = "You can't ship a table here unless it has a policy on it, right?"
        picks, _ = editor.choose(talk, 1, shortest=30, longest=45)
        self.assertEqual(picks[0]["spans"][0]["first"], 2)
        talk[2]["text"] = "Why can't you ship a table here unless it has a policy on it?"
        picks, _ = editor.choose(talk, 1, shortest=30, longest=45)
        self.assertNotIn("opening", picks[0])                 # counting never moves a real question

    def test_a_strong_sentence_just_after_a_weak_opening_leaves_it_out(self):
        from constructive_media.shorts import editor, sentences

        found = sentences(SETUP)
        listing = editor.numbered(found)
        short, _ = editor.made({"spans": [(1, 4)]}, listing, found, SETUP, shortest=20, longest=45)
        moved, note, asked = editor.opened(short, listing, found, SETUP, shortest=20, longest=45)
        self.assertFalse(asked)
        self.assertEqual([(s["first"], s["last"]) for s in moved["spans"]], [(2, 4)])
        self.assertIn("leaving out [1]", note)

    def test_the_model_is_asked_what_opens_and_held_to_the_shorts_own_sentences(self):
        from constructive_media.shorts import editor

        writer = Writer({"shorts": [{"title": "Policies first", "spans": [[0, 4]], "strength": 8}]}, {"open": 3,
                        "why": "the outage story"})
        picks, how = editor.choose(SETUP, 1, shortest=30, longest=45, by=writer)
        self.assertEqual(len(writer.asked), 2)
        # The clue: the opening it has, and its own sentences only.
        self.assertIn('It now opens on [0]: "We started out in a small office', writer.asked[1])
        self.assertNotIn("SENTENCES:\n[5]", writer.asked[1])
        self.assertEqual(picks[0]["spans"][0]["first"], 3)
        self.assertEqual(picks[0]["opening"]["by"], "model")
        self.assertEqual(how["openings"], 1)
        # A number that is not one of its own, or one it may not open on, is not used: counting decides.
        for answer in ({"open": 42}, "no idea"):
            with self.subTest(answer=answer):
                writer = Writer({"shorts": [{"title": "Policies first", "spans": [[0, 4]]}]}, answer)
                picks, how = editor.choose(SETUP, 1, shortest=30, longest=45, by=writer)
                self.assertEqual(picks[0]["spans"][0]["first"], 2)
                self.assertEqual(picks[0]["opening"]["by"], "counting")
        # Keeping its opening is an answer too.
        writer = Writer({"shorts": [{"title": "Policies first", "spans": [[0, 4]]}]}, {"open": 0})
        picks, how = editor.choose(SETUP, 1, shortest=30, longest=45, by=writer)
        self.assertNotIn("opening", picks[0])
        self.assertIn("kept its opening", " ".join(how["notes"]))

    def test_no_more_than_opening_asks_in_a_run(self):
        from constructive_media.shorts import editor

        talk = [*SETUP, *({**l, "start": l["start"] + 50, "end": l["end"] + 50} for l in SETUP)]
        writer = Writer({"shorts": [{"title": "One", "spans": [[0, 4]]}, {"title": "Two", "spans": [[5, 9]]}]},
                        {"open": 2})
        with mock.patch.object(editor, "OPENING_ASKS", 1):
            picks, how = editor.choose(talk, 2, shortest=30, longest=45, by=writer)
        self.assertEqual((len(writer.asked), how["openings"]), (2, 1))
        self.assertEqual([p["spans"][0]["first"] for p in picks], [2, 7])      # the second, by counting


class Screen(unittest.TestCase):
    def test_what_is_on_screen_is_shown_beside_a_sentence_where_it_changes(self):
        from constructive_media.shorts import editor

        listing, _ = shown()
        listing[0]["screen"] = listing[1]["screen"] = "Every table has a policy"
        listing[2]["screen"] = "Thank you"
        said = editor.listed(listing[:3])
        self.assertEqual(said.count("(on screen: Every table has a policy)"), 1)
        self.assertIn("(on screen: Thank you)", said)

    def test_slides_are_read_for_the_editor_only_with_a_reader_that_is_here(self):
        from constructive_media.shorts import editor

        listing, _ = shown()
        reading = mock.Mock(text="Every  table\nhas a policy")
        with mock.patch("constructive_media.reading.frames.on_screen", return_value=[reading] * len(listing)) as read:
            said = editor.screen_of(listing, "talk.mp4", reader=mock.Mock(ready=lambda: True))
        self.assertEqual(listing[0]["screen"], "Every table has a policy")
        self.assertFalse(read.call_args.kwargs["kept_only"])
        self.assertIn("words on screen at", said)
        with mock.patch("constructive_media.reading.frames.on_screen", return_value=[None] * len(listing)) as read:
            said = editor.screen_of(listing, "talk.mp4", reader=mock.Mock(ready=lambda: True), most=2)
        self.assertTrue(read.call_args.kwargs["kept_only"])                    # past `most`, only what is kept
        self.assertIn("more than 2 are not read", said)
        said = editor.screen_of(listing, "talk.mp4", reader=mock.Mock(ready=lambda: False))
        self.assertIn("model is not here yet", said)

    def test_the_editor_reads_the_slides_given_to_it(self):
        from constructive_media.shorts import editor

        def screen(shown):
            for s in shown:
                s["screen"] = "Forty thousand a month"
            return "slides: read"

        listing, _ = shown()
        writer = Writer({"shorts": [{"title": "Servers", "spans": [[n(listing, "We spent"), n(listing, "So we turned")]]}]})
        picks, how = editor.choose(TALK, 1, shortest=10, longest=40, by=writer, screen=screen, opening=False)
        self.assertIn("(on screen: Forty thousand a month)", writer.asked[0])
        self.assertEqual(how["screen"], len(listing))


class Kept(unittest.TestCase):
    def test_only_what_was_read_before_is_given_when_asked_for_that(self):
        from constructive_media.reading import frames
        from constructive_media.settings import Settings

        with tempfile.TemporaryDirectory() as work:
            video = Path(work) / "talk.mp4"
            video.write_bytes(b"not read")
            reader = mock.Mock(name="r", model="m", recipe="")
            reader.name, reader.model = "made-up", "made-up-reader"
            settings = Settings.from_env({"CONSTRUCTIVE_MEDIA_WORK_DIR": work})
            self.assertEqual(frames.on_screen(video, [1.0, 2.0], reader=reader, settings=settings, kept_only=True),
                             [None, None])
            reader.read.assert_not_called()


class NotAsked(unittest.TestCase):
    """Sentences no short can be cut from are not shown to a model at all."""

    def some(self, *lengths, opens=True, apart=0.2):
        at, out = 0.0, []
        for k, length in enumerate(lengths):
            out.append({"n": k, "at": k, "start": at, "end": at + length, "who": "GUEST", "text": f"Point {k}.",
                        "opens": opens})
            at += length + apart
        return out

    def test_what_no_short_can_be_cut_from(self):
        from constructive_media.shorts import editor

        self.assertEqual(editor.unaskable(self.some(8, 8, 8), 20, 40), ("", ""))
        kind, said = editor.unaskable(self.some(0.4), 20, 40)
        self.assertEqual(kind, editor.TOO_LITTLE)
        self.assertIn("0.4 s to cut from in 1 sentence, under the 16.0 s", said)
        # A short is measured from its first word to its last, pauses and all: so is what there is to cut from.
        self.assertEqual(editor.cuttable(self.some(2, 2, 2, 2, 2, 2, apart=1.0)), 17.0)
        self.assertEqual(editor.unaskable(self.some(2, 2, 2, 2, 2, 2, apart=1.0), 20, 40)[0], "")
        # A pause is no break, however long: a span plays through it.
        self.assertEqual(editor.cuttable(self.some(4, 4, 4, 4, apart=4.0)), 28.0)
        self.assertEqual(editor.unaskable(self.some(4, 4, 4, 4, apart=4.0), 25, 30)[0], "")
        # What lies either side of a stretch cut already is not one run, and a short is three runs at most.
        apart = self.some(4, 4, 4, 4, 4, apart=60.0)
        cut = [(s["end"] + 1, s["end"] + 59) for s in apart[:-1]]
        self.assertEqual(editor.cuttable(apart, holes=cut), 12.0)
        self.assertEqual(editor.cuttable(apart, 1, cut), 4.0)
        self.assertEqual(editor.unaskable(apart, 20, 40, cut)[0], editor.TOO_LITTLE)
        # Nor is what lies either side of a sentence left out (said off the record), by their places.
        self.assertEqual(editor.cuttable([s for s in self.some(8, 8, 8, 8, 8) if s["at"] != 2]), 32.4)
        self.assertEqual(editor.cuttable([]), 0.0)
        # A sentence too long for any short is in none: beside two short ones it leaves too little, though it
        # is long, and though one of them may open a short.
        self.assertEqual(editor.unaskable(self.some(2, 55, 1), 20, 27)[0], editor.TOO_LITTLE)
        # Just under the shortest is still worth asking about (`SHORT_BY`), under four fifths of it is not.
        self.assertEqual(editor.unaskable(self.some(9, 8), 20, 40)[0], "")
        self.assertEqual(editor.unaskable(self.some(8, 7), 20, 40)[0], editor.TOO_LITTLE)
        self.assertEqual(editor.unaskable(self.some(8, 8, 8, opens=False), 20, 40)[0], editor.NO_OPENING)
        self.assertEqual(editor.unaskable(self.some(120, 90), 20, 40)[0], editor.TOO_LONG)
        self.assertEqual(editor.unaskable([], 20, 40)[0], editor.TOO_LITTLE)

    def test_a_model_that_chose_nothing_is_asked_once_more_and_shown_a_run_that_fits(self):
        from constructive_media.shorts import editor

        talk = [line("GUEST", 10.0 * k, 10.0 * k + 9, f"Point number {k} is a claim that stands up on its own.")
                for k in range(8)]
        self.assertEqual(editor.fits(self.some(8, 8, 8, 8), 20, 30), (0, 2, 24))
        self.assertIsNone(editor.fits(self.some(8, 8, 8, 8, opens=False), 20, 30))
        gone = self.some(8, 8, 8, 8, apart=10.0)                      # nothing runs on across what was cut away
        self.assertIsNone(editor.fits(gone, 20, 30, [(s["end"] + 1, s["end"] + 9) for s in gone]))
        # A reply spoken over a long sentence ends before it does: the run ends when the last of them ends.
        over = self.some(25, 2)
        over[1].update(start=10.0, end=12.0)
        self.assertEqual(editor.fits(over, 20, 40), (0, 1, 25))
        # It gave up; told of a run that fits, it answers: one more ask, and the short is the model's.
        writer = Writer({"shorts": []}, {"shorts": [{"title": "Second go", "spans": [[2, 4]]}]})
        picks, how = editor.choose(talk, 1, shortest=20, longest=40, by=writer, opening=False)
        self.assertEqual(len(writer.asked), 2)
        self.assertNotIn("There is at least one short here", writer.asked[0])
        self.assertIn("There is at least one short here: sentences [0] to [3] run 39 seconds in all.",
                      writer.asked[1])
        self.assertEqual(picks[0]["title"], "Second go")
        self.assertTrue(how["picked_by"].startswith("made-up-editor"))
        self.assertIn("asked again, shown that [0]-[3] run 39 s", " ".join(how["notes"]))
        # Still nothing: not asked a third time, and counting picks.
        writer = Writer({"shorts": []})
        picks, how = editor.choose(talk, 1, shortest=20, longest=40, by=writer, opening=False)
        self.assertEqual((len(writer.asked), how["picked_by"]), (2, "counting (no model)"))
        self.assertEqual(how["reasons"], [editor.CHOSE_NONE, editor.CHOSE_NONE])

    def test_a_model_is_not_asked_about_less_than_a_short(self):
        from constructive_media.shorts import editor

        writer = Writer({"shorts": [{"spans": [[0, 0]]}]})
        picks, how = editor.choose(TALK[:1], 1, shortest=20, longest=40, by=writer, opening=False)
        self.assertEqual((writer.asked, picks, how["asks"]), ([], [], 0))
        self.assertEqual(how["reasons"], [editor.TOO_LITTLE])
        self.assertIn("made-up-editor not asked about 0:00.0-0:06.0: 6.0 s to cut from in 1 sentence", how["notes"][0])
        self.assertIn("made-up-editor was not asked; picked by counting", how["notes"])

    def test_why_each_ask_came_to_nothing_is_kept(self):
        from constructive_media.shorts import editor
        from constructive_media.text import Spent, TextError

        for answer, reason, said in (
                ("", editor.BLANK, "answered nothing usable for 0:00.0-1:06.0: an empty answer"),
                ({"shorts": []}, editor.CHOSE_NONE, "it chose no short"),
                ("Here you go!", editor.UNREAD, "no JSON object in its answer"),
                ({"shorts": [{"spans": [[99, 99]]}]}, editor.REFUSED, "not used:"),
                (Spent("used all 100 tokens"), editor.SPENT, "answered nothing for"),
                (TextError("it did not answer"), editor.UNREACHED, "could not be asked")):
            with self.subTest(answer=answer):
                _, how = editor.choose(TALK, 1, shortest=10, longest=40, by=Writer(answer), opening=False)
                self.assertEqual((how["picked_by"], sorted(set(how["reasons"]))), ("counting (no model)", [reason]))
                self.assertIn(said, " ".join(how["notes"]))

    def test_an_answer_that_cannot_be_read_is_asked_again_in_halves_once(self):
        from constructive_media.shorts import editor

        talk = [line("GUEST", 10.0 * k, 10.0 * k + 9, f"Point number {k} is a claim that stands up on its own.")
                for k in range(50)]
        cut_off = '{"shorts": [{"title": "Cut off", "spans": [[2,'
        writer = Writer(cut_off, {"shorts": [{"title": "early", "spans": [[2, 4]], "strength": 4}]},
                        {"shorts": [{"title": "late", "spans": [[30, 32]], "strength": 8}]})
        picks, how = editor.choose(talk, 2, shortest=20, longest=40, by=writer, opening=False)
        self.assertEqual(len(writer.asked), 3)
        self.assertLess(len(writer.asked[1]), len(writer.asked[0]))
        self.assertEqual([p["title"] for p in picks], ["late", "early"])
        self.assertEqual(how["reasons"], [editor.UNREAD])
        # Halves that cannot be read are not halved again; a model that chose nothing is asked once more, whole.
        writer = Writer(cut_off)
        editor.choose(talk, 1, shortest=20, longest=40, by=writer, opening=False)
        self.assertEqual(len(writer.asked), 3)
        writer = Writer({"shorts": []})
        _, how = editor.choose(talk, 1, shortest=20, longest=40, by=writer, opening=False)
        self.assertEqual((len(writer.asked), how["reasons"]), (2, [editor.CHOSE_NONE] * 2))
        self.assertEqual(len(writer.asked[1]) > len(writer.asked[0]), True)


class BeforeZero(unittest.TestCase):
    """A take's time starts before zero when a recording began before its first camera: cuts are made there too."""

    def talk(self):
        talk = [line("GUEST", -300.0 + 10.0 * k, -300.0 + 10.0 * k + 9,
                     f"Point number {k} is a claim that stands up on its own.") for k in range(12)]
        heard = [{"start": l["start"] + 9 * k / 12, "end": l["start"] + 9 * (k + 1) / 12, "text": word}
                 for l in talk for k, word in enumerate(l["text"].split())]
        return talk, heard

    def test_counting_finds_cuts_before_zero(self):
        from constructive_media.shorts import pick

        talk, heard = self.talk()
        for words in (None, heard):
            with self.subTest(heard=bool(words)):
                (found,) = pick(talk, 1, shortest=20, longest=40, heard=words)
                self.assertLess(found["start"], found["end"])
                self.assertLess(found["end"], 0)
                self.assertTrue(20 <= found["end"] - found["start"] <= 41)

    def test_an_editors_cut_before_zero_runs_as_long_as_its_sentences(self):
        from constructive_media.shorts import editor

        talk, heard = self.talk()
        writer = Writer({"shorts": [{"title": "Early", "spans": [[2, 4]]}]})
        (short,), how = editor.choose(talk, 1, shortest=20, longest=40, by=writer, heard=heard, opening=False)
        self.assertEqual(short["by"], "made-up-editor", how["notes"])
        self.assertAlmostEqual(short["start"], -280.1, places=1)             # a moment of room, never back to zero
        self.assertAlmostEqual(short["seconds"], 29.4, delta=0.5)


class Halved(unittest.TestCase):
    def test_a_piece_a_model_thinks_too_long_over_is_asked_again_in_halves(self):
        from constructive_media.shorts import editor
        from constructive_media.text import Spent

        talk = [line("GUEST", 10.0 * k, 10.0 * k + 9, f"Point number {k} is a claim that stands up on its own.")
                for k in range(50)]
        writer = Writer(Spent("used all 100 tokens"), {"shorts": [{"title": "early", "spans": [[2, 4]], "strength": 4}]},
                        {"shorts": [{"title": "late", "spans": [[30, 32]], "strength": 8}]})
        picks, how = editor.choose(talk, 2, shortest=20, longest=40, by=writer, opening=False)
        self.assertEqual(len(writer.asked), 3)
        self.assertLess(len(writer.asked[1]), len(writer.asked[0]))
        self.assertEqual([p["title"] for p in picks], ["late", "early"])           # the strongest first
        self.assertIn("asked again in 2 pieces", " ".join(how["notes"]))
        # A half it thinks too long over too is not halved again.
        writer = Writer(Spent("used all 100 tokens"))
        picks, how = editor.choose(talk, 1, shortest=20, longest=40, by=writer, opening=False)
        self.assertEqual((len(writer.asked), how["picked_by"]), (3, "counting (no model)"))


class Reached(Served):
    def test_a_model_on_a_server_edits_through_the_usual_client(self):
        from constructive_media.shorts import editor

        listing, _ = shown()
        answer = {"shorts": [{"title": "The servers", "spans": [[n(listing, "We spent"), n(listing, "So we turned")]]}]}
        self.server.answer = (200, {"choices": [{"message": {"content": json.dumps(answer)}, "finish_reason": "stop"}]})
        found, why = editor.writer("made-up-editor", self.url, settings=self.settings())
        self.assertIsNone(why)
        self.assertEqual((found.timeout_s, editor.where(found)), (editor.ASK_TIMEOUT, "on this machine"))
        picks, how = editor.choose(TALK, 1, shortest=10, longest=40, by=found, opening=False)
        self.assertEqual(picks[0]["title"], "The servers")
        (path, _, body), = self.server.asked
        self.assertEqual((path, body["model"]), ("/v1/chat/completions", "made-up-editor"))
        self.assertNotIn("vendor", body["messages"][0]["content"])

    def test_with_no_model_set_there_is_no_editor_and_it_is_said_why(self):
        from constructive_media.settings import Settings
        from constructive_media.shorts import editor

        found, why = editor.writer(settings=Settings.from_env({}))
        self.assertIsNone(found)
        self.assertIn("CONSTRUCTIVE_MEDIA_URL_TEXT", why)

    def test_where_a_model_runs(self):
        from constructive_media.shorts import editor

        self.assertEqual(editor.where(mock.Mock(url="https://api.example.com/v1")), "at api.example.com")
        self.assertEqual(editor.where(object()), "through its adapter")


class Written(unittest.TestCase):
    def picked(self):
        listing, _ = shown()
        writer = Writer({"shorts": [{"title": "Who owned the servers", "why": "a question, then the cost",
                                     "spans": [[n(listing, "Why did nobody"), n(listing, "Because every")],
                                               [n(listing, "We spent"), n(listing, "So we turned")]]}]})
        from constructive_media.shorts import editor

        picks, _ = editor.choose(TALK, 1, shortest=10, longest=40, by=writer)
        return picks[0]

    def test_a_stitched_short_is_written_span_by_span_with_a_cut_between(self):
        from constructive_media.conv import parse
        from constructive_media.shorts import edit

        with tempfile.TemporaryDirectory() as folder:
            target = edit.write(Path(folder) / "short.conv", video=Path(folder) / "talk.mp4", chosen=self.picked(),
                                characters={}, aspect="9:16", size=(1080, 1920), loud=-14, captions=True,
                                framing="face", note="picked for: edited by made-up-editor")
            text = target.read_text(encoding="utf-8")
        self.assertIn("# picked for: edited by made-up-editor", text)
        self.assertIn("# span 2 of 2: 6.20-22.00", text)
        self.assertNotIn("[name", text)
        scene = parse(text)
        kinds = [item["type"] if item["type"] == "line" else item.get("kind") for item in scene["items"]]
        self.assertIn("cut", kinds)
        starts = [item["overrides"]["start"] for item in scene["items"] if item["type"] == "line"]
        self.assertEqual(starts, [40.2, 48.2, 6.2, 14.2])

    def test_from_a_take_each_line_keeps_its_camera_and_the_spans_are_cut(self):
        from constructive_media.conv import parse
        from constructive_media.shorts import cameras

        chosen = self.picked()
        seen = [("CAM1", "the one camera rolling")] * len(chosen["lines"])
        heard = [("LAV1", "the wearer's mic")] * len(chosen["lines"])
        with tempfile.TemporaryDirectory() as folder:
            target = cameras.write(Path(folder) / "short.conv", take="panel-01", chosen=chosen, cast={}, seen=seen,
                                   heard=heard, aspect="9:16", size=(1080, 1920), loud=-14, captions=True)
            text = target.read_text(encoding="utf-8")
        self.assertEqual(text.count("[cut]"), 1)
        self.assertLess(text.index("Why did nobody"), text.index("[cut]"))
        self.assertLess(text.index("[cut]"), text.index("We spent"))
        lines = [item for item in parse(text)["items"] if item["type"] == "line"]
        self.assertEqual([l["overrides"]["camera"] for l in lines], ["CAM1"] * 4)


class OffTheRecordBeforeTheStretch(unittest.TestCase):
    def test_what_is_flagged_before_the_stretch_still_counts(self):
        from constructive_media.shorts import editor, off_record, sentences, within

        secret = off_record(sentences(TALK))
        lines, _ = within(TALK, None, 30.0, 70.0)          # starts after the words that flag it
        writer = Writer({"shorts": [{"spans": [[0, 3]]}]})
        picks, how = editor.choose(lines, 1, shortest=10, longest=40, by=writer, secret=secret)
        self.assertNotIn("bill dropped", writer.asked[0])
        for short in picks:
            self.assertNotIn("bill dropped", " ".join(l["text"] for l in short["lines"]))
        counted, _ = editor.choose(lines, 2, shortest=10, longest=40, secret=secret)
        for short in counted:
            self.assertNotIn("bill dropped", " ".join(l["text"] for l in short["lines"]))


class Within(unittest.TestCase):
    def test_picks_are_kept_to_a_stretch(self):
        from constructive_media.shorts import ShortsError, within

        lines, heard = within(TALK, [{"start": 7.0, "end": 7.5, "text": "We"}, {"start": 50, "end": 51, "text": "x"}],
                              6.0, 30.0)
        self.assertEqual([l["start"] for l in lines], [6.2, 14.2, 22.2])
        self.assertEqual(len(heard), 1)
        self.assertEqual(within(TALK, None)[0], TALK)
        for start, end in ((100.0, 200.0), (30.0, 10.0)):
            with self.subTest(start=start), self.assertRaises(ShortsError):
                within(TALK, None, start, end)


class Command(unittest.TestCase):
    def script(self, folder):
        path = Path(folder) / "talk.conv"
        path.write_text("@characters\nHOST: { persona: host }\nGUEST: { persona: guest }\n---\n[source talk.mp4]\n"
                        + "\n".join(f"{l['who']}[start:{l['start']:.2f}, end:{l['end']:.2f}]: {l['text']}" for l in TALK)
                        + "\n", encoding="utf-8")
        return path

    def run_main(self, *arguments):
        from constructive_media.cli import main

        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(arguments))
        return code, out.getvalue(), err.getvalue()

    def test_the_numbered_sentences_for_any_editor(self):
        with tempfile.TemporaryDirectory() as folder:
            script = self.script(folder)
            video = str(Path(folder) / "talk.mp4")
            _, out, _ = self.run_main("shorts", "sentences", video, "--script", str(script), "--json")
            told = json.loads(out)
            self.assertEqual(told["withheld"][0]["said"], "off the record")
            self.assertIn(f"[source {video}]", told["head"])
            self.assertFalse([s for s in told["sentences"] if "vendor" in s["text"]])
            _, out, _ = self.run_main("shorts", "sentences", video, "--script", str(script), "--from", "30")
            self.assertNotIn("bill dropped", out)               # flagged before 30 s, and still left out
            _, out, _ = self.run_main("shorts", "sentences", video, "--script", str(script), "--from", "40")
        self.assertIn("[0] HOST[start:40.20, end:48.00]: Why did nobody catch that any sooner?", out)
        self.assertIn("media shorts render", out)

    def test_the_editor_is_the_model_set_or_named_and_otherwise_counting(self):
        from constructive_media.shorts import editor

        asked = {}

        def make(video, folder, **how):
            asked.update(how)
            return {"shorts": [], "left_out": [], "folder": folder}

        from constructive_media import shorts

        found = Writer("{}", model="local-editor")
        found.url = "http://localhost:11434/v1"
        with mock.patch.object(shorts, "make", make), \
                mock.patch.object(editor, "writer", lambda model=None, url=None: (found, None)) as _:
            _, _, err = self.run_main("shorts", "talk.mp4", "out", "--from", "10", "--to", "50")
        self.assertIs(asked["editor"], found)
        self.assertEqual((asked["start"], asked["end"]), (10.0, 50.0))
        self.assertIn("editing with local-editor on this machine", err)
        with mock.patch.object(shorts, "make", make), \
                mock.patch.object(editor, "writer", lambda model=None, url=None: (None, "nothing says where")):
            _, _, err = self.run_main("shorts", "talk.mp4", "out")
        self.assertIsNone(asked["editor"])
        self.assertIn("no text model to edit with, picking by counting: nothing says where", err)
        with mock.patch.object(shorts, "make", make):
            _, _, err = self.run_main("shorts", "talk.mp4", "out", "--no-model")
            self.assertIsNone(asked["editor"])
            self.run_main("shorts", "talk.mp4", "out", "--spans", "1-2, 0")
            self.assertEqual((asked["editor"], asked["spans"]), (None, "1-2, 0"))
            for wrong in (["--no-model", "--text-model", "m"], ["--spans", "1-2", "--text-url", "http://x"]):
                with self.subTest(wrong=wrong):
                    code, _, err = self.run_main("shorts", "talk.mp4", "out", *wrong)
                    self.assertEqual(code, 1)
                    self.assertTrue("--no-model picks by counting" in err or "--spans are the shorts" in err, err)


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL, "ffmpeg and Pillow are needed")
class MadeFromARecording(unittest.TestCase):
    def test_a_stitched_short_is_made_from_its_script_and_told(self):
        from constructive_media import ffmpeg, shorts

        from .test_shorts import Finder

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            video = make_video(root / "talk.mp4", colours=("0x305080",), seconds=66.0, size="640x360")
            script = Command().script(folder)
            listing, _ = shown()
            writer = Writer({"shorts": [{"title": "Who owned the servers", "why": "a question, then the cost",
                                         "spans": [[n(listing, "Why did nobody"), n(listing, "Because every")],
                                                   [n(listing, "We spent"), n(listing, "So we turned")]]}]})
            told = shorts.make(video, root / "out", script=script, count=1, shortest=10, longest=40, finder=Finder(),
                               captions=False, editor=writer)
            (short,) = told["shorts"]
            self.assertEqual((short["by"], len(short["spans"])), ("made-up-editor", 2))
            self.assertAlmostEqual(ffmpeg.probe(short["file"]).duration_s, short["seconds"], delta=0.5)
            self.assertIn("[cut]", Path(short["script"]).read_text(encoding="utf-8"))
            self.assertTrue(told["picked_by"].startswith("made-up-editor"))
            index = (root / "out" / "index.md").read_text(encoding="utf-8")
            self.assertIn("0:40.2 to 0:58.0, cut to 0:06.2 to 0:22.0", index)
            self.assertIn("chosen by made-up-editor", index)


if __name__ == "__main__":
    unittest.main()
