"""The recorder's server: what it keeps, what it refuses, and whose page it answers."""

from __future__ import annotations

import http.client
import io
import json
import struct
import tempfile
import unittest
import wave
from pathlib import Path
from urllib.parse import quote

from constructive_media.record import RecordError, serve


def _wav(seconds: float = 0.5, rate: int = 16000) -> bytes:
    held = io.BytesIO()
    with wave.open(held, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(struct.pack("<h", 0) * int(seconds * rate))
    return held.getvalue()


class RecorderTest(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.library = Path(self.folder.name)
        (self.library / "media-library.json").write_text(json.dumps({"name": "made-up", "voices": []}))
        self.served = serve.Recorder(self.library, listen=False).start()

    def tearDown(self) -> None:
        self.served.stop()
        self.folder.cleanup()

    def ask(self, method: str, path: str, body: bytes | None = None, headers: dict[str, str] | None = None):
        connection = http.client.HTTPConnection("127.0.0.1", self.served.port, timeout=10)
        connection.request(method, path, body=body, headers=headers or {})
        answer = connection.getresponse()
        data = answer.read()
        connection.close()
        return answer.status, data

    def test_a_folder_with_no_manifest_is_no_library(self) -> None:
        with tempfile.TemporaryDirectory() as empty, self.assertRaises(RecordError):
            serve.Recorder(empty)

    def test_the_library_is_listed(self) -> None:
        status, data = self.ask("GET", "/api/library")
        self.assertEqual(status, 200)
        listed = json.loads(data)
        self.assertEqual(listed["name"], "made-up")
        self.assertEqual(listed["takes"], [])

    def test_a_take_is_kept_under_originals_and_listed(self) -> None:
        status, data = self.ask("POST", "/api/takes?persona=ada&emotion=warm", _wav())
        self.assertEqual(status, 201)
        kept = json.loads(data)["file"]
        self.assertTrue(kept.startswith("originals/takes/ada/warm/"))
        self.assertTrue((self.library / kept).is_file())
        status, data = self.ask("GET", "/api/library")
        self.assertEqual([take["file"] for take in json.loads(data)["takes"]], [kept])
        status, data = self.ask("GET", f"/api/file?file={kept}")
        self.assertEqual(status, 200)
        self.assertEqual(data[:4], b"RIFF")
        status, _ = self.ask("DELETE", f"/api/takes?file={kept}")
        self.assertEqual(status, 200)
        self.assertFalse((self.library / kept).exists())

    def test_names_are_held_to_a_library_s_names(self) -> None:
        for persona in ("Ada", "ada marsh", "../ada", "ada_2", ""):
            status, _ = self.ask("POST", f"/api/takes?persona={quote(persona)}&emotion=warm", _wav())
            self.assertEqual(status, 400, persona)

    def test_only_a_wav_is_kept(self) -> None:
        status, _ = self.ask("POST", "/api/takes?persona=ada&emotion=warm", b"not a recording at all")
        self.assertEqual(status, 400)

    def test_no_file_outside_the_takes_and_clips_is_read(self) -> None:
        (self.library / "secret.txt").write_text("no")
        for given in ("secret.txt", "../secret.txt", "media-library.json", "originals/takes", "/etc/hosts"):
            status, _ = self.ask("GET", f"/api/file?file={given}")
            self.assertEqual(status, 400, given)

    def test_a_page_in_the_library_is_never_served_as_this_servers_own(self) -> None:
        (self.library / "voices").mkdir(exist_ok=True)
        (self.library / "voices" / "help.html").write_text("<script>fetch('/api/library')</script>")
        status, _ = self.ask("GET", "/api/file?file=voices/help.html")
        self.assertEqual(status, 403)

    def test_a_clip_is_refused_without_its_consent(self) -> None:
        _, data = self.ask("POST", "/api/takes?persona=ada&emotion=neutral", _wav())
        take = json.loads(data)["file"]
        for asked in ({}, {"by": "Ada Marsh"}, {"by": "Ada Marsh", "kind": "found"}, {"by": " ", "kind": "own"}):
            body = json.dumps({"persona": "ada", "emotion": "neutral", "take": take, **asked}).encode()
            status, data = self.ask("POST", "/api/clip", body)
            self.assertEqual(status, 400, asked)
        self.assertFalse((self.library / "voices" / "ada").exists())

    def test_a_clip_is_cut_only_from_a_take(self) -> None:
        (self.library / "voices" / "ada").mkdir(parents=True)
        (self.library / "voices" / "ada" / "neutral.flac").write_bytes(b"fLaC")
        body = json.dumps({"persona": "ada", "emotion": "warm", "take": "voices/ada/neutral.flac", "by": "Ada Marsh",
                           "kind": "own"}).encode()
        status, _ = self.ask("POST", "/api/clip", body)
        self.assertEqual(status, 400)

    def test_another_page_is_not_answered(self) -> None:
        status, _ = self.ask("GET", "/api/library", headers={"Origin": "http://somewhere.example"})
        self.assertEqual(status, 403)
        status, _ = self.ask("POST", "/api/takes?persona=ada&emotion=warm", _wav(),
                             headers={"Origin": "http://somewhere.example"})
        self.assertEqual(status, 403)
        self.assertFalse((self.library / "originals").exists())

    def test_a_name_pointed_here_is_not_answered(self) -> None:
        status, _ = self.ask("GET", "/api/library", headers={"Host": f"somewhere.example:{self.served.port}"})
        self.assertEqual(status, 403)


if __name__ == "__main__":
    unittest.main()
