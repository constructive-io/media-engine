"""Layers: how a line is said, laid over what it says. No model is run; the words are compared."""

import json
import tempfile
import unittest
from pathlib import Path

from constructive_media.speech import layers, numerals

from .test_cli import run


class NumbersSaidTest(unittest.TestCase):
    def test_each_way_of_writing_a_number_is_said(self):
        for written, said in [
            ("$1.5 million", "one point five million dollars"),
            ("$3.50", "three dollars fifty"),
            ("$0.50", "fifty cents"),
            ("$1.05", "one dollar five"),
            ("£3.50", "three pounds fifty"),
            ("1.5M", "one point five million"),
            ("$2B raised", "two billion dollars raised"),
            ("$10k", "ten thousand dollars"),
            ("10x faster", "ten x faster"),
            ("Q1", "Q one"),
            ("70+%", "seventy plus percent"),
            ("95 +% of them", "ninety-five plus percent of them"),
            ("50+ teams", "fifty plus teams"),
            ("the 1000s", "the thousands"),
            ("the 100s", "the hundreds"),
            ("3-5 years", "three to five years"),
            ("¢50", "fifty cents"),
            ("1¢", "one cent"),
            ("at 3:30, 3:05 or 10:00", "at three thirty, three oh five or ten o'clock"),
            ("open 24/7", "open twenty-four seven"),
            # Already right before, and still.
            ("1700", "seventeen hundred"),
            ("2016", "twenty sixteen"),
            ("2005", "two thousand five"),
            ("1,500,000", "one million five hundred thousand"),
            ("the 21st", "the twenty-first"),
            ("12%", "twelve percent"),
            ("the 1990s", "the nineteen nineties"),
        ]:
            with self.subTest(written=written):
                self.assertEqual(numerals.aloud(written), said)

    def test_a_number_that_is_part_of_a_word_is_left(self):
        for written in ("a v2 build", "5m away", "an M2 chip", "0x1F"):
            with self.subTest(written=written):
                self.assertEqual(numerals.aloud(written), written)


class PresetsTest(unittest.TestCase):
    def test_acronyms_are_spelled_out_and_words_in_capitals_are_left(self):
        for written, said in [
            ("on FAQ", "on F A Q"),
            ("the CVEs", "the C V Es"),
            ("the API's limits", "the A P I's limits"),
            ("R&D", "R and D"),
            ("an AI-made page", "an A I-made page"),
            ("NASA flew", "NASA flew"),
            ("I said NO, NEVER.", "I said NO, NEVER."),
            ("World War II", "World War II"),
            ("I am here", "I am here"),
            ("the U.S. office", "the U.S. office"),
        ]:
            with self.subTest(written=written):
                self.assertEqual(layers.acronyms(written), said)
        self.assertEqual(layers.acronyms("NOAA and FAQ", keep=["NOAA"]), "NOAA and F A Q")

    def test_an_address_is_read_out(self):
        for written, said in [
            ("see example.com today", "see example dot com today"),
            ("docs.example.io/start", "docs dot example dot I O slash start"),
            ("www.example.org", "W W W dot example dot org"),
            ("https://example.dev", "example dot dev"),
            ("write to host@example.com", "write to host at example dot com"),
            ("e.g. this, i.e. that", "e.g. this, i.e. that"),
            ("in the U.S. now", "in the U.S. now"),
            ("Node.js", "Node.js"),
        ]:
            with self.subTest(written=written):
                self.assertEqual(layers.web(written), said)

    def test_fillers_are_left_out_with_their_commas(self):
        for written, said in [
            ("Um, I can start.", "I can start."),
            ("I, uh, think so.", "I think so."),
            ("So, um.", "So."),
            ("Hmm, maybe. Uh, yes.", "Maybe. Yes."),
            ("An umbrella, a hummingbird, uh-huh.", "An umbrella, a hummingbird, uh-huh."),
            ("Nothing to leave out.", "Nothing to leave out."),
        ]:
            with self.subTest(written=written):
                self.assertEqual(layers.fillers(written), said)

    def test_a_yes_stays_and_a_line_of_only_fillers_is_left_alone(self):
        for written, said in [
            ("Well, what? Mm hmm. What?", "Well, what? Mm hmm. What?"),
            ("Mm-hmm, I agree.", "Mm-hmm, I agree."),
            ("Uh-huh. Hmm, so, um, yes.", "Uh-huh. So yes."),
            ("What? Um. Why?", "What? Why?"),
            ("Um. Why?", "Why?"),
            ("  Um. Why?", "Why?"),
            ("Um. Uh. Why?", "Why?"),
            ("What? Um. Uh. Why?", "What? Why?"),
            ("Uh, um... Right.", "Right."),
            ("Um, I thought... maybe.", "I thought... maybe."),
            ("Wait... um, what?", "Wait... what?"),
            ("Um.", "Um."),
            ("Uh, um...", "Uh, um..."),
        ]:
            with self.subTest(written=written):
                self.assertEqual(layers.fillers(written), said)

    def test_tech_words_are_said_as_they_are_said(self):
        self.assertEqual(layers.words_said("PostgreSQL behind nginx", layers.TECH), "Postgres Q L behind engine X")
        # Only the word as it is written.
        self.assertEqual(layers.words_said("an engineer's nginxlike thing", layers.TECH), "an engineer's nginxlike thing")


class WordsTest(unittest.TestCase):
    def test_a_word_list_puts_back_what_was_misheard_as_mend_does(self):
        words = layers.Words.of({"heard": {"Lumen": ["loo men", "lumin"], "Vela": "vella"},
                                 "say": {"Qx": "queue ex"}, "keep": ["NOAA"]})
        self.assertEqual(words("The Loo Men team, lumin's Qx and two vellas"),
                         "The Lumen team, Lumen's queue ex and two Velas")

    def test_a_word_list_is_read_and_checked(self):
        with tempfile.TemporaryDirectory() as folder:
            good = Path(folder) / "words.json"
            good.write_text(json.dumps({"say": {"Qx": "queue ex"}}))
            self.assertEqual(layers.Words.read(good).name, "words.json")
            for given, says in [
                ([], "is an object"),
                ({"sounds": {}}, "not sounds"),
                ({"heard": {"Lumen": 3}}, "misheard as"),
                ({"say": {"Qx": ["a"]}}, "how it is said"),
                ({"keep": "NOAA"}, "a list"),
            ]:
                with self.subTest(given=given), self.assertRaisesRegex(layers.LayerError, says):
                    layers.Words.of(given)
            broken = Path(folder) / "broken.json"
            broken.write_text("{")
            with self.assertRaisesRegex(layers.LayerError, "not JSON"):
                layers.Words.read(broken)
            with self.assertRaisesRegex(layers.LayerError, "cannot be read"):
                layers.Words.read(Path(folder) / "missing.json")


class ChosenTest(unittest.TestCase):
    LINE = "Um, in 2020 we put example.com on FAQ."

    def test_the_defaults_are_numbers_web_and_acronyms(self):
        chosen = layers.chosen(None)
        self.assertEqual(chosen.names, ["numbers", "web", "acronyms"])
        self.assertEqual(chosen(self.LINE), "Um, in twenty twenty we put example dot com on F A Q.")
        self.assertEqual(chosen.fired(self.LINE), ["numbers", "web", "acronyms"])
        self.assertEqual(layers.chosen("default").names, chosen.names)

    def test_any_layer_can_be_switched_off_and_none_leaves_the_line_as_written(self):
        self.assertEqual(layers.chosen("default,-acronyms").names, ["numbers", "web"])
        self.assertEqual(layers.chosen("-acronyms").names, ["numbers", "web"])
        self.assertEqual(layers.chosen("-numbers,fillers").names, ["fillers", "web", "acronyms"])
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "-words.json").write_text("{}")
            self.assertEqual(layers.chosen("-words.json", here=folder).names, ["-words.json"])
        self.assertEqual(layers.chosen("none").names, [])
        self.assertEqual(layers.chosen("none")(self.LINE), self.LINE)
        self.assertEqual(layers.chosen(["default", "none", "web"]).names, ["web"])

    def test_the_order_is_fixed_whatever_order_they_are_asked_in(self):
        asked = layers.chosen("acronyms,numbers,fillers,tech-words,web")
        self.assertEqual(asked.names, list(layers.PRESETS))
        self.assertEqual(asked(self.LINE), "In twenty twenty we put example dot com on F A Q.")

    def test_a_word_list_comes_first_and_its_keep_holds_for_acronyms(self):
        with tempfile.TemporaryDirectory() as folder:
            Path(folder, "words.json").write_text(json.dumps({"heard": {"FAQ": ["a fack"]}, "keep": ["NOAA"]}))
            chosen = layers.chosen("default,words.json", here=folder)
            self.assertEqual(chosen.names, ["words.json", "numbers", "web", "acronyms"])
            # The word list puts the name back first, and spelling it out comes after.
            self.assertEqual(chosen("on a fack with NOAA"), "on F A Q with NOAA")

    def test_a_name_nobody_knows_is_refused_with_the_nearest(self):
        with self.assertRaisesRegex(layers.LayerError, "no layer is called 'nmbers'. Did you mean `numbers`"):
            layers.chosen("nmbers")


class ComparedTest(unittest.TestCase):
    def test_a_line_given_through_layers_matches_what_a_transcriber_writes(self):
        from constructive_media.audio import check

        given = layers.chosen("default")("We moved 70% to FAQ, see example.com, and fixed the CVEs in Q1.")
        heard = "We moved 70% to FAQ, see example.com, and fixed the CVEs in Q1."
        verdict = check.check(given, heard)
        self.assertEqual((verdict.ok, verdict.word_error), (True, 0.0))
        heard_in_words = "We moved seventy percent to F.A.Q., see example dot com, and fixed the CVEs in Q one."
        self.assertEqual(check.word_error(given, heard_in_words), 0.0)


class DryRunTest(unittest.TestCase):
    def test_the_dry_run_prints_each_line_said_differently_and_says_nothing(self):
        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "talk.conv"
            script.write_text("@characters\nHOST: { persona: host }\nGUEST: { persona: guest }\n---\n"
                              "HOST: In 2020 we moved to FAQ.\nGUEST: Um, thanks.\nHOST: See you.\n")
            status, out, err = run("say", str(script), "--dry-run")
            self.assertEqual((status, err), (0, ""))
            self.assertIn("[001] HOST  (numbers, acronyms)", out)
            self.assertIn("   -> In twenty twenty we moved to F A Q.", out)
            self.assertIn("1 line said differently from how it is written; layers: numbers, web, acronyms", out)
            status, out, _ = run("say", str(script), "--dry-run", "--layers", "default,fillers")
            self.assertIn("[002] GUEST  (fillers)", out)
            self.assertIn("   -> Thanks.", out)
            status, out, _ = run("say", str(script), "--dry-run", "--layers", "none")
            self.assertIn("0 lines said differently", out)
            status, _, err = run("say", str(script), "--dry-run", "--layers", "nmbers")
            self.assertEqual(status, 2)
            self.assertIn("Did you mean `numbers`", err)
            status, _, err = run("say", str(script))
            self.assertEqual(status, 2)
            self.assertIn("give the file to write", err)

    def test_words_given_with_a_voice_are_printed_as_they_would_be_said(self):
        status, out, _ = run("say", "--voice", "host", "Up 10x since 2016.", "--dry-run")
        self.assertEqual((status, out), (0, "Up ten x since twenty sixteen.\n"))


if __name__ == "__main__":
    unittest.main()
