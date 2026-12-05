"""Evals: every step that makes something is checked, with a bar to pass and a set number of tries.

No model speaks or listens here: stand-ins do, and are told what to get wrong.
"""

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from constructive_media import adapters, evals
from constructive_media.audio import check
from constructive_media.speech import GivenVoices, Voice

from .support import HAVE_FFMPEG, HAVE_NUMPY, Listener, Speaker, needs_ffmpeg, needs_numpy
from .test_cli import run

if HAVE_NUMPY:
    from constructive_media.audio import line

ADA = Voice("ada", profile="ada-plain")


def entry_point(name, loaded):
    return SimpleNamespace(name=name, load=lambda: loaded, dist=SimpleNamespace(name="a-plugin"))


def picky(case):
    """A plugin's own speech eval: no line may be heard with the word "lantern" in it."""
    ok = "lantern" not in case["heard"].lower()
    return evals.Score(ok, 1.0 if ok else 0.0, "" if ok else "said lantern")


class Kept(unittest.TestCase):
    def test_the_engine_brings_an_eval_for_speech_one_for_transcription_and_one_for_reading(self):
        kept = evals.Evals()
        self.assertEqual([one.name for one in kept.of("speech")], ["said"])
        self.assertEqual([one.name for one in kept.of("transcription")], ["words"])
        self.assertEqual([one.name for one in kept.of("reading")], ["words"])
        self.assertEqual(kept.slots(), ["detection", "reading", "speech", "transcription"])
        for one in kept.of("speech") + kept.of("transcription") + kept.of("reading"):
            with self.subTest(eval=one.name):
                self.assertTrue(0 < one.bar <= 1)
                self.assertGreaterEqual(one.tries, 1)
                self.assertEqual(one.origin, adapters.BUILTIN)

    @needs_numpy
    def test_the_tries_a_line_gets_are_the_speech_evals(self):
        self.assertEqual(line.ATTEMPTS, evals.Evals().of("speech")[0].tries)

    def test_a_plugin_adds_its_eval_on_top_of_the_engines(self):
        kept = evals.Evals()
        added = kept.discover([entry_point("picky", evals.Eval("speech", "picky", picky, bar=1.0))])
        self.assertEqual([one.name for one in added], ["picky"])
        self.assertEqual([one.name for one in kept.of("speech")], ["said", "picky"])
        self.assertEqual(kept.of("speech")[1].origin, "a-plugin")

    def test_a_plugin_may_hand_over_a_list_or_a_function(self):
        kept = evals.Evals()
        kept.discover([entry_point("two", lambda: [evals.Eval("speech", "one", picky), evals.Eval("speech", "two", picky)])])
        self.assertEqual([one.name for one in kept.of("speech")], ["said", "one", "two"])

    def test_a_broken_plugin_is_passed_over_with_a_warning(self):
        def broken():
            raise ImportError("nothing here")

        kept = evals.Evals()
        with self.assertWarnsRegex(RuntimeWarning, "nothing here"):
            kept.discover([SimpleNamespace(name="broken", load=broken, dist=None)])
        with self.assertWarnsRegex(RuntimeWarning, "not an eval"):
            kept.discover([entry_point("odd", 3)])
        self.assertEqual([one.name for one in kept.of("speech")], ["said"])

    def test_an_eval_for_a_slot_nobody_knows_is_refused(self):
        with self.assertRaisesRegex(adapters.AdapterError, "unknown slot 'sound'"):
            evals.Evals().add(evals.Eval("sound", "x", picky))
        with self.assertRaisesRegex(ValueError, "bar"):
            evals.Eval("speech", "x", picky, bar=1.5)
        with self.assertRaisesRegex(ValueError, "tries"):
            evals.Eval("speech", "x", picky, tries=0)


class Judged(unittest.TestCase):
    def test_the_speech_check_through_the_hook_is_the_check(self):
        kept = evals.Evals()
        for meant, heard, reference in [
            ("The lantern is lit.", "The lantern is lit.", ""),
            ("The lantern is lit at dusk.", "ba ko mi ru te la", ""),
            ("Good evening to you all.", "harbour good evening to you all", "down at the harbour"),
        ]:
            with self.subTest(heard=heard):
                self.assertEqual(evals.speech(meant, heard, reference=reference, kept=kept),
                                 check.check(meant, heard, reference=reference))

    def test_a_plugin_eval_that_fails_fails_the_line_and_says_why(self):
        kept = evals.Evals()
        kept.add(evals.Eval("speech", "picky", picky, origin="a-plugin"))
        verdict = evals.speech("The lantern is lit.", "The lantern is lit.", kept=kept)
        self.assertEqual((verdict.ok, verdict.reason), (False, "picky: said lantern"))
        self.assertTrue(evals.speech("The lamp is lit.", "The lamp is lit.", kept=kept).ok)

    def test_a_plugin_eval_that_breaks_fails_the_line_and_does_not_stop_the_script(self):
        def broken(case):
            raise RuntimeError("no model")

        kept = evals.Evals()
        kept.add(evals.Eval("speech", "broken", broken, origin="a-plugin"))
        verdict = evals.speech("The lamp is lit.", "The lamp is lit.", kept=kept)
        self.assertEqual((verdict.ok, verdict.reason), (False, "broken: no model"))


@needs_numpy
@needs_ffmpeg
class Tried(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_a_line_a_plugin_eval_fails_is_said_again_and_marked_when_out_of_tries(self):
        kept = evals.Evals()
        kept.add(evals.Eval("speech", "picky", picky, origin="a-plugin"))
        speaker = Speaker()
        with mock.patch.object(evals, "registered", return_value=kept):
            take = line.speak("The lantern is lit at dusk.", ADA, self.folder, synthesizer=speaker,
                              transcriber=Listener(speaker), seed=500)
        self.assertEqual(take.status, line.NEEDS_REVIEW)
        self.assertEqual(take.verdict.reason, "picky: said lantern")
        # Never more than the tries and the seeds after them: nothing loops forever.
        self.assertEqual(len(speaker.asked), line.ATTEMPTS)

    def test_a_line_that_passes_every_eval_is_said_once(self):
        kept = evals.Evals()
        kept.add(evals.Eval("speech", "picky", picky, origin="a-plugin"))
        speaker = Speaker()
        with mock.patch.object(evals, "registered", return_value=kept):
            take = line.speak("The lamp is lit at dusk.", ADA, self.folder, synthesizer=speaker,
                              transcriber=Listener(speaker), seed=500)
        self.assertEqual((take.status, len(speaker.asked)), (line.CLEAN, 1))


@needs_numpy
@needs_ffmpeg
class Ran(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.voices = GivenVoices([ADA])

    def ran(self, slot, *, hears=None, **how):
        speaker = Speaker()
        listener = Listener(speaker, hears)
        told = evals.run(slot, persona="ada", voices=self.voices, synthesizer=lambda engine: speaker,
                         transcriber=listener, folder=self.folder / "takes", record=self.folder / "evals.jsonl",
                         **how)
        return told, speaker

    def test_speech_is_run_on_made_up_lines_and_written_down_with_the_models_name(self):
        told, speaker = self.ran("speech")
        self.assertEqual((told["slot"], told["eval"], told["adapter"], told["model"]),
                         ("speech", "said", "stand-in", "made-up-voice"))
        self.assertEqual((told["good"], told["of"], told["passed"]), (8, 8, True))
        self.assertEqual(len(speaker.asked), 8)
        written = [json.loads(one) for one in (self.folder / "evals.jsonl").read_text().splitlines()]
        self.assertEqual(len(written), 1)
        self.assertEqual({key: written[0][key] for key in ("slot", "adapter", "model", "passed")},
                         {"slot": "speech", "adapter": "stand-in", "model": "made-up-voice", "passed": True})
        self.assertIn("when", written[0])
        self.assertEqual(len(written[0]["lines"]), 8)

    def test_a_slot_below_its_bar_fails_and_each_run_is_added_to_the_record(self):
        told, _ = self.ran("speech", hears=lambda text, seed: "ba ko mi ru te la no si" if "," in text else text)
        self.assertFalse(told["passed"])
        self.assertLess(told["good"], told["of"])
        bad = [one for one in told["lines"] if not one["ok"]]
        self.assertTrue(all(one["reason"] == check.GARBLED for one in bad))
        self.ran("speech")
        self.assertEqual(len((self.folder / "evals.jsonl").read_text().splitlines()), 2)

    def test_transcription_counts_wrong_words_against_lines_whose_words_are_known(self):
        told, _ = self.ran("transcription", hears=lambda text, seed: text.replace("harbour", "harbor master house"))
        self.assertEqual((told["slot"], told["eval"], told["model"]), ("transcription", "words", "made-up-ears"))
        self.assertEqual((told["good"], told["of"], told["passed"]), (7, 8, True))
        missed = [one for one in told["lines"] if not one["ok"]]
        self.assertEqual(len(missed), 1)
        self.assertIn("harbor master house", missed[0]["heard"])
        self.assertGreater(missed[0]["word_error"], 0)
        self.assertGreater(told["word_error"], 0)

    def test_every_eval_on_the_slot_is_run_and_the_slot_passes_only_when_all_do(self):
        kept = evals.Evals()
        no_harbour = lambda case: evals.Score("harbour" not in case["heard"], 1.0)  # noqa: E731
        kept.add(evals.Eval("speech", "picky", no_harbour, bar=1.0, origin="a-plugin"))
        told, _ = self.ran("speech", kept=kept)
        self.assertEqual([one["eval"] for one in told["evals"]], ["said", "picky"])
        self.assertEqual([one["passed"] for one in told["evals"]], [True, False])
        self.assertFalse(told["passed"])

    def test_a_slot_with_no_eval_is_refused(self):
        with self.assertRaisesRegex(evals.EvalError, "no eval for 'faces'; there are evals for: detection, reading, speech, transcription"):
            self.ran("faces")


@needs_numpy
@needs_ffmpeg
class Command(unittest.TestCase):
    def test_media_eval_runs_a_slot_with_stand_ins_and_says_how_it_did(self):
        speaker = Speaker()
        registry = adapters.Registry()
        registry.register(adapters.Adapter("speech", "stand-in", lambda: speaker, "LicenseRef-made-up",
                                           origin="a-plugin"), default=True)
        registry.register(adapters.Adapter("transcription", "stand-in", lambda: Listener(speaker),
                                           "LicenseRef-made-up", origin="a-plugin"), default=True)
        with tempfile.TemporaryDirectory() as folder, \
                mock.patch("constructive_media.adapters._registry", registry), \
                mock.patch("constructive_media.speech.StoredVoices", lambda: GivenVoices([ADA])):
            record = Path(folder) / "evals.jsonl"
            status, out, err = run("eval", "speech", "--voice", "ada", "--adapter", "stand-in",
                                   "--out", str(Path(folder) / "takes"), "--record", str(record))
            self.assertEqual((status, err), (0, ""))
            self.assertIn("speech (stand-in, made-up-voice): said: 8 of 8 lines passed, bar 80%: passed", out)
            self.assertEqual(json.loads(record.read_text())["adapter"], "stand-in")
            status, out, err = run("eval", "faces", "--voice", "ada", "--record", str(record))
            self.assertEqual(status, 2)
            self.assertIn("no eval for 'faces'", err)


if __name__ == "__main__":
    unittest.main()
