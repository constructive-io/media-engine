import contextlib
import io
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from constructive_media import __version__, cli
from constructive_media.transcription import Segment, Word

from .support import (
    HAVE_FFMPEG,
    HAVE_NUMPY,
    TEST_DATABASE_VARIABLE,
    ByNote,
    DatabaseTest,
    make_video,
    make_voices,
)


def run(*arguments):
    """Run a command; return its exit status, what it printed, and its errors."""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            status = cli.main(list(arguments))
        except SystemExit as stopped:
            status = stopped.code
    return status, out.getvalue(), err.getvalue()


class CommandLineTest(unittest.TestCase):
    def test_every_command_is_registered_with_help(self):
        status, out, _ = run("--help")
        self.assertEqual(status, 0)
        for command in ("ingest", "lineage", "outputs", "shots", "frames", "signatures", "detect",
                        "transcribe", "vocabulary", "mend", "relisten",
                        "diarize", "speakers", "name", "group", "match", "sync",
                        "takes", "take", "overlap", "pull",
                        "passages", "flag", "flags", "score", "rank", "recipe", "judge", "index", "search", "fit", "models", "assemble", "cutaways", "styles",
                        "compile", "selectors", "timelines",
                        "loudness", "audible", "laughter", "coordination",
                        "wear", "microphones",
                        "timeline", "note", "keep", "cut", "prefer", "pairs", "decisions", "script", "render", "relink", "export",
                        "conv", "transcript", "write", "life", "proof", "persona", "personas", "voices", "voice", "say", "purge", "reference", "clean", "audition", "blend", "mimic", "revoice", "separate", "library", "talk",
                        "lipsync",
                        "film", "still", "stage", "print", "init",
                        "generate", "generations", "collect", "synthetic",
                        "status", "adapters", "eval", "fillers"):
            self.assertIn(command, out)

    def test_fillers_says_what_is_missing_before_it_listens(self):
        with tempfile.TemporaryDirectory() as folder:
            clip = Path(folder) / "talk.wav"
            clip.write_bytes(b"")
            for given, says in [(("/no/such.mp4",), "recording /no/such.mp4: no such file"),
                                ((str(clip), "--apply", "/no/plan.json"), "--apply /no/plan.json: no such file")]:
                with self.subTest(says=says):
                    status, _, err = run("fillers", *given[:1], folder, *given[1:])
                    self.assertEqual(status, 1)
                    self.assertIn(says, err)
                    self.assertNotIn("Traceback", err)
            if not HAVE_NUMPY:
                return
            plan = Path(folder) / "plan.json"
            plan.write_text('{"edits": [{"no": 1}]}')
            from constructive_media.fillers import pipeline

            with mock.patch.object(pipeline, "analyse", return_value=[]), mock.patch.object(pipeline, "probe"):
                status, _, err = run("fillers", str(clip), folder, "--apply", str(plan))
            self.assertEqual(status, 1)
            self.assertIn("media fillers:", err)

    def test_eval_leaves_its_takes_in_the_engines_home_not_where_it_was_run(self):
        from constructive_media import evals

        with tempfile.TemporaryDirectory() as home:
            seen = {}

            def fake(slot, **given):
                seen.update(given)
                return {"lines": [], "folder": str(given["folder"]), "record": "r", "passed": True}

            with mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_HOME": home}), mock.patch.object(evals, "run", fake):
                self.assertEqual(run("eval", "speech", "--voice", "ada")[0], 0)
            self.assertEqual(Path(seen["folder"]), Path(home) / "evals" / "speech-default")

    @unittest.skipUnless(HAVE_FFMPEG, "ffmpeg is needed")
    def test_transcript_says_plainly_when_there_is_nothing_to_hear(self):
        with tempfile.TemporaryDirectory() as folder:
            words = Path(folder) / "notes.mp4"
            words.write_text("not a recording")
            silent = Path(folder) / "silent.mp4"
            subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "color=c=black:s=64x64:d=1",
                            str(silent)], check=True)
            for given, says in [(words, "not a recording ffmpeg can read"), (silent, "no sound in it")]:
                with self.subTest(says=says):
                    status, _, err = run("transcript", str(given), str(Path(folder) / "out.conv"))
                    self.assertEqual(status, 2)
                    self.assertIn(says, err)

    def test_a_number_of_people_is_one_at_least(self):
        for command in ("transcript", "diarize"):
            for count in ("0", "-2", "x"):
                with self.subTest(command=command, count=count):
                    status, _, err = run(command, *(["talk.wav", "talk.conv"] if command == "transcript" else []),
                                         f"--voices={count}")
                    self.assertEqual(status, 2)
                    self.assertIn("--voices", err)

    def test_version(self):
        self.assertEqual(run("--version")[:2], (0, f"constructive-media {__version__}\n"))

    def test_a_command_is_required_and_must_exist(self):
        self.assertEqual(run()[0], 2)
        self.assertEqual(run("no-such-command")[0], 2)
        self.assertEqual(run("frames", "--per-shot", "9")[0], 2)

    def test_adapters_lists_every_slot_and_marks_the_one_in_use(self):
        status, out, _ = run("adapters")
        self.assertEqual(status, 0)
        for slot in ("database:", "detection:", "effects:", "speech:"):
            self.assertIn(slot, out)
        self.assertRegex(out, r"\* pg8000 +BSD-3-Clause +builtin")
        self.assertRegex(out, r"\* ffmpeg +MIT +builtin")
        self.assertRegex(out, r"\* whispercpp +MIT +builtin")
        self.assertIn("(nothing installed)", out)

    def test_a_database_that_cannot_be_reached_is_one_line_not_a_traceback(self):
        nowhere = {"CONSTRUCTIVE_MEDIA_DATABASE_URL": "postgres://127.0.0.1:1/nowhere",
                   "CONSTRUCTIVE_MEDIA_HOME": "/nowhere"}
        with mock.patch.dict(os.environ, nowhere), mock.patch("constructive_media.db._shared", None):
            status, out, err = run("status")
        self.assertEqual(status, 1)
        self.assertTrue(err.startswith("media: "), err)
        self.assertEqual(len(err.splitlines()), 1)
        self.assertNotIn("Traceback", out + err)

    def test_a_missing_optional_package_is_named(self):
        missing = ModuleNotFoundError("No module named 'numpy'", name="numpy")
        with mock.patch("constructive_media.video.analyze.shots", side_effect=missing):
            status, _, err = run("shots")
        self.assertEqual(status, 1)
        self.assertIn("'numpy'", err)
        self.assertEqual(len(err.splitlines()), 1)

    def test_a_bad_setting_is_reported_the_same_way(self):
        with mock.patch.dict(os.environ, {"CONSTRUCTIVE_MEDIA_DATABASE_URL": "mysql://db.example.test/x"}):
            status, _, err = run("status")
        self.assertEqual((status, err.startswith("media: ")), (1, True))

    def test_a_recogniser_that_cannot_run_is_reported_the_same_way(self):
        from constructive_media.models import ModelError
        from constructive_media.transcription import TranscriptionError

        for failure in (TranscriptionError("the 'whisper-cli' program was not found"),
                        ModelError("no transcription model called 'enormous'")):
            with self.subTest(failure=type(failure).__name__), \
                    mock.patch("constructive_media.audio.transcripts.transcribe", side_effect=failure), \
                    mock.patch("constructive_media.transcription.transcriber"):
                status, _, err = run("transcribe")
            self.assertEqual((status, err), (1, f"media: {failure}\n"))


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
class CommandsAgainstADatabaseTest(DatabaseTest):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name).resolve()
        cls.video = make_video(cls.root / "footage" / "three.mp4")

    def setUp(self):
        super().setUp()
        environment = mock.patch.dict(os.environ, {
            "CONSTRUCTIVE_MEDIA_HOME": str(self.root / "home"),
            "CONSTRUCTIVE_MEDIA_DATABASE_URL": os.environ[TEST_DATABASE_VARIABLE],
        })
        environment.start()
        self.addCleanup(environment.stop)

    def test_from_a_folder_of_footage_to_shots_frames_and_signatures(self):
        status, out, _ = run("ingest", str(self.root / "footage"), "--project", "demo")
        self.assertEqual(status, 0)
        self.assertIn("ingested", out)
        self.assertIn("1 of 1 files registered", out)

        match = ("--match", "footage/three")
        self.assertIn("3 shots  three.mp4", run("shots", *match)[1])
        self.assertIn("3 frames saved", run("frames", *match, "--per-shot", "1")[1])
        self.assertIn("3 shots signed", run("signatures", *match)[1])
        self.assertIn("0 videos split into shots", run("shots", *match)[1])

        status, out, _ = run("status")
        self.assertEqual(status, 0)
        self.assertIn(self.database.name, out)
        self.assertIn(str(self.root / "home" / "work"), out)
        self.assertRegex(out, r"shots +\d+")
        self.assertNotIn("not deployed", out)

    def test_lineage_of_a_file_nothing_recorded(self):
        status, out, _ = run("lineage", str(self.video))
        self.assertEqual(status, 1)
        self.assertIn("no record of", out)

    def test_a_folder_with_nothing_readable_fails(self):
        empty = self.root / "broken"
        empty.mkdir(exist_ok=True)
        (empty / "broken.mp4").write_bytes(b"not a video")
        status, out, _ = run("ingest", str(empty))
        self.assertEqual(status, 1)
        self.assertIn("0 of 1 files registered", out)


class Listener:
    """A recogniser that hears one sentence in everything."""

    name = "fake"

    def __init__(self, line="We sailed at dawn.", sure=None, model="fake-1"):
        self.line, self.sure, self.model = line, sure, model
        self.asked = []

    def transcribe(self, audio, *, language="en", prompt=None):
        self.asked.append((audio.name, language, prompt))
        words = tuple(Word(n * 0.5, n * 0.5 + 0.4, word) for n, word in enumerate(self.line.split()))
        return [Segment(0.0, 2.0, self.line, words, avg_logprob=self.sure)]


class ListeningCommandsTest(DatabaseTest):
    def setUp(self):
        super().setUp()
        environment = mock.patch.dict(os.environ, {
            "CONSTRUCTIVE_MEDIA_HOME": "/made-up/home",
            "CONSTRUCTIVE_MEDIA_DATABASE_URL": os.environ[TEST_DATABASE_VARIABLE],
        })
        environment.start()
        self.addCleanup(environment.stop)

    def test_terms_are_added_listed_and_listened_for(self):
        self.assertEqual(run("vocabulary", "Zentrova", "Ottoline Varga", "--project", "made-up-harbour",
                             "--kind", "company")[:2], (0, "2 of 2 terms added\n"))
        self.assertEqual(run("vocabulary", "Zentrova", "--project", "made-up-harbour")[1], "0 of 1 terms added\n")
        status, out, _ = run("vocabulary", "--project", "made-up-harbour")
        self.assertEqual(status, 0)
        self.assertIn("  Ottoline Varga\n  Zentrova\n", out)
        self.assertRegex(out, r"\n\d+ terms\n$")

        self.query(
            """INSERT INTO media.assets (medium, path, content_hash, has_audio, project)
               VALUES ('audio', '/made-up/harbour.wav', 'made-up-harbour', true, 'made-up-harbour') RETURNING id""")
        listener = Listener()
        with mock.patch("constructive_media.transcription.transcriber", return_value=listener) as chosen:
            status, out, _ = run("transcribe", "--match", "^/made-up/", "--language", "fr", "--adapter", "fake")
            again = run("transcribe", "--match", "^/made-up/", "--no-vocabulary")[1]
            forced = run("transcribe", "--match", "^/made-up/", "--no-vocabulary", "--force")[1]
        self.assertEqual(status, 0)
        self.assertEqual(out, "      1 segments  harbour.wav\n1 recordings transcribed with fake (fake-1)\n")
        self.assertEqual(again, "0 recordings transcribed with fake (fake-1)\n")
        self.assertIn("1 recordings transcribed", forced)
        chosen.assert_any_call("fake")
        (name, language, prompt), (_, _, unprompted) = listener.asked
        self.assertEqual((name, language, unprompted), ("harbour.wav", "fr", None))
        self.assertIn("Ottoline Varga, Zentrova", prompt)

        status, out, _ = run("status")
        self.assertRegex(out, r"segments +\d+")
        self.assertRegex(out, r"words +\d+")

    def recording(self, name, seconds=120.0):
        self.query(
            """INSERT INTO media.assets (medium, path, content_hash, has_audio, project, duration_s)
               VALUES ('audio', %s, %s, true, 'made-up-harbour', %s) RETURNING id""",
            (f"/made-up/{name}", f"made-up-{name}", seconds))

    def test_a_mishearing_is_recorded_mended_and_put_back(self):
        self.recording("harbour.wav")
        with mock.patch("constructive_media.transcription.transcriber",
                        return_value=Listener("We met sentrova at dawn.")):
            run("transcribe", "--match", "^/made-up/", "--project", "made-up-harbour", "--speaker", "Ottoline")
        self.assertEqual(self.query("SELECT speaker FROM media_video.segments s JOIN media.assets a "
                                    "ON a.id = s.asset_id WHERE a.path = '/made-up/harbour.wav'"), [("Ottoline",)])

        self.assertEqual(run("vocabulary", "Zentrova", "--heard-as", "sentrova", "--heard-as", "zen trova",
                             "--project", "made-up-harbour")[:2],
                         (0, "Zentrova is heard as 2 more: `media mend` puts them right\n"))
        self.assertIn("  Zentrova  (heard as: sentrova, zen trova)\n", run("vocabulary", "--project", "made-up-harbour")[1])
        status, _, err = run("vocabulary", "Zentrova", "Varga", "--heard-as", "sentrova")
        self.assertEqual((status, err), (2, "media: --heard-as is what one term is misheard as: give the one term\n"))
        status, _, err = run("vocabulary", "Ottoline Varga", "--heard-as", "varga")
        self.assertEqual(status, 1)
        self.assertIn("is part of", err)

        status, out, _ = run("mend", "--match", "^/made-up/", "--dry-run")
        self.assertEqual(status, 0)
        self.assertEqual(out, "  harbour.wav  0:00  sentrova -> Zentrova\n"
                              "      We met sentrova at dawn.\n"
                              "   -> We met Zentrova at dawn.\n"
                              "1 lines in 1 recordings would be mended; nothing was written\n")
        self.assertIn("1 lines mended in 1 recordings", run("mend", "--match", "^/made-up/")[1])
        self.assertEqual(run("mend", "--match", "^/made-up/")[1],
                         "0 lines mended: no recorded mishearing is in any transcript\n")
        self.assertEqual(run("mend", "--match", "^/made-up/", "--undo")[1],
                         "1 lines put back to what the recogniser wrote, 1 corrections dropped\n")
        self.assertEqual(run("mend", "--undo", "--dry-run")[0], 2)

    def test_another_projects_terms_can_be_listened_for(self):
        self.recording("harbour.wav")
        run("vocabulary", "Quillfeather", "--project", "made-up-market")
        heard = []

        class Noting(Listener):
            def transcribe(self, audio, *, language="en", prompt=None):
                heard.append(prompt)
                return super().transcribe(audio, language=language, prompt=prompt)

        with mock.patch("constructive_media.transcription.transcriber", return_value=Noting("The tide is in.")):
            run("transcribe", "--match", "^/made-up/")
            run("transcribe", "--match", "^/made-up/", "--force", "--vocabulary-of", "made-up-market")
        self.assertEqual(["Quillfeather" in (prompt or "") for prompt in heard], [False, True])

    def test_the_weakest_recordings_are_listened_to_again(self):
        self.recording("harbour.wav")
        self.recording("market.wav")
        with mock.patch("constructive_media.transcription.transcriber",
                        return_value=Listener("The tied is in.", sure=-0.9, model="quick-1")):
            run("transcribe", "--match", "^/made-up/harbour")
        with mock.patch("constructive_media.transcription.transcriber",
                        return_value=Listener("Fresh fish today.", sure=-0.1, model="quick-1")):
            run("transcribe", "--match", "^/made-up/market")

        careful = Listener("The tide is in.", sure=-0.3, model="careful-1")
        with mock.patch("constructive_media.transcription.transcriber", return_value=careful) as chosen:
            status, listed, _ = run("relisten", "--match", "^/made-up/", "--dry-run", "--sparse", "0",
                                    "--adapter", "fake")
            self.assertEqual(careful.asked, [])
            narrow = run("relisten", "--match", "^/made-up/", "--dry-run", "--below", "-2", "--sparse", "0")[1]
            status, out, _ = run("relisten", "--match", "^/made-up/", "--language", "fr")
        self.assertEqual(status, 0)
        self.assertEqual(listed, "  sureness -0.90      1 segments  harbour.wav  (quick-1)\n"
                                 "1 recordings would be listened to again with fake (careful-1)\n")
        self.assertEqual(narrow, "0 recordings would be listened to again with fake (careful-1)\n")
        self.assertEqual(out, "  replaced  harbour.wav  sureness -0.90, 1 segments -> sureness -0.30, 1 segments\n"
                              "  kept      market.wav  sureness -0.10, 1 segments -> sureness -0.30, 1 segments\n"
                              "2 recordings listened to again with fake (careful-1): 1 replaced, 1 kept as they were\n"
                              "a replaced transcript has no voices or passages yet: `media diarize`, `media passages`\n")
        self.assertEqual([language for _, language, _ in careful.asked], ["fr", "fr"])
        chosen.assert_any_call("fake")


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
class SpeakerCommandsTest(DatabaseTest):
    @classmethod
    def setUpClass(cls):
        folder = tempfile.TemporaryDirectory()
        cls.addClassCleanup(folder.cleanup)
        cls.root = Path(folder.name).resolve()
        cls.spans = make_voices(cls.root / "meeting.wav", [("ada", 30.0), ("ben", 20.0), ("ada", 0.2)])

    def setUp(self):
        super().setUp()
        environment = mock.patch.dict(os.environ, {
            "CONSTRUCTIVE_MEDIA_HOME": str(self.root / "home"),
            "CONSTRUCTIVE_MEDIA_DATABASE_URL": os.environ[TEST_DATABASE_VARIABLE],
        })
        environment.start()
        self.addCleanup(environment.stop)
        ((self.asset,),) = self.query(
            """INSERT INTO media.assets (medium, path, content_hash, has_audio)
               VALUES ('audio', %s, 'made-up-meeting', true) RETURNING id""", (str(self.root / "meeting.wav"),))
        for index, (start, end) in enumerate(self.spans):
            self.query("""INSERT INTO media_video.segments (asset_id, idx, start_s, end_s, text)
                          VALUES (%s, %s, %s, %s, 'made-up words') RETURNING id""", (self.asset, index, start, end))

    def test_voices_are_found_listened_to_and_named(self):
        cards = self.root / "home" / "work" / "speakers" / str(self.asset)[:8]
        with mock.patch("constructive_media.speakers.embedder", return_value=ByNote()) as chosen:
            status, out, _ = run("diarize", "--match", "meeting", "--adapter", "by-note")
            again = run("diarize")[1]
        chosen.assert_any_call("by-note")
        self.assertEqual(status, 0)
        self.assertEqual(out, (
            "  meeting.wav\n"
            "    voice1       1 segments    0:30\n"
            f"             listen: {cards / 'voice1.wav'}\n"
            "    voice2       1 segments    0:20\n"
            f"             listen: {cards / 'voice2.wav'}\n"
            "    1 segments left unknown: too short or too unclear to tell\n"
            "1 recordings gone over with by-note (by-note-1): 2 voices\n"
        ))
        self.assertEqual(again, "0 recordings gone over with by-note (by-note-1): 0 voices\n")
        self.assertTrue((cards / "voice2.wav").is_file())

        self.assertEqual(run("name", "meeting", "voice1", "Ada Example"),
                         (1, "", "media: nobody is called 'Ada Example' yet; add --new to add them\n"))
        self.assertEqual(run("name", "meeting", "voice1", "Ada Example", "--new")[:2],
                         (0, "voice1 in meeting.wav is Ada Example: 1 segments\n"))
        self.assertEqual(run("name", "meeting", "voice1")[0], 2)
        self.assertEqual(run("name", "meeting", "voice1", "Ada Example", "--clear")[0], 2)

        status, out, _ = run("speakers", "meeting")
        self.assertEqual(status, 0)
        self.assertEqual(out, (
            "  meeting.wav\n"
            "    voice1       1 segments    0:30  Ada Example\n"
            "    voice2       1 segments    0:20\n"
            f"             listen: {cards / 'voice2.wav'}\n"
            "    1 segments unknown\n"
            "1 recordings, 1 voices without a name\n"
        ))
        self.assertEqual(run("name", "meeting", "voice1", "--clear")[:2],
                         (0, "voice1 in meeting.wav has no name: 1 segments\n"))
        self.assertEqual(run("speakers", "no-such-recording")[1], "0 recordings, 0 voices without a name\n")

    def test_voices_can_be_looked_for_without_storing_any(self):
        cards = self.root / "home" / "work" / "speakers" / str(self.asset)[:8]
        with mock.patch("constructive_media.speakers.embedder", return_value=ByNote()):
            status, out, _ = run("diarize", "--dry-run")
            self.assertEqual((status, out), (0, (
                "  meeting.wav\n"
                "    voice1       1 segments    0:30\n"
                "    voice2       1 segments    0:20\n"
                "    1 segments left unknown: too short or too unclear to tell\n"
                "1 recordings gone over with by-note (by-note-1): 2 voices; nothing was stored\n"
            )))
            self.assertEqual(self.query("SELECT count(*) FROM media_video.speaker_clusters"), [(0,)])
            self.assertEqual(self.query("SELECT count(*) FROM media_video.segments WHERE speaker IS NOT NULL"), [(0,)])
            self.assertFalse(cards.exists())
            self.assertEqual(run("speakers")[1], "0 recordings, 0 voices without a name\n")
            # Having looked, the recording is still there to be gone over.
            self.assertEqual(run("diarize", "--no-cards")[1].splitlines()[-1],
                             "1 recordings gone over with by-note (by-note-1): 2 voices")

    def test_each_person_is_added_up_over_every_recording(self):
        ((second,),) = self.query(
            """INSERT INTO media.assets (medium, path, content_hash, has_audio)
               VALUES ('audio', %s, 'made-up-afterwards', true) RETURNING id""",
            (str(self.root / "meeting.wav") + "2",))
        self.assertEqual(run("speakers", "--people")[1], "0 people in 0 recordings, 0 voices without a name\n")
        with mock.patch("constructive_media.speakers.embedder", return_value=ByNote()):
            run("diarize", "--no-cards")
        self.query("""INSERT INTO media_video.speaker_clusters
                          (asset_id, label, n_segments, n_windows, speech_s, method, model, centroid, persona_id)
                      SELECT %s, label, 3, n_windows, 95.4, method, model, centroid, persona_id
                        FROM media_video.speaker_clusters WHERE label = 'voice1' RETURNING id""", (second,))
        run("name", "meeting.wav$", "voice1", "Ada Example", "--new")
        run("name", "meeting.wav2", "voice1", "Ada Example")
        run("name", "meeting.wav$", "voice2", "Ben Example", "--new")
        status, out, _ = run("speakers", "--people")
        self.assertEqual((status, out), (0, (
            "  Ada Example                   4 segments     2:05  in 2 recordings\n"
            "  Ben Example                   1 segments     0:20  in 1 recording\n"
            "2 people in 2 recordings, 0 voices without a name\n"
        )))
        self.assertEqual(run("speakers", "wav2", "--people")[1].splitlines()[0],
                         "  Ada Example                   3 segments     1:35  in 1 recording")

    def test_the_number_of_voices_and_how_alike_they_may_be_are_passed_on(self):
        with mock.patch("constructive_media.speakers.embedder", return_value=ByNote()), \
                mock.patch("constructive_media.speakers.voices.find", return_value=[]) as find:
            run("diarize", "--voices", "2", "--alike", "0.6", "--force", "--no-cards")
        (match,), options = find.call_args
        self.assertEqual((match, options["voices"], options["alike"], options["force"]), (None, 2, 0.6, True))


if __name__ == "__main__":
    unittest.main()
