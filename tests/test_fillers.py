"""The parts that need no model: they make their own sound and words."""

import unittest

try:
    import numpy as np
except ImportError:  # pragma: no cover
    np = None

if np is None:  # pragma: no cover
    raise unittest.SkipTest("numpy is not installed")


@unittest.skipIf(np is None, "numpy is not installed")
class Parts(unittest.TestCase):
    rate = 48000

    def tone(self, seconds, freq=220.0, level=0.3):
        t = np.arange(int(seconds * self.rate)) / self.rate
        return (level * np.sin(2 * np.pi * freq * t)).astype(np.float32)[:, None]

    def test_cut_is_as_long_as_what_is_kept(self):
        from constructive_media.fillers.plan import Cut
        from constructive_media.fillers.render import sound

        src = self.tone(3.0)
        cuts = [Cut(0.5, 0.8, [0]), Cut(1.9, 2.0, [1])]
        out = sound(src, self.rate, cuts)
        self.assertAlmostEqual(len(out) / self.rate, 3.0 - 0.3 - 0.1, places=3)

    def test_crossfade_leaves_no_step(self):
        from constructive_media.fillers.plan import Cut
        from constructive_media.fillers.render import sound

        # A cut between two tones out of phase would click without a crossfade.
        src = np.concatenate([self.tone(1.0, 220), -self.tone(1.0, 220)])
        out = sound(src, self.rate, [Cut(0.98, 1.02, [0], crossfade=0.02)])[:, 0]
        self.assertLess(np.abs(np.diff(out)).max(), 0.05)

    def test_click_is_heard(self):
        from constructive_media.fillers.qa import _click

        quiet = (0.001 * np.random.default_rng(1).standard_normal(self.rate)).astype(np.float32)
        clicked = quiet.copy()
        clicked[self.rate // 2] = 0.5
        self.assertGreater(_click(clicked, self.rate, 0.5), 6.0)
        self.assertLess(_click(quiet, self.rate, 0.5), 6.0)

    def test_picture_keeps_time_with_sound(self):
        from fractions import Fraction

        from constructive_media.fillers.plan import Cut, kept
        from constructive_media.fillers.render import shots

        fps = Fraction(30000, 1001)
        cuts = [Cut(0.1 + n * 0.5, 0.1 + n * 0.5 + 0.137, [n]) for n in range(60)]
        total = 40.0
        audio = sum(b - a for a, b in kept(cuts, total))
        video = sum(s.last - s.first for s in shots(cuts, total, fps)) / float(fps)
        self.assertLess(abs(audio - video), 1 / float(fps))

    def test_filler_is_found_between_words(self):
        """A filler the words do not account for is found by the alignment, where it is."""
        from constructive_media.fillers.acoustic import Heard
        from constructive_media.fillers.align import align

        alphabet = {"<pad>": 0, "|": 1, "A": 2, "B": 3, "C": 4, "U": 5, "M": 6, "E": 7, "R": 8, "H": 9, "O": 10}
        frames = []

        def emit(letter, n=1):
            for _ in range(n):
                row = np.full(len(alphabet), -8.0)
                row[alphabet[letter]] = -0.01
                frames.append(row)

        emit("<pad>", 3); emit("C"); emit("A"); emit("B"); emit("<pad>", 2); emit("|")
        emit("<pad>", 2); emit("U"); emit("<pad>", 4); emit("M"); emit("<pad>", 2); emit("|")
        emit("<pad>", 2); emit("B"); emit("A"); emit("C"); emit("<pad>", 3)
        heard = Heard(np.array(frames, np.float32), alphabet, 0, 1, voiced=np.ones(len(frames)))
        found = align(heard, ["cab", "bac"], (0, len(frames)))
        kinds = [f.kind for f in found]
        self.assertEqual(kinds, ["word", "filler", "word"])
        filler = found[1]
        self.assertGreaterEqual(filler.start, 0.02 * 9)
        self.assertLessEqual(filler.end, 0.02 * 20)

    def test_no_filler_where_there_is_none(self):
        from constructive_media.fillers.acoustic import Heard
        from constructive_media.fillers.align import align

        alphabet = {"<pad>": 0, "|": 1, "A": 2, "B": 3, "C": 4, "U": 5, "M": 6, "E": 7, "R": 8, "H": 9, "O": 10}
        rows = []
        for letter in ["<pad>", "C", "A", "B", "<pad>", "<pad>", "|", "<pad>", "B", "A", "C", "<pad>"]:
            row = np.full(len(alphabet), -8.0)
            row[alphabet[letter]] = -0.01
            rows.append(row)
        heard = Heard(np.array(rows, np.float32), alphabet, 0, 1, voiced=np.ones(len(rows)))
        self.assertEqual([f.kind for f in align(heard, ["cab", "bac"], (0, len(rows)))], ["word", "word"])

    def test_script_round_trip(self):
        from constructive_media.fillers.decide import Edit
        from constructive_media.fillers.script import read, write
        from constructive_media.fillers.transcript import Token

        toks = [Token("word", 0.0, 0.2, "So,"), Token("filler", 0.3, 0.5, "um"), Token("word", 0.6, 0.8, "who"),
                Token("word", 0.85, 0.9, "you"), Token("word", 0.95, 1.1, "know.")]
        edits = [Edit("filler", 0.3, 0.5, "um", "cut", 0.9, "", (1,)),
                 Edit("hedge", 0.85, 1.1, "you know", "review", 0.3, "", (3, 4))]
        text = write(toks, edits, [0])
        self.assertIn("[um]", text)
        self.assertIn("{you know.}", text)
        _, chosen = read(text, toks, edits)
        self.assertEqual(chosen, [0])
        # Keep the um, cut "who".
        edited = text.replace("[um]", "um").replace(" who ", " [who] ")
        out, chosen = read(edited, toks, edits)
        cut = {i for n in chosen for i in out[n].tokens}
        self.assertEqual(cut, {2})
        with self.assertRaises(SystemExit):
            read(text.replace("who", "whom"), toks, edits)

    def test_stutter_is_cut_and_emphasis_is_not(self):
        from constructive_media.fillers.decide import decide
        from constructive_media.fillers.transcript import Token

        words = ["I", "I", "think", "very", "very", "good."]
        toks = [Token("word", n * 0.3, n * 0.3 + 0.2, w) for n, w in enumerate(words)]
        edits = decide(toks, "standard")
        self.assertEqual([(e.kind, e.text, e.ruling) for e in edits], [("stutter", "i", "cut")])

    def test_a_sentence_ending_on_the_word_the_next_starts_with_is_not_a_stutter(self):
        from constructive_media.fillers.decide import decide
        from constructive_media.fillers.transcript import Token

        words = ["made", "by", "robots.", "Robots", "already", "make", "much,", "much", "more."]
        toks = [Token("word", n * 0.3, n * 0.3 + 0.2, w) for n, w in enumerate(words)]
        self.assertEqual([e for e in decide(toks, "standard") if e.kind in ("stutter", "repeat")], [])


    def test_a_word_taken_out_is_never_split(self):
        # Sound all through, but for a 10 ms stop inside the word taken out ("li-ke").
        from constructive_media.fillers.plan import _edges

        db = np.full(1000, 40.0)
        db[500:510] = 0.0
        a, b, ring, voiced = _edges(db, 0.0, pe=0.20, s=0.30, e=0.60, nx=0.75, leave=0.2, keep_l=0.08,
                                    first_word=0.30, last_word=0.60)
        self.assertLessEqual(a, 0.28)
        self.assertGreaterEqual(b, 0.62)
        self.assertTrue(ring)

    def test_a_word_cut_while_sounding_rings_out(self):
        from constructive_media.fillers.plan import Cut, kept
        from constructive_media.fillers.render import sound

        x = np.concatenate([self.tone(1.0), np.zeros((self.rate, 1), np.float32)])
        out = sound(x, self.rate, [Cut(0.5, 1.2, [0], ring=True)])
        self.assertEqual(len(out), sum(int(round(b * self.rate)) - int(round(a * self.rate)) for a, b in kept(
            [Cut(0.5, 1.2, [0])], 2.0)))
        # Just after the join the tone is still there, dying away; 90 ms on it is gone.
        j = int(0.5 * self.rate)
        level = lambda i: float(np.sqrt((out[i:i + 240] ** 2).mean()))  # noqa: E731
        self.assertGreater(level(j + 240), 0.05)
        self.assertLess(level(j + int(0.09 * self.rate)), level(j + 240) / 10)


class Emphasis(unittest.TestCase):
    def test_a_word_said_three_times_on_purpose_is_kept(self):
        from constructive_media.fillers.decide import decide
        from constructive_media.fillers.transcript import Token

        def said(*texts):
            return [Token("word", 0.3 * k, 0.3 * k + 0.25, t) for k, t in enumerate(texts)]

        self.assertEqual([e for e in decide(said("you", "could", "talk,", "talk,", "talk,", "talk,", "but"), "standard")
                          if e.kind == "stutter"], [])
        cut = [e for e in decide(said("I-", "I-", "I", "went"), "standard") if e.kind == "stutter"]
        self.assertTrue(cut)


class Restart(unittest.TestCase):
    def test_a_word_broken_off_and_said_again_loses_the_broken_one(self):
        from constructive_media.fillers.decide import Request, decide
        from constructive_media.fillers.transcript import Token

        toks = [Token("word", 0.0, 0.3, "immediately"), Token("word", 0.4, 0.45, "a-"),
                Token("filler", 0.5, 0.7, "uh"), Token("word", 0.8, 0.9, "kind"), Token("word", 0.92, 1.0, "of"),
                Token("word", 1.05, 1.1, "a"), Token("word", 1.15, 1.3, "red"), Token("word", 1.35, 1.6, "flag.")]
        edits = decide(toks, "standard", [Request.parse("kinda")])
        self.assertIn(("restart", "a-"), [(e.kind, e.text) for e in edits if e.ruling == "cut"])



class Asked(unittest.TestCase):
    def test_parse(self):
        from constructive_media.fillers.decide import Request

        self.assertEqual(Request.parse("basically"), Request(("basically",)))
        r = Request.parse("you know@1:05-1:40")
        self.assertEqual((r.phrase, r.start, r.end), (("you", "know"), 65.0, 100.0))
        self.assertEqual(Request.parse("like@30-").end, float("inf"))

    @unittest.skipIf(np is None, "numpy is not installed")
    def test_like_as_filler_is_cut_and_as_meaning_is_not(self):
        from constructive_media.fillers.decide import Request, decide
        from constructive_media.fillers.transcript import Token

        words = "do you know like a designer I would like that it looks like rain basically".split()
        toks = [Token("word", n * 0.4, n * 0.4 + 0.3, w) for n, w in enumerate(words)]
        edits = decide(toks, "standard", [Request.parse("like"), Request.parse("basically@0-3")])
        asked = [(e.text, e.ruling) for e in edits if e.kind == "asked"]
        self.assertEqual(asked, [("like", "cut"), ("like", "review"), ("like", "review")])
        edits = decide(toks, "standard", [Request.parse("basically")])
        self.assertIn(("basically", "cut"), [(e.text, e.ruling) for e in edits])
        # A hedge already asked for is not put up for review twice.
        self.assertEqual(sum(1 for e in decide(toks, "standard", [Request.parse("like")]) if "like" in e.text), 3)


class Kinda(unittest.TestCase):
    @unittest.skipIf(np is None, "numpy is not installed")
    def test_kinda_matches_kind_of_but_not_some_kind_of(self):
        from constructive_media.fillers.decide import Request, decide
        from constructive_media.fillers.transcript import Token

        words = "management kind of terms and some kind of core knowledge".split()
        toks = [Token("word", n * 0.4, n * 0.4 + 0.3, w) for n, w in enumerate(words)]
        asked = [(e.text, e.ruling) for e in decide(toks, "standard", [Request.parse("kinda")]) if e.kind == "asked"]
        self.assertEqual(asked, [("kind of", "cut"), ("kind of", "review")])

    def test_kinda_said_short_is_judged_by_what_it_means_too(self):
        from constructive_media.fillers.decide import Request, decide
        from constructive_media.fillers.transcript import Token

        words = "management kinda terms and some kinda core knowledge".split()
        toks = [Token("word", n * 0.4, n * 0.4 + 0.3, w) for n, w in enumerate(words)]
        asked = [(e.text, e.ruling) for e in decide(toks, "standard", [Request.parse("kind of")]) if e.kind == "asked"]
        self.assertEqual(asked, [("kinda", "cut"), ("kinda", "review")])


class Numbers(unittest.TestCase):
    """Whisper writes numbers as digits; a model that hears letters needs them in words."""

    def setUp(self):
        from constructive_media.fillers import words
        if words._number_words is None:
            self.skipTest("the engine's numerals are not installed")

    def test_numbers_are_said(self):
        from constructive_media.fillers.words import spoken
        for written, said in [("800,000", "eight hundred thousand"), ("14,", "fourteen"), ("13th", "thirteenth"),
                              ("22", "twenty-two"), ("2.0", "two point oh"), ("2011", "twenty eleven"),
                              ("99%", "ninety-nine percent"), ("$5", "five dollars"), ("14-16", "fourteen sixteen"),
                              ("hello,", "hello,")]:
            self.assertEqual(spoken(written), said, written)

    @unittest.skipIf(np is None, "numpy is not installed")
    def test_a_number_is_lined_up_whole(self):
        """'800,000' takes the sound of 'eight hundred thousand', leaving no um behind it."""
        from constructive_media.fillers.acoustic import Heard
        from constructive_media.fillers.align import align

        letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ'"
        alphabet = {"<pad>": 0, "|": 1, **{c: i + 2 for i, c in enumerate(letters)}}
        rows = []
        for c in "GOT|EIGHT|HUNDRED|THOUSAND|DOWNLOADS":
            for name in (c, "<pad>"):
                row = np.full(len(alphabet), -8.0)
                row[alphabet[name]] = -0.01
                rows.append(row)
        heard = Heard(np.array(rows, np.float32), alphabet, 0, 1, voiced=np.ones(len(rows)))
        found = align(heard, ["got", "800,000", "downloads"], (0, len(rows)))
        self.assertEqual([f.kind for f in found], ["word", "word", "word"])
        number = found[1]
        self.assertGreater(number.end - number.start, 0.02 * 2 * len("EIGHTHUNDREDTHOUSAND") * 0.8)


@unittest.skipIf(np is None, "numpy is not installed")
class PutBack(unittest.TestCase):
    """A cut that would take a kept word with it is put back whole."""

    def heard(self, text):
        from constructive_media.fillers.acoustic import Heard

        alphabet = {"<pad>": 0, "|": 1, **{c: i + 2 for i, c in enumerate("ABCDEFGHIJKLMNOPQRSTUVWXYZ'")}}
        rows = []
        for c in text:  # one letter every two frames: 40 ms
            for name in ("|" if c == "_" else c, "<pad>"):
                row = np.full(len(alphabet), -8.0)
                row[alphabet[name]] = -0.01
                rows.append(row)
        return Heard(np.array(rows, np.float32), alphabet, 0, 1)

    def cut_over(self, said, words, removed):
        """Tokens and a cut over the `removed` ones, for a recording that says `said` (40 ms a letter)."""
        from constructive_media.fillers.plan import Cut
        from constructive_media.fillers.transcript import Token

        toks, t = [], 0.0
        for kind, text in words:
            n = len(text) * 0.04
            toks.append(Token(kind, t, t + n, text)); t += n + 0.04
        lo, hi = removed
        return toks, Cut(toks[lo].start, toks[hi].end, [0], word_before=lo - 1, word_after=hi + 1)

    def test_an_um_is_taken(self):
        from unittest import mock
        from constructive_media.fillers import qa

        toks, cut = self.cut_over("GOT_UM_HOME", [("word", "GOT"), ("filler", "UM"), ("word", "HOME")], (1, 1))
        heard = self.heard("GOT_UM_HOME")
        with mock.patch.object(qa, "listen", lambda x: heard):
            _, bad = qa.taken(np.zeros(16000 * 3, np.float32), cut, toks)
        self.assertEqual(bad, [])

    def test_half_a_number_is_not(self):
        from unittest import mock
        from constructive_media.fillers import qa

        # Whisper's "800,000" lined up as "EIGHT", and the rest called an um: the cut takes "THOUSAND".
        toks, cut = self.cut_over("EIGHT_THOUSAND_DOWNLOADS",
                                  [("word", "EIGHT"), ("filler", "THOUSAND"), ("word", "DOWNLOADS")], (1, 1))
        heard = self.heard("EIGHT_THOUSAND_DOWNLOADS")
        with mock.patch.object(qa, "listen", lambda x: heard):
            _, bad = qa.taken(np.zeros(16000 * 3, np.float32), cut, toks)
        self.assertTrue(bad and all(b in "THOUSAND" for b in bad), bad)
        cuts = [cut]
        with mock.patch.object(qa, "listen", lambda x: heard):
            gone = qa.put_back(cuts, np.zeros(16000 * 3, np.float32), toks, {})
        self.assertEqual(cuts, [])
        self.assertEqual(len(gone), 1)

    def test_a_word_meant_to_go_is_taken(self):
        from unittest import mock
        from constructive_media.fillers import qa

        toks, cut = self.cut_over("I_THINK_LIKE_SO", [("word", "I"), ("word", "THINK"), ("word", "LIKE"), ("word", "SO")], (1, 2))
        heard = self.heard("I_THINK_LIKE_SO")
        with mock.patch.object(qa, "listen", lambda x: heard):
            _, bad = qa.taken(np.zeros(16000 * 3, np.float32), cut, toks)
        self.assertEqual(bad, [])


class UmLike(unittest.TestCase):
    def test_how_an_um_is_spelled_and_a_word_is_not(self):
        from constructive_media.fillers.qa import UM_LIKE

        for um in ("IM", "AN", "AND", "DUMB", "AMAN", "EYE", "I"):
            self.assertTrue(UM_LIKE.match(um), um)
        for word in ("TEN", "TWO", "TO", "COME", "THOUSAND", "OINT", "GOT"):
            self.assertFalse(UM_LIKE.match(word), word)


class Review(unittest.TestCase):
    """What a review of the port found."""

    def test_a_cut_at_the_very_start_takes_its_picture_too(self):
        from fractions import Fraction

        from constructive_media.fillers.plan import Cut
        from constructive_media.fillers.render import shots

        made = shots([Cut(0.0, 0.6, [0])], 10.0, Fraction(25))
        self.assertEqual(made[0].first, 15)
        self.assertEqual(sum(s.last - s.first for s in made), 235)

    def test_a_cut_edge_never_lands_in_a_kept_word(self):
        from constructive_media.fillers.decide import Edit
        from constructive_media.fillers.plan import plan
        from constructive_media.fillers.transcript import Token

        rate = 16000
        t = np.arange(int(2.0 * rate)) / rate
        sound = (0.3 * np.sin(2 * np.pi * 180 * t)).astype(np.float32)[:, None]
        toks = [Token("word", 0.2, 0.7, "we"), Token("filler", 0.7, 1.0, "um"), Token("word", 1.0, 1.5, "go")]
        edits = [Edit("filler", 0.7, 1.0, "um", "cut", 0.9, "test", (1,))]
        for cut in plan(toks, edits, [0], sound, rate):
            self.assertGreaterEqual(cut.start, 0.7 - 1e-9)
            self.assertLessEqual(cut.end, 1.0 + 1e-9)

    def test_stereo_is_planned_as_mono_is(self):
        from constructive_media.fillers.decide import Edit
        from constructive_media.fillers.plan import plan
        from constructive_media.fillers.transcript import Token

        rate = 16000
        t = np.arange(int(2.0 * rate)) / rate
        mono = (0.3 * np.sin(2 * np.pi * 180 * t) * (t < 0.7) + 0.3 * np.sin(2 * np.pi * 180 * t) * (t > 1.0))
        mono = mono.astype(np.float32)
        toks = [Token("word", 0.2, 0.65, "we"), Token("filler", 0.75, 0.95, "um"), Token("word", 1.05, 1.5, "go")]
        edits = [Edit("filler", 0.75, 0.95, "um", "cut", 0.9, "test", (1,))]
        one = [(c.start, c.end) for c in plan(toks, edits, [0], mono[:, None], rate)]
        two = [(c.start, c.end) for c in plan(toks, edits, [0], np.stack([mono, mono], 1), rate)]
        self.assertEqual(one, two)


class Framing(unittest.TestCase):
    def test_the_speaker_is_found_through_the_faces_slot(self):
        from types import SimpleNamespace

        from constructive_media.faces import Face
        from constructive_media.fillers import framing

        small = Face(0.1, 0.1, 0.1, 0.1, 0.9, (0.12, 0.15, 0.18, 0.15, 0.15, 0.17, 0.13, 0.19, 0.17, 0.19))
        big = Face(0.5, 0.2, 0.3, 0.3, 0.9, (0.55, 0.30, 0.75, 0.32, 0.65, 0.38, 0.58, 0.44, 0.72, 0.44))
        asked = []
        finder = SimpleNamespace(find=lambda images, confidence: asked.append(confidence) or [[small, big]])
        self.assertEqual(framing.speaker("frame.png", 1000, 500, finder), (650.0, 155.0))
        self.assertEqual(asked, [framing.PERSON])
        nobody = SimpleNamespace(find=lambda images, confidence: [[]])
        self.assertIsNone(framing.speaker("frame.png", 1000, 500, nobody))


class ByEar(unittest.TestCase):
    def heard(self, src, out):
        """Run the by-ear check with Whisper standing in: `src` heard in the recording, `out` in the cut."""
        from unittest import mock

        from constructive_media.fillers import qa
        from constructive_media.fillers.plan import Cut
        from constructive_media.fillers.transcript import Token
        from constructive_media.fillers.words import Word

        toks = [Token("word", 0.0, 0.3, "go"), Token("word", 0.4, 0.6, "and"), Token("word", 0.7, 0.9, "we"),
                Token("filler", 1.0, 1.3, "um"), Token("word", 1.4, 1.7, "go"), Token("word", 1.8, 2.1, "now")]
        cut = Cut(0.95, 1.35, [0], 2, 4)

        def said(text):
            return [Word(n * 0.3, n * 0.3 + 0.2, w) for n, w in enumerate(text.split())]

        answers = iter([[said(out)], [said(src)], [said(out)]])
        verdict = qa.Verdict()
        rate = qa.LISTEN_RATE
        with mock.patch.object(qa.asr, "transcribe_each", lambda *a, **k: next(answers)):
            qa._by_ear(verdict, np.zeros(int(2.0 * rate), np.float32), np.zeros(int(2.4 * rate), np.float32),
                       [cut], [0.95], toks, {3}, "stand-in")
        return [(p.kind, p.side) for p in verdict.problems]

    def test_a_word_beside_the_join_is_missed_though_the_same_word_is_heard_elsewhere(self):
        self.assertIn(("chopped", "after"), self.heard("go and we um go now", "go and we now"))

    def test_the_same_word_either_side_of_a_join_is_blamed_on_the_side_that_lost_it(self):
        from unittest import mock

        from constructive_media.fillers import qa
        from constructive_media.fillers.plan import Cut
        from constructive_media.fillers.transcript import Token
        from constructive_media.fillers.words import Word

        toks = [Token("word", 0.0, 0.3, "we"), Token("word", 0.4, 0.7, "go"), Token("filler", 0.8, 1.1, "um"),
                Token("word", 1.2, 1.5, "go"), Token("word", 1.6, 1.9, "now")]
        cut = Cut(0.75, 1.15, [0], 1, 3)
        # In the cut the join is at 0.75; the "go" after it is gone, the one before is heard.
        out = [Word(0.0, 0.3, "we"), Word(0.4, 0.7, "go"), Word(0.9, 1.2, "now")]
        src = [Word(0.0, 0.3, "we"), Word(0.4, 0.7, "go"), Word(0.8, 1.1, "um"), Word(1.2, 1.5, "go"),
               Word(1.6, 1.9, "now")]
        answers = iter([[out], [src], [out]])
        verdict = qa.Verdict()
        rate = qa.LISTEN_RATE
        with mock.patch.object(qa.asr, "transcribe_each", lambda *a, **k: next(answers)):
            qa._by_ear(verdict, np.zeros(int(1.6 * rate), np.float32), np.zeros(int(2.0 * rate), np.float32),
                       [cut], [0.75], toks, {2}, "stand-in")
        self.assertEqual([(p.kind, p.side) for p in verdict.problems if p.kind == "chopped"], [("chopped", "after")])

    def test_nothing_is_wrong_when_every_word_is_there(self):
        self.assertEqual(self.heard("go and we um go now", "go and we go now"), [])


class AskedButNotSaid(unittest.TestCase):
    def test_words_asked_for_but_never_heard_are_named(self):
        from constructive_media.fillers import decide
        from constructive_media.fillers.transcript import Token

        tokens = [Token("word", n * 0.5, n * 0.5 + 0.4, w) for n, w in enumerate("so basically it works".split())]
        requests = [decide.Request.parse(r) for r in ("basically", "zebra crossing", "basically@0:00-0:00.4",
                                                         "basically@0:00.4-0:01")]
        # Each is looked for in its own stretch, though the same words were asked for elsewhere too.
        self.assertEqual([(" ".join(r.phrase), r.start) for r in decide.unheard(requests, tokens)],
                         [("zebra crossing", 0.0), ("basically", 0.0)])


if __name__ == "__main__":
    unittest.main()


@unittest.skipIf(np is None, "numpy is not installed")
class Shots(unittest.TestCase):
    """No flash in the picture: every shot between two joins at least the shortest allowed."""

    def words(self, *spans):
        from constructive_media.fillers.transcript import Token

        return [Token("word", a, b, f"w{n}") for n, (a, b) in enumerate(spans)]

    def test_a_short_shot_with_nothing_said_in_it_is_cut_with_its_neighbours(self):
        from constructive_media.fillers.plan import Cut, kept, steady

        tokens = self.words((0.0, 1.8), (3.5, 6.0))
        # um (2.0-2.6), a breath kept (2.6-2.8), uh (2.8-3.3): the breath is a 0.2 s shot.
        cuts = [Cut(2.0, 2.6, [0]), Cut(2.8, 3.3, [1])]
        changed = steady(cuts, tokens, 6.0, 1.0)
        self.assertEqual(len(cuts), 1)
        self.assertEqual((cuts[0].start, cuts[0].end, cuts[0].edits), (2.0, 3.3, [0, 1]))
        self.assertEqual(kept(cuts, 6.0), [(0.0, 2.0), (3.3, 6.0)])
        self.assertIn("nothing is said", changed[0]["how"])

    def test_a_short_shot_with_a_word_in_it_keeps_the_shorter_filler(self):
        from constructive_media.fillers.plan import Cut, steady

        tokens = self.words((0.0, 1.8), (2.6, 2.9), (3.9, 6.0))
        cuts = [Cut(2.0, 2.5, [0]), Cut(3.0, 3.8, [1])]       # a 0.5 s shot holding one word
        changed = steady(cuts, tokens, 6.0, 1.0)
        self.assertEqual([(c.start, c.end) for c in cuts], [(3.0, 3.8)])   # the shorter cut is put back
        self.assertEqual(changed[0]["edits"], [0])
        self.assertIn("put back", changed[0]["how"])

    def test_a_cut_asked_for_is_never_put_back(self):
        from constructive_media.fillers.plan import Cut, steady

        tokens = self.words((0.0, 1.8), (2.6, 2.9), (3.9, 6.0))
        cuts = [Cut(2.0, 2.5, [0]), Cut(3.0, 3.8, [1])]
        steady(cuts, tokens, 6.0, 1.0, keep=lambda c: c.edits == [0])
        self.assertEqual([(c.start, c.end) for c in cuts], [(2.0, 2.5)])
        both = [Cut(2.0, 2.5, [0]), Cut(3.0, 3.8, [1])]
        told = steady(both, tokens, 6.0, 1.0, keep=lambda c: True)
        self.assertEqual(len(both), 2)
        self.assertIn("left short", told[0]["how"])

    def test_joins_and_the_shortest_shot_are_counted(self):
        from constructive_media.fillers.plan import Cut, shot_lengths, steady

        tokens = self.words(*[(k * 2.0, k * 2.0 + 1.0) for k in range(10)])
        # A cut every two seconds, and between some of them only 0.1 s kept.
        cuts = [Cut(1.1, 1.9, [0]), Cut(2.0, 2.9, [1]), Cut(5.1, 5.6, [2]), Cut(5.7, 5.95, [3])]
        before = shot_lengths(cuts, 20.0)
        self.assertEqual(before["joins"], 4)
        self.assertAlmostEqual(before["shortest"], 0.1, places=3)
        steady(cuts, tokens, 20.0, 1.0)
        after = shot_lengths(cuts, 20.0)
        self.assertLess(after["joins"], 4)
        self.assertGreaterEqual(after["shortest"], 1.0)
        self.assertEqual(after["under_a_second"], 0)

    def test_the_framing_is_held_before_it_changes_again(self):
        from constructive_media.fillers.pipeline import MIN_FRAMING_S, closer_shots

        # A join that jumps every 1.2 s: the framing may change only every MIN_FRAMING_S.
        lengths, jumps = [1.2] * 12, [5.0] * 11
        closer = closer_shots(lengths, jumps)
        changes = [n for n in range(1, 12) if (n in closer) != (n - 1 in closer)]
        self.assertTrue(changes)
        at = [sum(lengths[:n]) for n in changes]
        self.assertTrue(all(b - a >= MIN_FRAMING_S - 1e-9 for a, b in zip(at, at[1:])), at)
        self.assertEqual(closer_shots([5.0, 5.0, 5.0], [5.0, 1.0]), {1, 2})   # a join that does not jump keeps it


@unittest.skipIf(np is None, "numpy is not installed")
class ShotsReviewFixes(unittest.TestCase):
    def words(self, *spans):
        from constructive_media.fillers.transcript import Token

        return [Token("word", a, b, f"w{n}") for n, (a, b) in enumerate(spans)]

    def test_a_gap_kept_for_the_room_is_never_cut_with_the_cuts_beside_it(self):
        from constructive_media.fillers.plan import Cut, steady

        tokens = self.words((0.0, 1.8), (3.5, 6.0))
        cuts = [Cut(2.0, 2.6, [0]), Cut(2.8, 3.3, [1])]     # the 0.2 s between them is the room laughing
        changed = steady(cuts, tokens, 6.0, 1.0, room=[(2.65, 2.75)])
        self.assertTrue(all(not (c.start < 2.75 and 2.65 < c.end) for c in cuts), [(c.start, c.end) for c in cuts])
        self.assertTrue(any("put back" in d["how"] for d in changed))

    def test_a_loud_gap_is_never_cut_with_the_cuts_beside_it(self):
        from constructive_media.fillers.plan import Cut, steady

        tokens = self.words((0.0, 1.8), (3.5, 6.0))
        cuts = [Cut(2.0, 2.6, [0]), Cut(2.8, 3.3, [1])]
        steady(cuts, tokens, 6.0, 1.0, loud=lambda a, b: True)
        self.assertTrue(all(not (c.start < 2.75 and 2.65 < c.end) for c in cuts))

    def test_a_quiet_moment_at_the_end_kept_for_the_room_is_not_cut_off(self):
        from constructive_media.fillers.plan import Cut, steady

        tokens = self.words((0.0, 9.0))
        cuts = [Cut(9.2, 9.6, [0])]                          # 0.4 s after it: the room clapping
        steady(cuts, tokens, 10.0, 1.0, room=[(9.7, 10.0)])
        self.assertTrue(all(c.end < 9.7 for c in cuts))

    def test_the_end_of_the_clip_is_cut_only_from_a_shot_that_reaches_it(self):
        from unittest import mock

        from constructive_media.fillers import plan

        tokens = self.words((0.0, 0.9), (2.1, 9.0))
        cuts = [plan.Cut(1.0, 1.5, [0]), plan.Cut(1.8, 2.0, [1])]
        # Edges that differ from the cuts' by a rounding: no cut starts within a millionth of the short shot's end.
        spans = [(0.0, 1.0), (1.5, 1.8 - 2e-6), (2.0, 10.0)]
        with mock.patch.object(plan, "kept", side_effect=[spans] + [plan.kept(cuts, 10.0)] * 5):
            plan.steady(cuts, tokens, 10.0, 1.0)
        self.assertTrue(all(c.end <= 2.0 + 1e-9 for c in cuts), [(c.start, c.end) for c in cuts])

    def test_a_shot_left_short_is_told_once_however_often_it_is_run(self):
        from constructive_media.fillers.plan import Cut, steady

        tokens = self.words((0.0, 1.8), (2.6, 2.9), (3.9, 6.0))
        cuts = [Cut(2.0, 2.5, [0]), Cut(3.0, 3.8, [1])]
        stuck = set()
        first = steady(cuts, tokens, 6.0, 1.0, keep=lambda c: True, stuck=stuck)
        again = steady(cuts, tokens, 6.0, 1.0, keep=lambda c: True, join=False, stuck=stuck)
        self.assertEqual([d["how"] for d in first], ["left short: the cuts either side were asked for"])
        self.assertEqual(again, [])

    def test_loud_is_a_tenth_of_a_second_of_sound_not_a_click(self):
        from constructive_media.fillers.pipeline import _loud

        rate = 16000
        quiet = (0.001 * np.random.default_rng(2).standard_normal(rate * 4)).astype(np.float32)
        clapping = quiet.copy()
        clapping[2 * rate: int(2.4 * rate)] += 0.3 * np.random.default_rng(3).standard_normal(int(0.4 * rate)).astype(np.float32)
        clicked = quiet.copy()
        clicked[2 * rate] = 0.9
        self.assertTrue(_loud(clapping, rate)(1.9, 2.5))
        self.assertFalse(_loud(clapping, rate)(0.5, 1.0))
        self.assertFalse(_loud(clicked, rate)(1.9, 2.1))
