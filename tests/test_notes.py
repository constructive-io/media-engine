"""Media notes (docs/MEDIA-NOTES.md): the conformance files every implementation is held to, and the engine's own
reading, writing, merging and carrying back of notes, on made-up files in temporary folders."""

import contextlib
import dataclasses
import io
import itertools
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from constructive_media import cli, notes
from constructive_media.notes import clocks, paths, store, ulid
from constructive_media.settings import Settings

from .support import DatabaseTest

FIXTURES = Path(__file__).parent / "fixtures" / "media-notes"
SCHEMA = json.loads(notes.schema_path().read_text())


def fixtures(folder):
    return sorted((FIXTURES / folder).glob("*.json"))


def same(a, b):
    """Equal as JSON, numbers within a millionth."""
    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return abs(a - b) < 1e-6
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(same(a[key], b[key]) for key in a)
    return a == b


def counter(prefix="01JF"):
    """The ids the conformance files expect: 01JF and a count, from 1."""
    count = itertools.count(1)
    return lambda: f"{prefix}{next(count):022d}"


# A JSON Schema reader for what the schema uses, so the schema and the parsers are held to the same files with
# nothing installed.

def schema_errors(value, schema=SCHEMA, root=SCHEMA, path="$"):
    if "$ref" in schema:
        target = root
        for part in schema["$ref"].lstrip("#/").split("/"):
            target = target[part]
        errors = schema_errors(value, target, root, path)
        rest = {key: one for key, one in schema.items() if key != "$ref"}
        return errors + (schema_errors(value, rest, root, path) if rest else [])
    errors = []
    kind = schema.get("type")
    types = {"object": dict, "array": list, "string": str, "boolean": bool}
    if kind in types and not isinstance(value, types[kind]):
        return [f"{path}: not {kind}"]
    if kind in ("number", "integer") and (isinstance(value, bool) or not isinstance(value, (int, float))):
        return [f"{path}: not {kind}"]
    if kind == "integer" and not float(value).is_integer():
        return [f"{path}: not integer"]
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: not {schema['const']!r}")
    if "enum" in schema and not any(value == one and type(value) is type(one) for one in schema["enum"]):
        errors.append(f"{path}: not one of {schema['enum']}")
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(f"{path}: does not match {schema['pattern']}")
        if len(value) < schema.get("minLength", 0):
            errors.append(f"{path}: too short")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errors.append(f"{path}: below {schema['minimum']}")
        if "maximum" in schema and value > schema["maximum"]:
            errors.append(f"{path}: above {schema['maximum']}")
        if "exclusiveMinimum" in schema and value <= schema["exclusiveMinimum"]:
            errors.append(f"{path}: not above {schema['exclusiveMinimum']}")
    if isinstance(value, dict):
        for name in schema.get("required", []):
            if name not in value:
                errors.append(f"{path}: needs {name}")
        for name, sub in schema.get("properties", {}).items():
            if name in value:
                errors += schema_errors(value[name], sub, root, f"{path}.{name}")
        extra = schema.get("additionalProperties")
        if isinstance(extra, dict):
            for name, one in value.items():
                if name not in schema.get("properties", {}):
                    errors += schema_errors(one, extra, root, f"{path}.{name}")
        if "propertyNames" in schema:
            for name in value:
                errors += schema_errors(name, schema["propertyNames"], root, f"{path}[{name!r}]")
    if isinstance(value, list):
        if len(value) < schema.get("minItems", 0) or len(value) > schema.get("maxItems", len(value)):
            errors.append(f"{path}: wrong number of items")
        prefix = schema.get("prefixItems", [])
        for n, one in enumerate(value):
            sub = prefix[n] if n < len(prefix) else schema.get("items")
            if sub is not None:
                errors += schema_errors(one, sub, root, f"{path}[{n}]")
    for sub in schema.get("allOf", []):
        errors += schema_errors(value, sub, root, path)
    if "anyOf" in schema and all(schema_errors(value, sub, root, path) for sub in schema["anyOf"]):
        errors.append(f"{path}: none of anyOf")
    if "oneOf" in schema and sum(not schema_errors(value, sub, root, path) for sub in schema["oneOf"]) != 1:
        errors.append(f"{path}: not exactly one of oneOf")
    if "not" in schema and not schema_errors(value, schema["not"], root, path):
        errors.append(f"{path}: matches what it must not")
    if "if" in schema and not schema_errors(value, schema["if"], root, path) and "then" in schema:
        errors += schema_errors(value, schema["then"], root, path)
    return errors


class ConformanceTest(unittest.TestCase):
    """tests/fixtures/media-notes: the same files the TypeScript parser is tested on."""

    def test_there_are_files_of_every_sort(self):
        for folder in ("valid", "invalid", "view", "flow", "groups"):
            self.assertTrue(fixtures(folder), folder)

    def test_every_valid_file_parses_and_meets_the_schema(self):
        for path in fixtures("valid"):
            with self.subTest(path.name):
                data = json.loads(path.read_text())
                notes.parse(data)
                self.assertEqual(schema_errors(data), [])

    def test_every_invalid_file_is_refused_where_it_is_wrong(self):
        for path in fixtures("invalid"):
            case = json.loads(path.read_text())
            with self.subTest(path.name):
                with self.assertRaises(notes.NotesError) as caught:
                    notes.parse(case["file"])
                at = [problem.split(": ", 1)[0] for problem in caught.exception.problems]
                for wanted in case["paths"]:
                    self.assertIn(wanted, at, caught.exception.problems)
                if case["schema"]:
                    self.assertNotEqual(schema_errors(case["file"]), [], "the schema should refuse it too")
                else:
                    self.assertEqual(schema_errors(case["file"]), [], "only a parser can see this one")

    def test_the_current_view(self):
        for path in fixtures("view"):
            case = json.loads(path.read_text())
            with self.subTest(path.name):
                log = [notes.check_note(one) for one in case["notes"]]
                got = notes.view(log, when=case.get("when"), kinds=case.get("kinds")).to_json()
                self.assertTrue(same(got, case["expect"]), f"{case['why']}\n got {got}\nwant {case['expect']}")

    def test_notes_flow_back(self):
        for path in fixtures("flow"):
            case = json.loads(path.read_text())
            with self.subTest(path.name):
                held = {hash_: [notes.check_note(one) for one in held]
                        for hash_, held in case["held"].items()}
                flowed = notes.flow_back(case["note"], notes.parse(case["output"]), held=held, new_id=counter())
                got = [one.to_json() for one in flowed]
                self.assertTrue(same(got, case["expect"]), f"{case['why']}\n got {got}\nwant {case['expect']}")
                for one in flowed:
                    for note in one.notes:
                        notes.check_note(note)   # every copy is a note as the spec says

    def test_a_group_seen_from_each_member(self):
        for path in fixtures("groups"):
            case = json.loads(path.read_text())
            group = notes.parse(case["group"])
            for member in group.members:
                with self.subTest(path.name, member=member["name"]):
                    got = [{"id": note.id, "when": list(note.when), **({"where": note.where} if note.where else {})}
                           for note in store.member_notes(group, member)]
                    self.assertTrue(same(got, case["expect"][member["hash"]]), got)


class ParseTest(unittest.TestCase):
    def test_what_it_does_not_know_is_kept(self):
        data = json.loads((FIXTURES / "valid" / "video.mov.media-notes.json").read_text())
        read = notes.parse(data)
        self.assertEqual(read.extra, {"studio": {"anything": "a key this version does not know"}})
        merch = next(note for note in read.notes if note.kind == "x-example-merch")
        self.assertEqual(merch.extra, {"colour": "kept as written"})
        self.assertEqual(merch.to_json(), data["notes"][-1])
        self.assertEqual(notes.warnings(read), [])

    def test_a_kind_nobody_defined_is_allowed_and_said(self):
        data = {"spec": "media-notes/1", "subject": {"kind": "photo", "name": "a.jpg"},
                "notes": [{"id": ulid.new(), "at": "2026-01-02T09:00:00Z", "by": "person:ada", "kind": "sparkle"}]}
        self.assertIn("not a core kind", notes.warnings(notes.parse(data))[0])

    def test_every_problem_is_said_at_once_with_where_it_is(self):
        data = {"spec": "media-notes/1", "subject": {"kind": "video", "name": "a.mov"}, "notes": [
            {"id": "x", "at": "2026-01-02T09:00:00Z", "by": "person:ada", "kind": "tag", "value": {"label": "a"}},
            {"id": ulid.new(), "at": "yesterday", "by": "person:ada", "kind": "tag", "when": [5, 1],
             "value": {"label": "b"}}]}
        with self.assertRaises(notes.NotesError) as caught:
            notes.parse(data, source="a.mov.media-notes.json")
        said = str(caught.exception)
        self.assertIn("a.mov.media-notes.json: 3 problems", said)
        self.assertIn("$.notes[0].id: 'x' is not a ULID", said)
        self.assertIn("$.notes[1].at", said)
        self.assertIn("$.notes[1].when: starts at 5, after it ends at 1", said)


class IdsAndClocksTest(unittest.TestCase):
    def test_ulids_are_unique_and_sort_in_the_order_made(self):
        made = [ulid.new() for _ in range(2000)]
        self.assertEqual(len(set(made)), len(made))
        self.assertEqual(made, sorted(made))
        self.assertTrue(all(notes.model.ULID.match(one) for one in made))
        self.assertLess(abs(ulid.decode_time(made[0]) - time.time() * 1000), 5000)
        self.assertEqual(ulid.decode_time(ulid.new(at_ms=1_700_000_000_000)), 1_700_000_000_000)

    def test_times_are_read_as_people_write_them(self):
        self.assertEqual(clocks.span("1:00-2:10"), (60.0, 130.0))
        self.assertEqual(clocks.span("1:02:03.5"), (3723.5, 3723.5))
        self.assertEqual(clocks.seconds("75s"), 75.0)
        for bad in ("abc", "1:2:3:4", "2:10-1:00"):
            with self.assertRaises(ValueError):
                clocks.span(bad)
        self.assertEqual(clocks.clock(3723.5), "1:02:03.5")
        self.assertEqual(clocks.clock(59.96), "1:00.0")

    def test_a_take_and_its_members_share_one_clock(self):
        self.assertEqual(clocks.to_member((60.0, 75.0), -12.84), (72.84, 87.84))
        self.assertEqual(clocks.to_group(clocks.to_member((60.0, 75.0), 4.5), 4.5), (60.0, 75.0))

    def test_a_group_hash_does_not_depend_on_order(self):
        self.assertEqual(paths.set_hash(["qh1:bb", "qh1:aa"]), paths.set_hash(["qh1:aa", "qh1:bb"]))
        self.assertTrue(paths.set_hash(["qh1:aa"]).startswith("set:"))


class PathsTest(unittest.TestCase):
    def test_names(self):
        self.assertEqual(notes.beside("clips/talk.mp4"), Path("clips/talk.mp4.media-notes.json"))
        self.assertEqual(paths.media_for("clips/talk.mp4.media-notes.json"), Path("clips/talk.mp4"))
        self.assertEqual(paths.group_file("panel", "take", "clips"), Path("clips/panel.take.media-notes.json"))
        settings = Settings.from_env({"CONSTRUCTIVE_MEDIA_HOME": "/srv/media"})
        self.assertEqual(notes.in_store("qh1:9f2c41", settings), Path("/srv/media/notes/9f/qh1-9f2c41.media-notes.json"))

    def test_conflicted_copies_are_known_in_either_form(self):
        for name in ("talk.mp4.media-notes (Ada's conflicted copy 2026-01-02).json",
                     "talk.mp4 (Ada's conflicted copy 2026-01-02).media-notes.json",
                     "talk.mp4.media-notes (conflicted copy 2026-01-02 1).json"):
            self.assertEqual(notes.conflicted_original(Path("clips") / name), Path("clips/talk.mp4.media-notes.json"))
            self.assertFalse(notes.is_notes_file(name))
        self.assertIsNone(notes.conflicted_original("talk (final).mp4.media-notes.json"))
        self.assertTrue(notes.is_notes_file("talk (final).mp4.media-notes.json"))

    def test_the_folder_holding_most_of_a_group(self):
        self.assertEqual(paths.group_folder(["a/1.mov", "b/2.wav", "b/3.wav"]), Path("b"))


def write_bytes(path, size, seed=b"x"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((seed * (size // len(seed) + 1))[:size])
    return path


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.addCleanup(lambda: subprocess.run(["chmod", "-R", "u+w", str(self.folder)], check=False))
        self.settings = Settings.from_env({"CONSTRUCTIVE_MEDIA_HOME": str(self.folder / "home")})
        patcher = mock.patch.object(Settings, "from_env", return_value=self.settings)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_first_note_starts_the_file_with_what_it_is_about(self):
        clip = write_bytes(self.folder / "talk.mov", 5000)
        made = store.add(clip, notes.note("person:ada", "tag", value={"label": "harbour"}))
        self.assertEqual(made.path, self.folder / "talk.mov.media-notes.json")
        read = notes.read(made.path)
        self.assertEqual(read.subject["name"], "talk.mov")
        self.assertEqual(read.subject["kind"], "video")
        self.assertEqual(read.subject["bytes"], 5000)
        self.assertEqual(read.hash, store.identify(clip))
        self.assertTrue(read.hash.startswith("qh1:"))
        self.assertEqual([note.value for note in read.notes], [{"label": "harbour"}])

    def test_notes_are_only_ever_added_and_what_is_unknown_survives(self):
        clip = write_bytes(self.folder / "talk.mov", 100)
        sidecar = notes.beside(clip)
        first = notes.note("person:ada", "x-example-thing", value={"a": 1})
        first["colour"] = "teal"
        store.add(clip, first)
        data = json.loads(sidecar.read_text())
        data["studio"] = {"kept": True}
        sidecar.write_text(json.dumps(data))
        store.add(clip, notes.note("person:ada", "tag", value={"label": "b"}))
        again = json.loads(sidecar.read_text())
        self.assertEqual(again["studio"], {"kept": True})
        self.assertEqual(again["notes"][0], first)
        self.assertEqual(len(again["notes"]), 2)
        self.assertEqual(store.append(sidecar, [first]), [], "a note already there is not added twice")

    def test_a_note_that_is_wrong_is_not_written(self):
        clip = write_bytes(self.folder / "talk.mov", 100)
        with self.assertRaises(notes.NotesError) as caught:
            store.add(clip, notes.note("person:ada", "verdict", value={"value": "great"}))
        self.assertIn("$.value.value", str(caught.exception))
        self.assertFalse(notes.beside(clip).exists())

    def test_a_file_too_big_is_refused(self):
        clip = write_bytes(self.folder / "talk.mov", 100)
        bulky = notes.note("model:boxes@1", "x-example-boxes", value={"boxes": [[0.1, 0.2, 0.3, 0.4]] * 60000})
        with self.assertRaises(notes.NotesError) as caught:
            store.add(clip, bulky)
        self.assertIn("a file of its own", str(caught.exception))

    def test_many_writers_at_once_lose_nothing(self):
        clip = write_bytes(self.folder / "talk.mov", 100)
        store.add(clip, notes.note("person:ada", "tag", value={"label": "first"}))
        script = (
            "import sys\n"
            "from constructive_media.notes import store\n"
            "for n in range(15):\n"
            "    store.append(sys.argv[1], [store.note('model:m@1', 'tag', value={'label': sys.argv[2] + str(n)})])\n"
        )
        env = dict(os.environ, PYTHONPATH=os.pathsep.join(sys.path))
        writers = [subprocess.Popen([sys.executable, "-c", script, str(notes.beside(clip)), f"w{k}-"], env=env)
                   for k in range(6)]
        self.assertEqual([writer.wait(timeout=120) for writer in writers], [0] * 6)
        read = notes.read(notes.beside(clip))
        self.assertEqual(len(read.notes), 1 + 6 * 15)
        self.assertEqual(len({note.id for note in read.notes}), len(read.notes))
        self.assertFalse(Path(str(notes.beside(clip)) + ".lock").exists())
        self.assertEqual([one for one in os.listdir(self.folder) if one.endswith(".tmp")], [])

    def test_a_lock_left_by_a_writer_that_died_is_taken(self):
        sidecar = self.folder / "a.mov.media-notes.json"
        lock = Path(str(sidecar) + ".lock")
        lock.mkdir()
        old = time.time() - store.STALE - 5
        os.utime(lock, (old, old))
        with store.locked(sidecar, wait=1):
            self.assertTrue(lock.exists())
        self.assertFalse(lock.exists())
        lock.mkdir()
        with self.assertRaises(notes.LockedError):
            with store.locked(sidecar, wait=0.05):
                pass

    def test_a_file_only_in_the_cloud_is_never_read_for_its_notes(self):
        clip = write_bytes(self.folder / "far.mov", 3_000_000)
        with mock.patch("constructive_media.cloud.in_cloud", return_value=True), \
                mock.patch.object(store, "quick_hash", side_effect=AssertionError("read the file")):
            store.add(clip, notes.note("person:ada", "tag", value={"label": "far"}))
        read = notes.read(notes.beside(clip))
        self.assertIsNone(read.hash)
        self.assertEqual(read.subject["bytes"], 3_000_000)
        store.add(clip, notes.note("person:ada", "tag", value={"label": "near now"}))
        self.assertEqual(notes.read(notes.beside(clip)).hash, store.identify(clip), "the hash, once it can be had")

    def test_a_folder_that_cannot_be_written_to_sends_notes_to_the_store(self):
        locked_away = self.folder / "read-only"
        clip = write_bytes(locked_away / "talk.mov", 100)
        locked_away.chmod(0o555)
        if os.access(locked_away, os.W_OK):
            self.skipTest("this user can write anywhere")
        made = store.add(clip, notes.note("person:ada", "tag", value={"label": "kept elsewhere"}))
        self.assertEqual(made.path, notes.in_store(store.identify(clip), self.settings))
        self.assertEqual([note.value["label"] for note in store.gather(clip).notes], ["kept elsewhere"])

    def test_a_notes_file_in_the_store_is_read_once_and_found_by_its_name(self):
        stored = notes.in_store("qh1:" + "ab" * 32, self.settings)
        stored.parent.mkdir(parents=True)
        store.write(stored, store.new_file({"kind": "video", "name": "far.mov", "hash": "qh1:" + "ab" * 32}))
        store.append(stored, [notes.note("person:ada", "moment", when=[1, 2], sign=-1,
                                         value={"label": "cut", "verdict": "kill", "stars": 1})])
        self.assertEqual([path for path, _ in store.gather(paths.media_for(stored)).files], [stored])
        status, out, _ = run_cli("notes", str(stored))
        self.assertIn("not: cut: kill, 1 star", out)
        status, out, _ = run_cli("notes", "find", str(self.folder / "home"), "--label", "kill")
        self.assertIn("far.mov (in the engine's store)", out)

    def test_a_file_changed_in_place_starts_new_notes_and_keeps_the_old(self):
        clip = write_bytes(self.folder / "talk.mov", 100, b"a")
        store.add(clip, notes.note("person:ada", "tag", value={"label": "before"}))
        before = store.identify(clip)
        write_bytes(clip, 120, b"b")
        store.add(clip, notes.note("person:ada", "tag", value={"label": "after"}))
        now = notes.read(notes.beside(clip))
        self.assertEqual([note.value["label"] for note in now.notes], ["after"])
        self.assertEqual(now.origin["made_by"], "changed in place")
        self.assertEqual(now.origin["from"][0]["hash"], before)
        kept = notes.read(notes.in_store(before, self.settings))
        self.assertEqual([note.value["label"] for note in kept.notes], ["before"])

    def test_a_conflicted_copy_is_merged_and_removed(self):
        clip = write_bytes(self.folder / "talk.mov", 100)
        store.add(clip, notes.note("person:ada", "tag", at="2026-01-02T09:00:00Z", value={"label": "one"}))
        sidecar = notes.beside(clip)
        theirs = json.loads(sidecar.read_text())
        theirs["notes"].append(notes.note("person:ben", "tag", at="2026-01-02T08:00:00Z", value={"label": "early"}))
        theirs["subject"]["seconds"] = 12.5
        copy = self.folder / "talk.mov.media-notes (Ben's conflicted copy 2026-01-02).json"
        copy.write_text(json.dumps(theirs))
        store.add(clip, notes.note("person:ada", "tag", at="2026-01-02T10:00:00Z", value={"label": "three"}))
        status, out, _ = run_cli("notes", "merge", str(self.folder))
        self.assertEqual(status, 0, out)
        self.assertIn("1 note added", out)
        self.assertFalse(copy.exists())
        merged = notes.read(sidecar)
        self.assertEqual([note.value["label"] for note in merged.notes], ["early", "one", "three"])
        self.assertEqual(merged.subject["seconds"], 12.5)

    def test_a_note_on_a_cut_reaches_the_footage_and_further_back(self):
        talk = write_bytes(self.folder / "footage" / "talk.mov", 4000, b"talk")
        lav = write_bytes(self.folder / "footage" / "lav.wav", 3000, b"lav")
        middle = write_bytes(self.folder / "cuts" / "long.mp4", 2000, b"long")
        short = write_bytes(self.folder / "cuts" / "short.mp4", 1000, b"short")
        talk_hash, lav_hash, middle_hash = (store.identify(one) for one in (talk, lav, middle))
        store.write(notes.beside(middle), store.new_file(store.subject_for(middle), {
            "made_by": "media cut", "from": [
                {"hash": talk_hash, "name": "talk.mov", "path": str(talk), "role": "picture",
                 "spans": [{"src": [100, 160], "out": [0, 60]}]}]}))
        store.write(notes.beside(short), store.new_file(store.subject_for(short), {
            "made_by": "media shorts render", "from": [
                {"hash": middle_hash, "name": "long.mp4", "role": "picture", "spans": [{"src": [10, 20], "out": [0, 10]}]},
                {"hash": lav_hash, "name": "lav.wav", "role": "sound", "spans": [{"src": [500, 510], "out": [0, 10]}]},
                {"hash": "qh1:" + "ee" * 32, "name": "gone.mov", "role": "picture",
                 "spans": [{"src": [0, 10], "out": [0, 10]}]}]}))
        status, out, err = run_cli("notes", "add", str(short), "verdict", "--value", '{"value": "kill"}',
                                   "--why", "starts mid-thought", "--near", str(self.folder / "footage"))
        self.assertEqual(status, 0, err)
        self.assertIn("short.mp4.media-notes.json", out)
        on_middle = notes.read(notes.beside(middle)).notes
        on_talk = notes.read(notes.beside(talk)).notes
        on_lav = notes.read(notes.beside(lav)).notes
        self.assertEqual([(note.kind, note.sign, note.when) for note in on_middle], [("moment", -1, (10.0, 20.0))])
        self.assertEqual([(note.kind, note.sign, note.when) for note in on_talk], [("moment", -1, (110.0, 120.0))])
        self.assertEqual(on_talk[0].via["from"], middle_hash, "copied from the file it was made from")
        self.assertEqual([note.when for note in on_lav], [(500.0, 510.0)])
        stored = notes.read(notes.in_store("qh1:" + "ee" * 32, self.settings))
        self.assertEqual(stored.subject["name"], "gone.mov", "a source not found keeps its copy in the store")
        # Taking it back takes back every copy, all the way down.
        said = notes.read(notes.beside(short)).notes[0]
        status, _, err = run_cli("notes", "add", str(short), "withdraw", "--withdraws", said.id,
                                 "--near", str(self.folder / "footage"))
        self.assertEqual(status, 0, err)
        for clip in (middle, talk, lav):
            self.assertEqual(store.gather(clip).view().standing, [], clip.name)

    def test_a_take_says_what_it_knows_to_each_member(self):
        wide = write_bytes(self.folder / "take" / "wide.mov", 900, b"wide")
        lav = write_bytes(self.folder / "take" / "lav.wav", 700, b"lav")
        members = [{"hash": store.identify(wide), "name": "wide.mov", "role": "camera", "offset": 0.0},
                   {"hash": store.identify(lav), "name": "lav.wav", "role": "lav", "offset": -2.0}]
        subject = {"kind": "take", "name": "panel", "hash": notes.set_hash([one["hash"] for one in members]),
                   "members": members}
        group = paths.group_file("panel", "take", paths.group_folder([wide, lav]))
        store.write(group, store.new_file(subject))
        store.append(group, [notes.note("model:diarize@1", "speaker", who=["persona:ada"], when=[10, 20]),
                             notes.note("person:ada", "look", when=[10, 20], sign=1,
                                        where={"camera": members[0]["hash"], "box": [0.1, 0.1, 0.5, 0.5]})])
        on_lav = store.gather(lav)
        self.assertEqual([(note.kind, note.when) for note in on_lav.notes], [("speaker", (12.0, 22.0))])
        on_wide = store.gather(wide).view()
        self.assertEqual(sorted(one.note.kind for one in on_wide.standing), ["look", "speaker"])
        status, out, _ = run_cli("notes", str(lav))
        self.assertEqual(status, 0)
        self.assertIn("0:12.0-0:22.0", out)
        self.assertIn("panel.take.media-notes.json", out)


def run_cli(*arguments):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            status = cli.main(list(arguments))
        except SystemExit as stopped:
            status = stopped.code
    return status, out.getvalue(), err.getvalue()


class CommandLineTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        settings = Settings.from_env({"CONSTRUCTIVE_MEDIA_HOME": str(self.folder / "home"),
                                      "CONSTRUCTIVE_MEDIA_PERSON": "ada"})
        patcher = mock.patch.object(Settings, "from_env", return_value=settings)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.clip = write_bytes(self.folder / "talk.mov", 2000)

    def test_help(self):
        for words in (["notes", "--help"], ["notes", "add", "--help"], ["notes", "find", "--help"]):
            status, out, _ = run_cli(*words)
            self.assertEqual(status, 0)
            self.assertIn("media notes", out)
        status, out, _ = run_cli("--help")
        self.assertIn("notes", out)

    def test_add_show_find_check(self):
        status, out, err = run_cli("notes", "add", str(self.clip), "speaker", "--when", "1:00-2:10",
                                   "--who", "Ada Example", "--sure", "0.9")
        self.assertEqual(status, 0, err)
        status, _, err = run_cli("notes", "add", str(self.clip), "look", "--at", "1:30", "--box", "0,0,0.2,1",
                                 "--sign", "-", "--why", "a private screen")
        self.assertEqual(status, 0, err)
        status, _, err = run_cli("notes", "add", str(self.clip), "moment", "--when", "0:10-0:20", "--label", "opening",
                                 "--by", "model:editor@1")
        self.assertEqual(status, 0, err)
        read = notes.read(notes.beside(self.clip))
        speaker, look, moment = read.notes
        self.assertEqual((speaker.by, speaker.who, speaker.when, speaker.sure),
                         ("person:ada", ("persona:ada-example",), (60.0, 130.0), 0.9))
        self.assertEqual((look.where, look.sign, look.when), ({"box": [0.0, 0.0, 0.2, 1.0]}, -1, (90.0, 90.0)))
        self.assertEqual((moment.by, moment.value), ("model:editor@1", {"label": "opening"}))
        status, out, _ = run_cli("notes", str(self.clip))
        self.assertEqual(status, 0)
        self.assertIn("1:00.0-2:10.0", out)
        self.assertIn("not: [box 0,0,0.2,1] (a private screen)", out)
        status, out, _ = run_cli("notes", str(self.clip), "--json")
        shown = json.loads(out)
        self.assertEqual(len(shown["view"]["standing"]), 3)
        status, out, _ = run_cli("notes", str(self.clip), "--log")
        self.assertIn(speaker.id, out)
        status, out, err = run_cli("notes", "find", str(self.folder), "--who", "ada", "--kind", "speaker")
        self.assertEqual(status, 0)
        self.assertIn("talk.mov", out)
        self.assertIn("1 note found", err)
        status, out, _ = run_cli("notes", "find", str(self.folder), "--label", "opening", "--json")
        self.assertEqual([one["note"]["kind"] for one in json.loads(out)], ["moment"])
        status, out, _ = run_cli("notes", "check", str(self.folder))
        self.assertEqual(status, 0)
        self.assertIn("ok", out)

    def test_stars_and_comments(self):
        status, _, err = run_cli("notes", "add", str(self.clip), "rating", "--stars", "4", "--why", "the light")
        self.assertEqual(status, 0, err)
        status, _, err = run_cli("notes", "add", str(self.clip), "rating", "--stars", "6")
        self.assertEqual(status, 1)
        self.assertIn("value.stars", err)
        for text in ("use this for the opening", "too long"):
            status, _, err = run_cli("notes", "add", str(self.clip), "comment", "--when", "0:10-0:20", "--text", text)
            self.assertEqual(status, 0, err)
        other = write_bytes(self.folder / "other.mov", 2000, seed=b"y")
        run_cli("notes", "add", str(other), "rating", "--stars", "2")
        rating, first, second = notes.read(notes.beside(self.clip)).notes
        self.assertEqual((rating.kind, rating.value, rating.why), ("rating", {"stars": 4}, "the light"))
        self.assertEqual((first.value, first.when), ({"text": "use this for the opening"}, (10.0, 20.0)))
        status, out, _ = run_cli("notes", str(self.clip))
        self.assertIn("4 stars (the light)", out)
        self.assertIn("use this for the opening", out)
        self.assertIn("too long", out)                    # a later comment does not overrule an earlier
        status, out, err = run_cli("notes", "find", str(self.folder), "--stars", "3")
        self.assertIn("talk.mov", out)
        self.assertNotIn("other.mov", out)
        self.assertIn("1 note found", err)
        status, out, _ = run_cli("notes", "find", str(self.folder), "--kind", "rating", "--json")
        self.assertEqual(sorted(one["note"]["value"]["stars"] for one in json.loads(out)), [2, 4])

    def test_what_a_file_says_of_itself(self):
        from constructive_media.notes import metadata

        read = {"exif": {"width": 64, "height": 48, "make": "Example", "model": "Example One", "iso": 400}}
        asked = []

        def reader(path, *, gps=False):
            asked.append(gps)
            return "exif", {**read["exif"], **({"gps": {"lat": 1.5, "lon": 2.5}} if gps else {})}

        with mock.patch.object(metadata, "read", reader):
            status, out, err = run_cli("notes", "metadata", str(self.folder))
            self.assertEqual(status, 0, err)
            self.assertIn("1 file, 1 note added", out)
            status, out, _ = run_cli("notes", "metadata", str(self.clip))
            self.assertIn("0 notes added", out)           # run again, it says nothing twice
            said, = notes.read(notes.beside(self.clip)).notes
            self.assertEqual((said.by, said.kind, said.value), ("engine:metadata", "metadata",
                                                                {"source": "exif", "fields": read["exif"]}))
            status, out, _ = run_cli("notes", "metadata", str(self.clip), "--gps", "--dry-run")
            self.assertIn("nothing written", out)
            self.assertEqual(len(notes.read(notes.beside(self.clip)).notes), 1)
            status, out, _ = run_cli("notes", "metadata", str(self.clip), "--gps")
            self.assertEqual(asked, [False, False, True, True])
        now = notes.view(notes.read(notes.beside(self.clip)))
        self.assertEqual([one.note.value["fields"].get("gps") for one in now.standing], [{"lat": 1.5, "lon": 2.5}])
        status, out, _ = run_cli("notes", str(self.clip))
        self.assertIn("exif: Example, Example One", out)

    def test_exif_is_read_as_plain_fields_and_where_only_when_asked(self):
        from constructive_media.notes import metadata

        try:
            from PIL import Image
        except ImportError:
            self.skipTest("Pillow is not installed")
        picture = self.folder / "harbour.jpg"
        image = Image.new("RGB", (64, 48), "red")
        exif = image.getexif()
        exif[0x010F], exif[0x0110] = "Example", "Example One"
        inner = exif.get_ifd(0x8769)
        inner[0x8827], inner[0x9003], inner[0x829D] = 400, "2026:01:02 09:00:00", 2.8
        place = exif.get_ifd(0x8825)
        place[1], place[2], place[3], place[4] = "S", (37.0, 30.0, 0.0), "W", (122.0, 0.0, 0.0)
        image.save(picture, exif=exif)
        source, fields = metadata.read(picture)
        self.assertEqual(source, "exif")
        self.assertEqual(fields, {"width": 64, "height": 48, "make": "Example", "model": "Example One",
                                  "taken": "2026-01-02T09:00:00", "aperture": 2.8, "iso": 400})
        self.assertEqual(metadata.read(picture, gps=True)[1]["gps"], {"lat": -37.5, "lon": -122.0})
        made = store.note(metadata.BY, "metadata", value={"source": source, "fields": fields})
        notes.check_note(made)

    def test_mistakes_are_said_in_a_line(self):
        for words, said in (
            (["notes", "add", str(self.clip), "look", "--box", "0,0,2,1"], "where.box"),
            (["notes", "add", str(self.clip), "tag", "--when", "later"], "is not a time"),
            (["notes", "add", str(self.clip), "tag", "--value", "{nope"], "--value is not JSON"),
            (["notes", "add", str(self.folder / "missing.mov"), "tag"], "no such file"),
            (["notes", "add", str(self.clip)], "add takes a file and a kind"),
        ):
            status, _, err = run_cli(*words)
            self.assertEqual(status, 1, words)
            self.assertIn(said, err)
        self.assertFalse(notes.beside(self.clip).exists())

    def test_check_names_what_is_wrong(self):
        bad = self.folder / "bad.mov.media-notes.json"
        bad.write_text(json.dumps({"spec": "media-notes/1", "subject": {"kind": "video"}, "notes": []}))
        status, out, _ = run_cli("notes", "check", str(self.folder))
        self.assertEqual(status, 1)
        self.assertIn("BAD", out)
        self.assertIn("$.subject", out)

    def test_a_file_with_no_notes_says_so(self):
        status, out, _ = run_cli("notes", str(self.clip))
        self.assertEqual(status, 0)
        self.assertIn("no notes yet", out)

    def test_trace_finds_parents_and_children(self):
        short = write_bytes(self.folder / "short.mp4", 500, b"s")
        store.write(notes.beside(short), store.new_file(store.subject_for(short), {
            "made_by": "media shorts render", "from": [
                {"hash": store.identify(self.clip), "name": "talk.mov", "role": "picture",
                 "spans": [{"src": [10, 20], "out": [0, 10]}]}]}))
        status, out, _ = run_cli("notes", "trace", str(short))
        self.assertEqual(status, 0)
        self.assertIn("made by media shorts render", out)
        self.assertIn(str(self.clip), out)
        status, out, _ = run_cli("notes", "trace", str(self.clip))
        self.assertIn("made from it:", out)
        self.assertIn("short.mp4", out)

    def test_index_with_no_database_says_so_and_does_nothing(self):
        store.add(self.clip, notes.note("person:ada", "tag", value={"label": "x"}))
        with mock.patch("constructive_media.notes.index.ready", return_value="the database could not be reached"):
            status, out, _ = run_cli("notes", "index", str(self.folder))
        self.assertEqual(status, 0)
        self.assertIn("nothing indexed", out)


class ViewerTest(unittest.TestCase):
    """`media view`: the page's server, asked as the page asks it."""

    def setUp(self):
        from urllib import request

        from constructive_media.notes import viewer

        self.request = request
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        settings = Settings.from_env({"CONSTRUCTIVE_MEDIA_HOME": str(self.folder / "home"),
                                      "CONSTRUCTIVE_MEDIA_PERSON": "ada"})
        patcher = mock.patch.object(Settings, "from_env", return_value=settings)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.shown = self.folder / "shown"
        (self.shown / "trip").mkdir(parents=True)
        self.clip = write_bytes(self.shown / "talk.mov", 5000)
        self.photo = write_bytes(self.shown / "trip" / "harbour.jpg", 3000, seed=b"y")
        (self.shown / "list.txt").write_text("not media")
        self.outside = write_bytes(self.folder / "outside.mov", 100, seed=b"z")
        self.server = viewer.Viewer(self.shown, 0, settings=settings).start()
        self.addCleanup(self.server.stop)

    def ask(self, path, body=None, *, token=True, host=None, headers=None):
        from urllib.error import HTTPError

        sent = dict(headers or {})
        if host:
            sent["Host"] = host
        data = None
        if body is not None:
            data = json.dumps(body).encode()
            sent["Content-Type"] = "application/json"
            if token:
                sent["X-Token"] = self.server.token
        try:
            with self.request.urlopen(self.request.Request(self.server.address + path, data=data, headers=sent)) as got:
                return got.status, got.read(), dict(got.headers)
        except HTTPError as error:
            return error.code, error.read(), dict(error.headers)

    def said(self, path, body):
        status, answer, _ = self.ask(path, body)
        self.assertEqual(status, 200, answer)
        return json.loads(answer)

    def test_the_folder_is_listed_and_nothing_else_is_sent(self):
        status, page, _ = self.ask("/")
        self.assertEqual(status, 200)
        self.assertIn(self.server.token.encode(), page)
        listed = json.loads(self.ask("/api/files")[1])
        self.assertEqual([(one["name"], one["kind"]) for one in listed["files"]],
                         [("talk.mov", "video"), ("trip/harbour.jpg", "photo")])
        self.assertEqual(listed["by"], "person:ada")
        status, sent, headers = self.ask("/media?i=0", headers={"Range": "bytes=10-19"})
        self.assertEqual((status, sent, headers["Content-Range"]), (206, self.clip.read_bytes()[10:20], "bytes 10-19/5000"))
        self.assertEqual(self.ask("/media?i=1")[1], self.photo.read_bytes())
        for asked in ("/media?i=2", "/media?i=-9", "/media?i=../outside.mov", "/media?i=" + str(self.outside)):
            self.assertEqual(self.ask(asked)[0], 400, asked)
        self.assertEqual(self.ask("/outside.mov")[0], 404)

    def test_only_this_page_on_this_machine_may_ask(self):
        self.assertEqual(self.ask("/api/files", host="elsewhere.example")[0], 403)
        self.assertEqual(self.ask("/api/rate", {"i": 0, "stars": 4}, token=False)[0], 403)
        self.assertFalse(notes.beside(self.clip).exists())

    def test_stars_picks_tags_and_comments_are_notes_beside_the_file(self):
        got = self.said("/api/rate", {"i": 1, "stars": 4})
        self.assertEqual((got["stars"], got["flag"]), (4, None))
        self.said("/api/flag", {"i": 1, "flag": "pick"})
        self.said("/api/tag", {"i": 1, "label": "  the   mast ", "where": {"box": [0.5, 0.2, 0.9, 0.3]}})
        got = self.said("/api/comment", {"i": 1, "text": "use on the cover"})
        self.assertEqual((got["stars"], got["flag"], got["tags"], got["comments"]), (4, "pick", ["the mast"], 1))
        written = notes.read(notes.beside(self.photo)).notes
        self.assertEqual([(one.kind, one.by, one.value) for one in written],
                         [("rating", "person:ada", {"stars": 4}), ("moment", "person:ada", {"label": "pick"}),
                          ("tag", "person:ada", {"label": "the mast"}), ("comment", "person:ada", {"text": "use on the cover"})])
        self.assertEqual(written[2].where, {"box": [0.5, 0.2, 0.5, 0.3]})     # kept inside the picture
        listed = json.loads(self.ask("/api/files")[1])["files"][1]
        self.assertEqual((listed["stars"], listed["flag"], listed["tags"]), (4, "pick", ["the mast"]))
        tag = next(one for one in got["notes"] if one["kind"] == "tag")
        got = self.said("/api/withdraw", {"i": 1, "id": tag["id"]})
        self.assertEqual(got["tags"], [])
        for path, body, wrong in (("/api/rate", {"i": 1, "stars": 9}, "value.stars"), ("/api/tag", {"i": 1, "label": " "}, "a tag is"),
                                  ("/api/withdraw", {"i": 1, "id": "01JG0000000000000000000001"}, "no such note"),
                                  ("/api/rate", {"i": 7, "stars": 1}, "no file")):
            status, answer, _ = self.ask(path, body)
            self.assertEqual(status, 400)
            self.assertIn(wrong, json.loads(answer)["error"])

    def test_a_file_and_its_stretches_are_rated_apart_and_no_stars_brings_nothing_back(self):
        self.said("/api/rate", {"i": 0, "stars": 3})
        self.said("/api/rate", {"i": 0, "stars": 5, "when": [2, 5]})
        self.said("/api/flag", {"i": 0, "flag": "reject", "when": [8, 10]})
        got = self.said("/api/rate", {"i": 0, "stars": 2})
        self.assertEqual((got["stars"], got["stretches"]), (2, 1))
        got = self.said("/api/flag", {"i": 0, "flag": "pick"})
        told = sorted((one["kind"], one["value"].get("stars"), one["sign"], one["spans"]) for one in got["notes"])
        self.assertEqual(told, [("moment", None, -1, [[8.0, 10.0]]), ("moment", None, 1, [None]),
                                ("rating", 2, None, [None]), ("rating", 5, None, [[2.0, 5.0]])])
        got = self.said("/api/rate", {"i": 0, "stars": 0})
        self.assertEqual((got["stars"], got["stretches"]), (0, 1))            # not back to three
        got = self.said("/api/flag", {"i": 0, "flag": None})
        self.assertIsNone(got["flag"])
        from constructive_media.shorts import steer

        liked = steer.for_file(self.clip)
        self.assertEqual(liked.favour([(2.0, 5.0)])[0], steer.FAVOUR)        # the next cut is weighed by it
        self.assertEqual(liked.favour([(8.0, 10.0)])[0], -steer.FAVOUR)

    def test_what_was_rejected_is_swept_to_the_floor_and_still_shown(self):
        self.said("/api/flag", {"i": 1, "flag": "reject"})
        self.said("/api/rate", {"i": 0, "stars": 4})
        would = self.said("/api/sweep", {"dry": True})
        self.assertEqual((would["dry"], would["out"], would["back"]), (True, 1, 0))
        self.assertTrue(self.photo.exists())
        self.assertEqual(self.ask("/api/sweep", {}, token=False)[0], 403)
        before = json.loads(self.ask("/api/files")[1])["made"]
        self.assertEqual(self.said("/api/sweep", {})["out"], 1)
        floor = self.folder / "Cutting Room Floor"
        moved = floor / "shown" / "trip" / "harbour.jpg"
        self.assertFalse(self.photo.exists())
        self.assertEqual(moved.read_bytes()[:1], b"y")
        self.assertTrue(notes.beside(moved).exists())
        listed = json.loads(self.ask("/api/files")[1])
        self.assertNotEqual(listed["made"], before)
        self.assertEqual(listed["floor"], str(floor.resolve()))
        self.assertEqual([(one["name"], one["floor"], one["flag"]) for one in listed["files"]],
                         [("talk.mov", False, None), ("trip/harbour.jpg", True, "reject")])
        self.assertEqual(self.ask("/media?i=1")[1], moved.read_bytes())
        self.said("/api/flag", {"i": 1, "flag": "pick"})                      # wanted after all
        self.assertEqual(self.said("/api/sweep", {})["back"], 1)
        self.assertTrue(self.photo.exists())
        self.assertFalse((floor / "shown").exists())                          # no empty folders left behind
        self.assertEqual(notes.view(notes.read(notes.beside(self.photo)).notes).standing[-1].note.sign, 1)

    # The page, as it is built and kept in the package ------------------------------------------------

    def named(self):
        from constructive_media.notes import viewer

        page = (viewer.PAGE / "index.html").read_text(encoding="utf-8")
        return viewer.PAGE, page, re.findall(r'(?:src|href)="([^"]+)"', page)

    def test_the_built_page_names_only_files_that_are_kept_with_it(self):
        folder, page, named = self.named()
        self.assertIn('<meta name="media-token" content="{{token}}"', page)
        self.assertTrue(named)
        for name in named:
            self.assertTrue(name.startswith("./assets/"), name)
            self.assertTrue((folder / name).is_file(), name)
        kept = sorted(file.name for file in (folder / "assets").iterdir())
        self.assertEqual(sorted(name.rsplit("/", 1)[1] for name in named), kept)   # and nothing is kept that it does not name
        for file in (folder / "assets").iterdir():                                 # nothing is fetched from anywhere else
            text = file.read_text(encoding="utf-8")
            if file.suffix == ".css":
                self.assertEqual(re.findall(r"url\((?!['\"]?data:)[^)]*\)", text), [], file.name)
                self.assertNotIn("@import", text)
            self.assertEqual(re.findall(r"""(?:src|href)=["']https?://""", text), [], file.name)

    def test_the_pages_files_are_sent_by_their_exact_names_and_nothing_else_is(self):
        folder, _, named = self.named()
        kinds = {".js": "text/javascript; charset=utf-8", ".css": "text/css; charset=utf-8"}
        for name in named:
            status, body, headers = self.ask(name[1:])
            self.assertEqual((status, headers["Content-Type"]), (200, kinds[Path(name).suffix]), name)
            self.assertEqual(body, (folder / name).read_bytes())
            self.assertEqual(self.ask(name[1:], host="elsewhere.example")[0], 403)
        for nothing in ("/assets/", "/assets/nothing.js", "/assets/../index.html", "/assets/%2e%2e/index.html",
                        "/assets/..%2Fviewer.py", "/viewer.py", "/assets//etc/hosts", "/view.html"):
            self.assertEqual(self.ask(nothing)[0], 404, nothing)

    # Many files at once ------------------------------------------------------------------------------

    def test_many_files_are_rated_picked_and_tagged_in_one_request(self):
        got = self.said("/api/batch", {"files": [0, 1, 1], "stars": 4})
        self.assertEqual([(one["i"], one["stars"]) for one in got["files"]], [(0, 4), (1, 4)])
        self.assertEqual(got["left"], [])
        got = self.said("/api/batch", {"files": [0, 1], "flag": "reject", "tag": " Cover  shot "})
        self.assertEqual([(one["flag"], one["tags"]) for one in got["files"]], [("reject", ["Cover shot"])] * 2)
        self.said("/api/batch", {"files": [0, 1], "tag": "cover shot"})                       # there already: said once
        written = notes.read(notes.beside(self.photo)).notes
        self.assertEqual([(one.kind, one.value, one.sign) for one in written],
                         [("rating", {"stars": 4}, None), ("moment", {"label": "pick"}, -1),
                          ("tag", {"label": "Cover shot"}, None)])
        got = self.said("/api/batch", {"files": [1], "stars": 0, "flag": None, "untag": "COVER SHOT"})
        self.assertEqual((got["files"][0]["stars"], got["files"][0]["flag"], got["files"][0]["tags"]), (0, None, []))
        listed = json.loads(self.ask("/api/files")[1])["files"]
        self.assertEqual([(one["stars"], one["flag"], one["tags"]) for one in listed],
                         [(4, "reject", ["Cover shot"]), (0, None, [])])
        self.said("/api/tag", {"i": 0, "label": "the mast", "when": [1, 2]})                  # on a stretch: not the file's
        self.said("/api/batch", {"files": [0], "untag": "the mast"})
        self.assertIn("the mast", json.loads(self.ask("/api/file?i=0")[1])["tags"])
        for body, wrong in (({"files": [], "stars": 1}, "no files"), ({"files": [0]}, "nothing to say"),
                            ({"files": [0], "stars": 6}, "0 to 5"), ({"files": [0], "stars": "4"}, "0 to 5"),
                            ({"files": [0], "flag": "maybe"}, "pick, reject or neither"),
                            ({"files": [0], "tag": "  "}, "a tag is"), ({"files": [0, 9], "stars": 1}, "no file")):
            status, answer, _ = self.ask("/api/batch", body)
            self.assertEqual(status, 400, body)
            self.assertIn(wrong, json.loads(answer)["error"])
        self.assertEqual(self.ask("/api/batch", {"files": [0], "stars": 1}, token=False)[0], 403)
        self.assertEqual(self.ask("/api/batch", {"files": [0], "stars": 1}, host="elsewhere.example")[0], 403)
        self.assertEqual(json.loads(self.ask("/api/files")[1])["files"][0]["stars"], 4)

    # Copies and moves, from the page ---------------------------------------------------------------------

    def there(self, folder):
        return sorted(one.relative_to(folder).as_posix() for one in folder.rglob("*") if one.is_file())

    def test_what_was_chosen_is_copied_from_the_page_without_its_notes(self):
        base = self.server.folder.parent
        to = base / "handover"
        self.said("/api/flag", {"i": 1, "flag": "pick"})
        self.said("/api/rate", {"i": 0, "stars": 3})
        would = self.said("/api/share", {"to": str(to), "what": "picks", "dry": True})
        self.assertEqual((would["dry"], would["exists"], would["copied"], would["unrated"]), (True, False, ["trip/harbour.jpg"], 0))
        self.assertFalse(to.exists())                                                         # a preview makes nothing
        self.assertEqual(self.ask("/api/share", {"to": str(to), "what": "picks"}, token=False)[0], 403)
        self.assertFalse(to.exists())
        done = self.said("/api/share", {"to": str(to), "what": "stars", "stars": 3})
        self.assertEqual((done["copied"], done["same"], done["exists"]), (["talk.mov", "trip/harbour.jpg"], 0, True))
        self.assertEqual(self.there(to), ["talk.mov", "trip/harbour.jpg"])                    # and no notes file
        self.assertTrue(notes.beside(self.photo).exists() and self.photo.exists())
        only = self.said("/api/share", {"to": str(to), "what": "selection", "files": [0], "dry": True})
        self.assertEqual((only["copied"], only["same"], only["stale"]), ([], 1, ["trip/harbour.jpg"]))
        pruned = self.said("/api/share", {"to": str(to), "what": "selection", "files": [0], "prune": True})
        self.assertEqual(pruned["pruned"], ["trip/harbour.jpg"])
        self.assertEqual(self.there(to), ["talk.mov"])
        self.said("/api/flag", {"i": 1, "flag": "reject"})                                    # a selection never shares a reject
        told = self.said("/api/share", {"to": str(base / "other"), "what": "selection", "files": [0, 1], "dry": True})
        self.assertEqual(told["copied"], ["talk.mov"])
        self.assertIn("turned down, so not shared", told["left"][0])
        for body, wrong in (({"to": str(self.server.folder / "picks")}, "inside the folder"),
                            ({"to": str(base)}, "holds the folder itself"), ({"to": "handover"}, "not a whole path"),
                            ({"to": "  "}, "name a folder"), ({"to": str(self.outside.resolve())}, "is a file"),
                            ({"to": str(to), "what": "everything"}, "what is copied"),
                            ({"to": str(to), "what": "selection", "files": []}, "no files"),
                            ({"to": str(to), "what": "selection", "files": [5]}, "no file"),
                            ({"to": str(to), "stars": 9}, "1 to 5")):
            status, answer, _ = self.ask("/api/share", body)
            self.assertEqual(status, 400, body)
            self.assertIn(wrong, json.loads(answer)["error"])

    def test_files_are_moved_from_the_page_with_their_notes_and_put_back(self):
        base = self.server.folder.parent
        to = base / "elsewhere" / "kept"
        self.said("/api/rate", {"i": 1, "stars": 5})
        self.said("/api/comment", {"i": 0, "text": "keep"})
        before = json.loads(self.ask("/api/files")[1])["made"]
        would = self.said("/api/move", {"to": str(to), "files": [0, 1], "dry": True})
        self.assertEqual(([one["name"] for one in would["moved"]], would["exists"], would["undo"]),
                         (["talk.mov", "trip/harbour.jpg"], False, None))
        self.assertFalse(to.exists())
        self.assertEqual(self.ask("/api/move", {"to": str(to), "files": [0]}, token=False)[0], 403)
        self.assertTrue(self.clip.exists())
        done = self.said("/api/move", {"to": str(to), "files": [0, 1]})
        self.assertEqual([one["to"] for one in done["moved"]], [str(to / "talk.mov"), str(to / "harbour.jpg")])
        self.assertEqual(self.there(to), ["harbour.jpg", "harbour.jpg.media-notes.json", "talk.mov",
                                          "talk.mov.media-notes.json"])
        self.assertFalse(self.clip.exists() or notes.beside(self.clip).exists() or self.photo.exists())
        listed = json.loads(self.ask("/api/files")[1])
        self.assertEqual((listed["files"], listed["made"] != before), ([], True))             # listed again
        self.assertEqual(self.ask("/api/undo", {"id": done["undo"]}, token=False)[0], 403)
        back = self.said("/api/undo", {"id": done["undo"]})
        self.assertEqual((back["back"], back["left"]), (2, []))
        self.assertTrue(self.clip.exists() and notes.beside(self.photo).exists())
        self.assertFalse((base / "elsewhere").exists())                                       # the folders it made are gone
        self.assertEqual(json.loads(self.ask("/api/files")[1])["files"][1]["stars"], 5)
        status, answer, _ = self.ask("/api/undo", {"id": done["undo"]})                       # once only
        self.assertEqual((status, json.loads(answer)["error"]), (400, "that can no longer be undone from here"))
        write_bytes(to / "talk.mov", 7, seed=b"q")                                            # never over a file
        told = self.said("/api/move", {"to": str(to), "files": [0, 1]})
        self.assertEqual([one["name"] for one in told["moved"]], ["trip/harbour.jpg"])
        self.assertIn("a file of that name is there already", told["left"][0])
        self.assertEqual(((to / "talk.mov").stat().st_size, self.clip.stat().st_size), (7, 5000))
        for body, wrong in (({"to": "kept", "files": [0]}, "not a whole path"), ({"to": str(to), "files": []}, "no files"),
                            ({"to": str(self.outside.resolve()), "files": [0]}, "is a file"),
                            ({"to": str(base / "Cutting Room Floor" / "x"), "files": [0]}, "on the cutting room floor")):
            status, answer, _ = self.ask("/api/move", body)
            self.assertEqual(status, 400, body)
            self.assertIn(wrong, json.loads(answer)["error"])
        told = self.said("/api/move", {"to": str(self.server.folder), "files": [0], "dry": True})
        self.assertEqual((told["moved"], "already in that folder" in told["left"][0]), ([], True))

    def test_one_way_of_a_sweep_files_chosen_and_undo(self):
        floor = self.server.folder.parent / "Cutting Room Floor"
        self.said("/api/flag", {"i": 0, "flag": "reject"})
        would = self.said("/api/sweep", {"dry": True, "only": [1], "reject": True})          # not rejected yet: it would be
        self.assertEqual(([one["name"] for one in would["going"]], would["back"]), (["trip/harbour.jpg"], 0))
        self.assertEqual(json.loads(self.ask("/api/file?i=1")[1])["flag"], None)              # a preview says nothing
        done = self.said("/api/sweep", {"only": [1], "reject": True})
        self.assertEqual((done["out"], done["going"][0]["to"]), (1, str(floor / "shown" / "trip" / "harbour.jpg")))
        self.assertTrue(self.clip.exists())                                                   # rejected, but not chosen
        listed = json.loads(self.ask("/api/files")[1])["files"]
        self.assertEqual([(one["name"], one["floor"], one["flag"]) for one in listed],
                         [("talk.mov", False, "reject"), ("trip/harbour.jpg", True, "reject")])
        back = self.said("/api/undo", {"id": done["undo"]})                                   # back, and not rejected
        self.assertEqual(back["back"], 1)
        listed = json.loads(self.ask("/api/files")[1])["files"]
        self.assertEqual([(one["floor"], one["flag"]) for one in listed], [(False, "reject"), (False, None)])
        self.assertFalse((floor / "shown").exists())
        self.assertEqual(self.said("/api/sweep", {"way": "back", "dry": True})["out"], 0)     # one way: nothing goes
        self.assertEqual(self.said("/api/sweep", {"way": "out"})["out"], 1)
        self.said("/api/flag", {"i": 0, "flag": "reject"})                                    # the one still in the folder
        went = self.said("/api/sweep", {"way": "back"})
        self.assertEqual((went["out"], went["back"]), (0, 0))                                 # one way: it stays
        self.assertTrue(self.photo.exists())
        everything = self.said("/api/sweep", {"way": "back", "back": True, "dry": True})
        self.assertEqual([one["name"] for one in everything["coming"]], ["talk.mov"])
        number = [one["i"] for one in json.loads(self.ask("/api/files")[1])["files"] if one["floor"]]
        came = self.said("/api/sweep", {"only": number, "back": True, "unreject": True})
        self.assertEqual(came["back"], 1)
        self.assertEqual(json.loads(self.ask("/api/files")[1])["files"][0]["flag"], None)
        self.said("/api/undo", {"id": came["undo"]})                                          # on the floor again
        listed = json.loads(self.ask("/api/files")[1])["files"]
        self.assertEqual([(one["name"], one["floor"]) for one in listed], [("trip/harbour.jpg", False), ("talk.mov", True)])
        self.assertIn("shown/talk.mov", json.loads((floor / ".floor.json").read_text())["files"])

    def flags(self):
        return {one["name"]: (one["floor"], one.get("flag")) for one in json.loads(self.ask("/api/files")[1])["files"]}

    def number(self, name):
        return next(one["i"] for one in json.loads(self.ask("/api/files")[1])["files"] if one["name"] == name)

    def test_undo_takes_back_what_the_move_said_and_nothing_else(self):
        self.said("/api/flag", {"i": 1, "flag": "pick"})                                      # a pick, before
        done = self.said("/api/sweep", {"only": [1], "reject": True})
        self.assertEqual((done["out"], done["notes"]), (1, []))
        self.assertEqual(self.flags()["trip/harbour.jpg"], (True, "reject"))
        self.said("/api/comment", {"i": self.number("trip/harbour.jpg"), "text": "said since"})
        back = self.said("/api/undo", {"id": done["undo"]})
        self.assertEqual((back["back"], back["notes"]), (1, []))
        self.assertEqual(self.flags()["trip/harbour.jpg"], (False, "pick"))                   # a pick again
        written = notes.read(notes.beside(self.photo)).notes
        self.assertEqual([one.kind for one in written], ["moment", "moment", "comment", "withdraw"])
        self.assertEqual(list(written[3].withdraws), [written[1].id])                               # only the one it wrote
        self.said("/api/flag", {"i": 0, "flag": "pick"})
        done = self.said("/api/sweep", {"only": [0], "reject": True})
        self.said("/api/flag", {"i": self.number("talk.mov"), "flag": "pick"})               # picked on the floor, since
        self.said("/api/undo", {"id": done["undo"]})
        self.assertEqual(self.flags()["talk.mov"], (False, "pick"))                           # and that is left alone
        self.said("/api/flag", {"i": 0, "flag": "reject"})                                    # rejected, then brought back
        self.said("/api/sweep", {"way": "out"})
        came = self.said("/api/sweep", {"only": [self.number("talk.mov")], "back": True, "unreject": True})
        self.assertEqual(self.flags()["talk.mov"], (False, None))
        self.said("/api/undo", {"id": came["undo"]})
        self.assertEqual(self.flags()["talk.mov"], (True, "reject"))                          # rejected, as it was
        came = self.said("/api/sweep", {"only": [self.number("talk.mov")], "back": True, "unreject": True})
        self.said("/api/flag", {"i": self.number("talk.mov"), "flag": "pick"})               # picked since it came back
        self.said("/api/undo", {"id": came["undo"]})
        self.assertEqual(self.flags()["talk.mov"], (True, "pick"))                            # the pick is not overruled

    def test_a_move_that_happened_is_finished_whatever_its_notes_do(self):
        floor = self.server.folder.parent / "Cutting Room Floor"
        self.said("/api/flag", {"i": 0, "flag": "reject"})
        self.said("/api/sweep", {"way": "out"})
        notes.beside(floor / "shown" / "talk.mov").write_text("{ not json")                   # its notes are broken
        came = self.said("/api/sweep", {"only": [self.number("talk.mov")], "back": True, "unreject": True})
        self.assertEqual((came["back"], len(came["notes"])), (1, 1))                          # moved, and said apart
        self.assertIn("talk.mov: brought back, but still rejected", came["notes"][0])
        self.assertTrue(came["undo"])
        self.assertTrue(self.clip.exists())
        self.assertFalse(self.flags()["talk.mov"][0])                                         # the list was made again
        with mock.patch.object(self.server, "_add", side_effect=OSError(13, "Permission denied")):
            back = self.said("/api/undo", {"id": came["undo"]})
        self.assertEqual((back["back"], back["notes"]), (1, []))                              # nothing to say of it
        self.assertTrue(self.flags()["talk.mov"][0])
        done = self.said("/api/sweep", {"only": [self.number("trip/harbour.jpg")], "reject": True})
        with mock.patch.object(self.server, "_add", side_effect=OSError(13, "Permission denied")):
            back = self.said("/api/undo", {"id": done["undo"]})
        self.assertEqual(back["back"], 1)                                                     # put back all the same
        self.assertIn("harbour.jpg: put back, but still rejected: Permission denied", back["notes"][0])
        self.assertEqual(self.flags()["trip/harbour.jpg"], (False, "reject"))
        with mock.patch.object(self.server, "_add", side_effect=OSError(13, "Permission denied")):
            told = self.said("/api/sweep", {"only": [self.number("trip/harbour.jpg")], "reject": True, "below": None})
            self.assertEqual(told["out"], 1)                                                  # rejected already: it goes
        self.said("/api/undo", {"id": told["undo"]})
        self.said("/api/flag", {"i": self.number("trip/harbour.jpg"), "flag": None})
        with mock.patch.object(self.server, "_add", side_effect=OSError(13, "Permission denied")):
            told = self.said("/api/sweep", {"only": [self.number("trip/harbour.jpg")], "reject": True})
        self.assertEqual((told["out"], told["undo"]), (0, None))                              # not rejected: it stays
        self.assertIn("could not be rejected, so it stays", told["notes"][0])
        self.assertTrue(self.photo.exists())

    def test_what_is_at_a_path_typed_in(self):
        base = self.server.folder.parent
        (base / "there").mkdir()
        write_bytes(base / "there" / "one.jpg", 5)
        self.assertEqual(self.ask("/api/where", {"to": str(base / "there")}, token=False)[0], 403)
        got = self.said("/api/where", {"to": str(base / "there")})
        self.assertEqual((got["path"], got["exists"], got["refused"], got["holds"]), (str(base / "there"), True, None, 1))
        got = self.said("/api/where", {"to": str(base / "new" / "deeper")})
        self.assertEqual((got["exists"], got["refused"], got["under"]), (False, None, str(base)))
        self.assertFalse((base / "new").exists())                                             # asking makes nothing
        for body, wrong in (({"to": "there"}, "not a whole path"), ({"to": ""}, "name a folder"),
                            ({"to": str(self.server.folder / "in")}, "inside the folder"),
                            ({"to": str(self.outside.resolve())}, "is a file"),
                            ({"to": str(base / "Cutting Room Floor"), "for": "move"}, "on the cutting room floor")):
            got = self.said("/api/where", body)
            self.assertIn(wrong, got["refused"], body)
        self.assertIsNone(self.said("/api/where", {"to": str(self.server.folder / "in"), "for": "move"})["refused"])

    def test_the_folder_dialog_is_the_systems_and_never_holds_up_the_page(self):
        import threading

        from constructive_media.notes import desktop

        base = self.server.folder.parent
        self.assertEqual(self.ask("/api/choose-folder", {}, token=False)[0], 403)
        self.assertEqual(self.ask("/api/choose-folder", {}, host="elsewhere.example")[0], 403)
        with mock.patch.object(desktop, "can_choose", return_value=False):
            self.assertEqual(self.said("/api/choose-folder", {}), {"path": None, "unavailable": True})
            self.assertFalse(json.loads(self.ask("/api/files")[1])["chooser"])
        asked = []
        with mock.patch.object(desktop, "can_choose", return_value=True), \
                mock.patch.object(desktop, "choose_folder", side_effect=lambda prompt: asked.append(prompt) or base / "picked"):
            self.assertEqual(self.said("/api/choose-folder", {"for": "move", "prompt": 'x" & (do shell script "id")'}),
                             {"path": str(base / "picked"), "unavailable": False})
            self.assertTrue(json.loads(self.ask("/api/files")[1])["chooser"])
        self.assertEqual(asked, ["Move the files to this folder"])                            # the words are the engine's own
        with mock.patch.object(desktop, "can_choose", return_value=True), \
                mock.patch.object(desktop, "choose_folder", return_value=None):
            self.assertEqual(self.said("/api/choose-folder", {}), {"path": None, "unavailable": False})   # closed
        opened, close = threading.Event(), threading.Event()

        def waits(prompt):
            opened.set()
            close.wait(10)
            return base / "late"

        answers = []
        with mock.patch.object(desktop, "can_choose", return_value=True), \
                mock.patch.object(desktop, "choose_folder", side_effect=waits):
            first = threading.Thread(target=lambda: answers.append(self.said("/api/choose-folder", {})))
            first.start()
            self.assertTrue(opened.wait(10))
            self.assertEqual(self.said("/api/rate", {"i": 0, "stars": 2})["stars"], 2)       # the page goes on working
            self.assertEqual(self.ask("/api/files")[0], 200)
            status, answer, _ = self.ask("/api/choose-folder", {})
            self.assertEqual(status, 400)
            self.assertIn("already open", json.loads(answer)["error"])
            close.set()
            first.join(10)
        self.assertEqual(answers, [{"path": str(base / "late"), "unavailable": False}])

    def test_only_its_own_places_are_shown_in_the_file_manager(self):
        from constructive_media.notes import desktop

        base = self.server.folder.parent
        with mock.patch.object(desktop, "reveal") as shown:
            self.assertEqual(self.ask("/api/reveal", {"what": "folder"}, token=False)[0], 403)
            self.assertEqual(self.said("/api/reveal", {"what": "folder"})["shown"], str(self.server.folder))
            self.assertEqual(self.said("/api/reveal", {"i": 1})["shown"], str(self.server.folder / "trip" / "harbour.jpg"))
            for body, wrong in (({"what": "floor"}, "no cutting room floor yet"), ({"path": str(base)}, "only the folder"),
                                ({"path": str(self.outside)}, "only the folder"), ({"i": 9}, "no file"), ({}, "only the folder")):
                status, answer, _ = self.ask("/api/reveal", body)
                self.assertEqual(status, 400, body)
                self.assertIn(wrong, json.loads(answer)["error"])
            self.said("/api/flag", {"i": 1, "flag": "pick"})
            self.said("/api/share", {"to": str(base / "handover"), "what": "picks"})
            self.assertEqual(self.said("/api/reveal", {"path": str(base / "handover")})["shown"], str(base / "handover"))
            self.said("/api/sweep", {"only": [0], "reject": True})
            self.assertEqual(self.said("/api/reveal", {"what": "floor"})["shown"], str(base / "Cutting Room Floor"))
        self.assertEqual([call.args[0] for call in shown.call_args_list],
                         [self.server.folder, self.server.folder / "trip" / "harbour.jpg", base / "handover",
                          base / "Cutting Room Floor"])
        listed = json.loads(self.ask("/api/files")[1])
        self.assertEqual(listed["manager"], desktop.manager())
        self.assertEqual(json.loads(self.ask("/api/file?i=0")[1])["path"], str(self.server.files[0]))

    def test_the_command(self):
        status, out, _ = run_cli("view", "--help")
        self.assertEqual(status, 0)
        self.assertIn("FOLDER", out)
        status, _, err = run_cli("view", str(self.folder / "missing"))
        self.assertEqual(status, 1)
        self.assertIn("not a folder", err)


class FloorTest(unittest.TestCase):
    """`media sweep`: what was turned down leaves the folder for the floor, keeping its place, and comes back."""

    def setUp(self):
        from constructive_media.notes import floor

        self.floor = floor
        self.folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.settings = Settings.from_env({"CONSTRUCTIVE_MEDIA_HOME": str(self.folder / "home"),
                                           "CONSTRUCTIVE_MEDIA_PERSON": "ada"})
        patcher = mock.patch.object(Settings, "from_env", return_value=self.settings)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.shoot = self.folder / "shoots" / "harbour"
        self.gulls = write_bytes(self.shoot / "b-roll" / "gulls.mov", 900)
        self.mast = write_bytes(self.shoot / "mast.jpg", 800, seed=b"m")
        self.pier = write_bytes(self.shoot / "pier.jpg", 700, seed=b"p")
        self.boat = write_bytes(self.shoot / "boat.jpg", 600, seed=b"b")

    def say(self, media, kind, **fields):
        store.add(media, notes.note("person:ada", kind, **fields), settings=self.settings)

    def reject(self, media, sign=-1):
        self.say(media, "moment", value={"label": "pick"}, sign=sign)

    def stars(self, media, stars):
        self.say(media, "rating", value={"stars": stars})

    def test_where_the_floor_is(self):
        beside = self.shoot.parent / "Cutting Room Floor"
        self.assertEqual(self.floor.floor_for(self.shoot, settings=self.settings), beside)
        above = self.folder / "Cutting Room Floor"
        above.mkdir()
        self.assertEqual(self.floor.floor_for(self.shoot, settings=self.settings), above)      # the nearest there is
        self.assertEqual(self.floor.place(self.gulls, above), above / "shoots" / "harbour" / "b-roll" / "gulls.mov")
        self.assertEqual(self.floor.home(above / "shoots" / "harbour" / "mast.jpg", above), self.mast)
        self.assertEqual(self.floor.floor_for(above / "shoots", settings=self.settings), above)
        named = dataclasses.replace(self.settings, floor=self.folder / "elsewhere" / "out")
        self.assertEqual(self.floor.floor_for(self.shoot, settings=named), self.folder / "elsewhere" / "out")
        with self.assertRaisesRegex(self.floor.FloorError, "is not under"):
            self.floor.plan(self.shoot, floor=self.folder / "elsewhere" / "out", settings=self.settings)

    def test_only_what_was_turned_down_moves_and_its_notes_go_with_it(self):
        self.reject(self.gulls)
        self.stars(self.mast, 2)
        self.stars(self.pier, 5)
        self.say(self.gulls, "moment", when=[1, 2], value={"label": "pick"}, sign=1)   # a stretch picked: not the file
        self.say(self.boat, "moment", when=[0, 1], value={"label": "pick"}, sign=-1)
        copy = self.gulls.with_name("gulls.mov.media-notes (Ada's conflicted copy 2026-01-02).json")
        copy.write_text(notes.beside(self.gulls).read_text())
        would = self.floor.sweep(self.shoot, dry=True, settings=self.settings)
        self.assertEqual(([one.media for one in would.out], would.dry), ([self.gulls], True))
        self.assertTrue(self.gulls.exists())
        told = self.floor.sweep(self.shoot, settings=self.settings)
        floor = self.shoot.parent / "Cutting Room Floor"
        there = floor / "harbour" / "b-roll" / "gulls.mov"
        self.assertEqual([(one.media, one.to, one.why) for one in told.out], [(self.gulls, there, "turned down")])
        self.assertEqual(there.stat().st_size, 900)
        self.assertEqual(sorted(one.name for one in there.parent.iterdir()),
                         ["gulls.mov", "gulls.mov.media-notes (Ada's conflicted copy 2026-01-02).json",
                          "gulls.mov.media-notes.json"])
        self.assertEqual(sorted(one.name for one in self.shoot.iterdir() if not one.name.endswith(".json")),
                         ["b-roll", "boat.jpg", "mast.jpg", "pier.jpg"])         # a stretch turned down stays
        self.assertEqual(self.floor.said_of(there), self.floor.Said(0, "reject"))  # found again where it is
        self.assertEqual(json.loads((floor / ".floor.json").read_text())["files"]["harbour/b-roll/gulls.mov"]["why"],
                         "turned down")
        again = self.floor.sweep(self.shoot, settings=self.settings)
        self.assertEqual((again.out, again.back, again.left), ([], [], []))

    def test_few_stars_go_only_when_asked_and_come_back_by_the_rule_they_went_by(self):
        self.stars(self.mast, 2)
        self.stars(self.pier, 1)
        self.stars(self.boat, 1)
        self.reject(self.boat, sign=1)                                           # a pick stays whatever its stars
        self.stars(self.gulls, 3)
        self.assertEqual(self.floor.sweep(self.shoot, settings=self.settings).out, [])
        told = self.floor.sweep(self.shoot, below=3, settings=self.settings)
        self.assertEqual([(one.media.name, one.why) for one in told.out],
                         [("mast.jpg", "2 stars, fewer than 3"), ("pier.jpg", "1 star, fewer than 3")])
        plain = self.floor.sweep(self.shoot, settings=self.settings)               # a plain sweep brings neither back
        self.assertEqual((plain.out, plain.back), ([], []))
        floor = self.shoot.parent / "Cutting Room Floor"
        self.stars(floor / "harbour" / "mast.jpg", 4)
        told = self.floor.sweep(self.shoot, settings=self.settings)
        self.assertEqual([one.to for one in told.back], [self.mast])
        self.assertTrue(self.mast.exists())
        with self.assertRaisesRegex(self.floor.FloorError, "2 to 5"):
            self.floor.sweep(self.shoot, below=1, settings=self.settings)

    def test_nothing_is_written_over_and_everything_comes_back_when_asked(self):
        self.reject(self.mast)
        floor = self.shoot.parent / "Cutting Room Floor"
        taken = write_bytes(floor / "harbour" / "mast.jpg", 50, seed=b"z")
        told = self.floor.sweep(self.shoot, settings=self.settings)
        self.assertEqual((told.out, [one[0] for one in told.left]), ([], [self.mast]))
        self.assertEqual((self.mast.stat().st_size, taken.stat().st_size), (800, 50))
        taken.unlink()
        self.reject(self.pier)
        self.assertEqual(len(self.floor.sweep(self.shoot, settings=self.settings).out), 2)
        by_hand = write_bytes(floor / "harbour" / "left-here.jpg", 40, seed=b"h")
        self.assertEqual(self.floor.sweep(self.shoot, settings=self.settings).back, [])   # put there by hand: stays
        write_bytes(self.pier, 10, seed=b"n")                                    # its old place is taken
        told = self.floor.sweep(self.shoot, back=True, settings=self.settings)
        self.assertEqual(sorted(one.to.name for one in told.back), ["left-here.jpg", "mast.jpg"])
        self.assertEqual([one[0].name for one in told.left], ["pier.jpg"])
        self.assertEqual((self.mast.stat().st_size, self.pier.stat().st_size), (800, 10))
        self.assertFalse(by_hand.exists())
        self.assertEqual(list(json.loads((floor / ".floor.json").read_text())["files"]), ["harbour/pier.jpg"])

    def test_a_file_and_its_notes_are_never_left_apart_nor_put_over_a_stray_copy(self):
        self.reject(self.mast)
        floor = self.shoot.parent / "Cutting Room Floor"
        stray = floor / "harbour" / "mast.jpg.media-notes (Ada's conflicted copy 2026-01-02).json"
        stray.parent.mkdir(parents=True)
        stray.write_text("{}")
        notes.beside(self.mast).with_name(stray.name).write_text(notes.beside(self.mast).read_text())
        told = self.floor.sweep(self.shoot, settings=self.settings)
        self.assertEqual((told.out, [one[0] for one in told.left]), ([], [self.mast]))
        self.assertEqual(stray.read_text(), "{}")
        stray.unlink()
        with mock.patch.object(self.floor, "_put", side_effect=self._first_then_fail(self.floor._put)):
            told = self.floor.sweep(self.shoot, settings=self.settings)
        self.assertEqual(told.out, [])
        self.assertIn("could not be moved", told.left[0][1])
        self.assertTrue(self.mast.exists() and notes.beside(self.mast).exists())      # put back, with its notes
        self.assertEqual(self.floor.said_of(self.mast).flag, "reject")
        self.assertEqual(len(self.floor.sweep(self.shoot, settings=self.settings).out), 1)   # and it goes next time

    @staticmethod
    def _first_then_fail(real):
        calls = []

        def put(one, to):
            calls.append(one)
            if len(calls) > 1:
                raise OSError(13, "Permission denied")
            real(one, to)
        return put

    def test_only_the_files_chosen_and_a_sweep_undone(self):
        self.reject(self.gulls)
        self.reject(self.mast)
        would = self.floor.plan(self.shoot, only=[self.mast, self.pier], settings=self.settings)
        self.assertEqual([one.media for one in would.out], [self.mast])                        # pier is not turned down
        would = self.floor.plan(self.shoot, only=[self.pier], whatever=True, settings=self.settings)
        self.assertEqual([(one.media, one.why) for one in would.out], [(self.pier, "turned down")])
        told = self.floor.sweep(self.shoot, only=[self.mast], settings=self.settings)
        floor = self.shoot.parent / "Cutting Room Floor"
        self.assertEqual([one.to for one in told.out], [floor / "harbour" / "mast.jpg"])
        self.assertTrue(self.gulls.exists())
        self.assertEqual(self.floor.plan(self.shoot, only=[self.gulls], back=True, settings=self.settings).back, [])
        write_bytes(self.mast, 5, seed=b"n")                                                   # its old place is taken
        back = self.floor.undo(told)
        self.assertEqual((back.back, [one[0] for one in back.left]), ([], [floor / "harbour" / "mast.jpg"]))
        self.mast.unlink()
        back = self.floor.undo(told)
        self.assertEqual([(one.media, one.to) for one in back.back], [(floor / "harbour" / "mast.jpg", self.mast)])
        self.assertTrue(notes.beside(self.mast).exists())
        self.assertEqual(self.floor.said_of(self.mast).flag, "reject")                          # nothing said is changed
        self.assertEqual(self.floor.record(floor), {})
        self.assertFalse((floor / "harbour").exists())
        self.stars(self.pier, 2)
        self.floor.sweep(self.shoot, below=3, only=[self.pier], settings=self.settings)
        came = self.floor.sweep(self.shoot, back=True, only=[floor / "harbour" / "pier.jpg"], settings=self.settings)
        self.assertEqual(came.was["harbour/pier.jpg"]["below"], 3)
        again = self.floor.undo(came)                                                           # on the floor, as it was said
        self.assertEqual([one.to for one in again.out], [floor / "harbour" / "pier.jpg"])
        self.assertEqual(self.floor.record(floor)["harbour/pier.jpg"]["below"], 3)
        self.assertEqual(self.floor.undo(self.floor.sweep(self.shoot, dry=True, settings=self.settings)).back, [])

    def test_a_file_is_moved_with_its_notes_or_not_at_all(self):
        self.stars(self.mast, 4)
        to = self.folder / "kept" / "mast.jpg"
        to.parent.mkdir()
        self.assertFalse(self.floor.taken(self.mast, to))
        notes.beside(to).write_text("{}")                                                      # its notes' place is taken
        self.assertTrue(self.floor.taken(self.mast, to))
        with self.assertRaises(FileExistsError):
            self.floor.move_with_notes(self.mast, to)
        self.assertTrue(self.mast.exists() and notes.beside(self.mast).exists() and not to.exists())
        notes.beside(to).unlink()
        self.floor.move_with_notes(self.mast, to)
        self.assertEqual((to.stat().st_size, self.floor.said_of(to).stars, self.mast.exists()), (800, 4, False))
        with self.assertRaises(FileExistsError):
            self.floor.move_with_notes(self.pier, to)
        self.assertEqual((self.pier.stat().st_size, to.stat().st_size), (700, 800))
        self.assertEqual(self.floor.tell_moved([]), 0)

    def test_the_command(self):
        self.reject(self.gulls)
        status, out, _ = run_cli("sweep", str(self.shoot), "--dry-run")
        self.assertEqual(status, 0)
        self.assertIn("1 file would go to", out)
        self.assertIn("nothing moved", out)
        self.assertTrue(self.gulls.exists())
        status, out, _ = run_cli("sweep", str(self.shoot))
        self.assertEqual(status, 0)
        self.assertIn("1 file went to", out)
        self.assertFalse(self.gulls.exists())
        status, out, _ = run_cli("sweep", str(self.shoot), "--back")
        self.assertIn("1 came back", out)
        self.assertTrue(self.gulls.exists())
        status, _, err = run_cli("sweep", str(self.folder / "missing"))
        self.assertEqual(status, 1)
        self.assertIn("not a folder", err)


class ShareTest(unittest.TestCase):
    """`media share`: copies of what was chosen, under the same names, and no notes file with them."""

    def setUp(self):
        from constructive_media.notes import share

        self.share = share
        self.folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.settings = Settings.from_env({"CONSTRUCTIVE_MEDIA_HOME": str(self.folder / "home"),
                                           "CONSTRUCTIVE_MEDIA_PERSON": "ada"})
        patcher = mock.patch.object(Settings, "from_env", return_value=self.settings)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.shoot = self.folder / "harbour"
        self.to = self.folder / "handover"
        self.files = {name: write_bytes(self.shoot / name, size, seed=name[:1].encode()) for name, size in
                      (("b-roll/gulls.mov", 900), ("mast.jpg", 800), ("pier.jpg", 700), ("boat.jpg", 600),
                       ("quay.jpg", 500))}
        self.say("b-roll/gulls.mov", "moment", value={"label": "pick"}, sign=1)
        self.say("b-roll/gulls.mov", "comment", value={"text": "not for anyone else to read"})
        self.say("mast.jpg", "rating", value={"stars": 4})
        self.say("mast.jpg", "tag", value={"label": "Cover"})
        self.say("pier.jpg", "rating", value={"stars": 3})
        self.say("boat.jpg", "rating", value={"stars": 5})
        self.say("boat.jpg", "moment", value={"label": "pick"}, sign=-1)

    def say(self, name, kind, **fields):
        store.add(self.files[name], notes.note("person:ada", kind, **fields), settings=self.settings)

    def there(self):
        return sorted(one.relative_to(self.to).as_posix() for one in self.to.rglob("*") if one.is_file())

    def test_what_was_chosen_is_copied_and_nothing_said_of_it(self):
        would = self.share.share(self.shoot, self.to, dry=True, settings=self.settings)
        self.assertEqual((would.chosen, len(would.copied), would.unrated), (2, 2, 1))
        self.assertFalse(self.to.exists())
        told = self.share.share(self.shoot, self.to, settings=self.settings)
        self.assertEqual(self.there(), ["b-roll/gulls.mov", "mast.jpg"])          # not three stars, not turned down
        self.assertEqual((self.to / "mast.jpg").read_bytes(), self.files["mast.jpg"].read_bytes())
        self.assertEqual((len(told.copied), told.same), (2, 0))
        again = self.share.share(self.shoot, self.to, settings=self.settings)
        self.assertEqual((again.copied, again.same), ([], 2))
        self.assertEqual(self.share.share(self.shoot, self.to, stars=3, settings=self.settings).chosen, 3)
        self.assertEqual(self.share.share(self.shoot, self.folder / "b", picks_only=True, settings=self.settings).chosen, 1)
        self.assertEqual(self.share.share(self.shoot, self.folder / "c", tag="cover", settings=self.settings).chosen, 1)
        self.assertEqual(sorted(one.name for one in self.shoot.iterdir() if one.suffix == ".jpg"),
                         ["boat.jpg", "mast.jpg", "pier.jpg", "quay.jpg"])       # nothing left the folder

    def test_what_is_no_longer_chosen_is_said_and_taken_out_only_when_asked(self):
        self.share.share(self.shoot, self.to, stars=3, settings=self.settings)
        mine = write_bytes(self.to / "from-me.jpg", 30)
        self.say("pier.jpg", "rating", value={"stars": 1})
        self.say("mast.jpg", "moment", value={"label": "pick"}, sign=-1)
        told = self.share.share(self.shoot, self.to, stars=3, settings=self.settings)
        self.assertEqual(sorted(one.name for one in told.stale), ["mast.jpg", "pier.jpg"])
        self.assertEqual(self.there(), ["b-roll/gulls.mov", "from-me.jpg", "mast.jpg", "pier.jpg"])
        write_bytes(self.to / "pier.jpg", 9)                                     # changed there since: left
        told = self.share.share(self.shoot, self.to, stars=3, prune=True, settings=self.settings)
        self.assertEqual(([one.name for one in told.pruned], [one[0].name for one in told.left]),
                         (["mast.jpg"], ["pier.jpg"]))
        self.assertEqual(self.there(), ["b-roll/gulls.mov", "from-me.jpg", "pier.jpg"])
        self.assertTrue(mine.exists())
        write_bytes(self.files["b-roll/gulls.mov"], 950)                         # the original changed: copied again
        store.add(self.files["b-roll/gulls.mov"], notes.note("person:ada", "moment", value={"label": "pick"}, sign=1),
                  settings=self.settings)
        told = self.share.share(self.shoot, self.to, stars=3, settings=self.settings)
        self.assertEqual([one.name for one in told.copied], ["gulls.mov"])
        self.assertEqual((self.to / "b-roll" / "gulls.mov").stat().st_size, 950)

    def test_a_share_is_never_inside_what_it_shares_nor_over_a_file_it_did_not_put_there(self):
        for to, wrong in ((self.shoot / "picks", "inside the folder"), (self.shoot, "inside the folder"),
                          (self.folder, "holds the folder itself")):
            with self.assertRaisesRegex(self.share.ShareError, wrong):
                self.share.share(self.shoot, to, settings=self.settings)
        write_bytes(self.to / "mast.jpg", 20)
        told = self.share.share(self.shoot, self.to, settings=self.settings)
        self.assertEqual([one[0].name for one in told.left], ["mast.jpg"])
        self.assertEqual((self.to / "mast.jpg").stat().st_size, 20)
        self.assertEqual(self.there(), ["b-roll/gulls.mov", "mast.jpg"])         # the rest was copied, and is known
        self.assertEqual(self.share.share(self.shoot, self.to, settings=self.settings).same, 1)
        other = self.folder / "quay"                                              # another folder, the same names
        write_bytes(other / "b-roll" / "gulls.mov", 900, seed=b"q")
        store.add(other / "b-roll" / "gulls.mov", notes.note("person:ada", "rating", value={"stars": 5}),
                  settings=self.settings)
        told = self.share.share(other, self.to, settings=self.settings)
        self.assertEqual(([one[0].name for one in told.left], told.same), (["gulls.mov"], 0))
        self.assertEqual((self.to / "b-roll" / "gulls.mov").read_bytes()[:1], b"b")
        outside = self.folder / "outside"
        outside.mkdir()
        (self.folder / "linked").mkdir()
        (self.folder / "linked" / "b-roll").symlink_to(outside, target_is_directory=True)
        told = self.share.share(self.shoot, self.folder / "linked", picks_only=True, settings=self.settings)
        self.assertIn("leads out of the folder", told.left[0][1])
        self.assertEqual(list(outside.iterdir()), [])

    def test_the_files_named_are_shared_whatever_their_stars(self):
        named = [self.files["pier.jpg"], self.files["quay.jpg"], self.files["boat.jpg"], self.folder / "elsewhere.jpg"]
        would = self.share.share(self.shoot, self.to, files=named, dry=True, settings=self.settings)
        self.assertEqual((would.chosen, [one.name for one in would.copied]), (2, ["pier.jpg", "quay.jpg"]))
        self.assertEqual([(one.name, why) for one, why in would.left],
                         [("boat.jpg", "turned down, so not shared"), ("elsewhere.jpg", "not a file of this folder")])
        told = self.share.share(self.shoot, self.to, files=named, settings=self.settings)
        self.assertEqual(self.there(), ["pier.jpg", "quay.jpg"])                               # and no notes file
        self.assertEqual(len(told.copied), 2)
        tagged = self.share.share(self.shoot, self.folder / "b", files=list(self.files.values()), tag="cover",
                                  settings=self.settings)
        self.assertEqual([one.name for one in tagged.copied], ["mast.jpg"])
        self.assertEqual(self.share.share(self.shoot, self.folder / "c", files=[], settings=self.settings).chosen, 0)
        picks = self.share.share(self.shoot, self.to, settings=self.settings)                  # what the names put there
        self.assertEqual(sorted(one.name for one in picks.stale), ["pier.jpg", "quay.jpg"])     # is this folder's own
        self.assertEqual(self.share.destination(self.shoot, self.to), self.to)
        with self.assertRaisesRegex(self.share.ShareError, "is a file"):
            self.share.destination(self.shoot, write_bytes(self.folder / "a-file", 3))

    def test_the_command(self):
        status, out, _ = run_cli("share", str(self.shoot), "--to", str(self.to))
        self.assertEqual(status, 0)
        self.assertIn("2 files chosen: 2 copied, 0 there already", out)
        self.assertIn("1 file in the folder is not rated yet", out)
        self.assertIn("No notes file was copied.", out)
        self.assertEqual(self.there(), ["b-roll/gulls.mov", "mast.jpg"])
        status, _, err = run_cli("share", str(self.shoot), "--to", str(self.shoot / "picks"))
        self.assertEqual(status, 1)
        self.assertIn("inside the folder", err)


class MovesTest(unittest.TestCase):
    """Files moved to another folder from `media view`: each with its notes, never over a file, and put back."""

    def setUp(self):
        from constructive_media.notes import moves

        self.moves = moves
        self.folder = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.folder, ignore_errors=True)
        self.settings = Settings.from_env({"CONSTRUCTIVE_MEDIA_HOME": str(self.folder / "home"),
                                           "CONSTRUCTIVE_MEDIA_PERSON": "ada"})
        patcher = mock.patch.object(Settings, "from_env", return_value=self.settings)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.shoot = self.folder / "harbour"
        self.gulls = write_bytes(self.shoot / "b-roll" / "gulls.mov", 900)
        self.mast = write_bytes(self.shoot / "mast.jpg", 800, seed=b"m")
        self.pier = write_bytes(self.shoot / "pier.jpg", 700, seed=b"p")
        store.add(self.mast, notes.note("person:ada", "rating", value={"stars": 4}), settings=self.settings)
        store.add(self.gulls, notes.note("person:ada", "comment", value={"text": "the long one"}), settings=self.settings)
        self.to = self.folder / "elsewhere" / "kept"

    def there(self, folder):
        return sorted(one.relative_to(folder).as_posix() for one in folder.rglob("*") if one.is_file())

    def test_files_go_with_their_notes_and_come_back(self):
        would = self.moves.move(self.shoot, [self.gulls, self.mast, self.pier], self.to, dry=True, settings=self.settings)
        self.assertEqual(([one.to for one in would.moved], would.left, would.dry),
                         ([self.to / "gulls.mov", self.to / "mast.jpg", self.to / "pier.jpg"], [], True))
        self.assertFalse(self.to.exists())
        told = self.moves.move(self.shoot, [self.gulls, self.mast, self.pier], self.to, settings=self.settings)
        self.assertEqual(self.there(self.to), ["gulls.mov", "gulls.mov.media-notes.json", "mast.jpg",
                                               "mast.jpg.media-notes.json", "pier.jpg"])
        self.assertEqual(self.there(self.shoot), [])
        self.assertEqual(told.made, [self.folder / "elsewhere", self.to])
        self.assertEqual(self.moves.tell_database(told), 0)                                    # no database: no matter
        write_bytes(self.pier, 3, seed=b"n")                                                   # its old place is taken
        back = self.moves.undo(told)
        self.assertEqual(([one.to for one in back.moved], [one[0] for one in back.left]),
                         ([self.gulls, self.mast], [self.to / "pier.jpg"]))
        self.assertTrue(notes.beside(self.mast).exists() and notes.beside(self.gulls).exists())
        self.assertEqual((self.pier.stat().st_size, (self.to / "pier.jpg").stat().st_size), (3, 700))
        self.assertTrue(self.to.is_dir())                                                      # not empty: it stays
        self.assertEqual(self.moves.undo(self.moves.move(self.shoot, [self.mast], self.to, dry=True,
                                                         settings=self.settings)).moved, [])

    def test_nothing_is_written_over_and_what_cannot_move_is_said(self):
        write_bytes(self.to / "mast.jpg", 20, seed=b"z")
        notes.beside(self.to / "pier.jpg").write_text("{}")                                    # only its notes' place
        floor = self.folder / "Cutting Room Floor"
        swept = write_bytes(floor / "harbour" / "old.jpg", 5)
        outside = write_bytes(self.folder / "outside.jpg", 5)
        told = self.moves.move(self.shoot, [self.mast, self.pier, self.gulls, swept, outside,
                                            self.shoot / "missing.jpg"], self.to, settings=self.settings)
        self.assertEqual([one.media for one in told.moved], [self.gulls])
        said = {media.name: why for media, why in told.left}
        self.assertIn("a file of that name is there already", said["mast.jpg"])
        self.assertIn("a file of that name is there already", said["pier.jpg"])
        self.assertEqual((said["old.jpg"], said["outside.jpg"], said["missing.jpg"]),
                         ("on the cutting room floor: bring it back first", "not a file of this folder",
                          "not a file that can be moved"))
        self.assertEqual(((self.to / "mast.jpg").stat().st_size, self.mast.stat().st_size), (20, 800))
        self.assertTrue(self.pier.exists())
        two = self.moves.move(self.shoot, [self.pier, write_bytes(self.shoot / "b-roll" / "Pier.JPG", 4)],
                              self.folder / "flat", dry=True, settings=self.settings)
        self.assertEqual(([one.media for one in two.moved], len(two.left)), ([self.pier], 1))  # one name, one place
        self.assertEqual(two.left[0][1], "pier.jpg was chosen too and has the same name: that one goes and this one stays")
        inside = self.moves.move(self.shoot, [self.pier], self.shoot / "keepers", settings=self.settings)
        self.assertEqual([one.to for one in inside.moved], [self.shoot / "keepers" / "pier.jpg"])   # a folder of its own
        same = self.moves.move(self.shoot, [self.shoot / "keepers" / "pier.jpg"], self.shoot / "keepers",
                               settings=self.settings)
        self.assertEqual(same.left[0][1], "already in that folder")

    def test_where_files_may_not_go(self):
        for to, wrong in ((self.mast, "is a file"), (self.folder / "Cutting Room Floor" / "harbour", "on the cutting room floor")):
            with self.assertRaisesRegex(self.moves.MoveError, wrong):
                self.moves.move(self.shoot, [self.pier], to, settings=self.settings)
        with self.assertRaisesRegex(self.moves.MoveError, "not a folder"):
            self.moves.move(self.folder / "missing", [self.pier], self.to, settings=self.settings)
        with mock.patch.object(self.moves.floors, "move_with_notes", side_effect=OSError(13, "Permission denied")):
            told = self.moves.move(self.shoot, [self.pier], self.to, settings=self.settings)
        self.assertEqual((told.moved, told.left[0][1]), ([], "could not be moved: Permission denied"))
        self.assertFalse((self.folder / "elsewhere").exists())                                  # nothing moved: nothing made


class DesktopTest(unittest.TestCase):
    """The system's folder dialog and file manager, asked for by a page's server: each run as a list, never a shell."""

    def setUp(self):
        from constructive_media.notes import desktop

        self.desktop = desktop

    def on(self, platform, programs=()):
        return (mock.patch.object(self.desktop.sys, "platform", platform),
                mock.patch.object(self.desktop.shutil, "which",
                                  side_effect=lambda name: f"/usr/bin/{name}" if name in programs else None))

    def test_the_dialog_each_system_has(self):
        first, second = self.on("darwin", ["osascript"])
        with first, second:
            command = self.desktop._chooser('a "folder" \\ for it')
            self.assertEqual(command[0], "osascript")
            self.assertEqual(command[-1], "POSIX path of (choose folder with prompt \"a 'folder'   for it\")")
            self.assertTrue(self.desktop.can_choose())
            self.assertEqual(self.desktop.manager(), "Finder")
        first, second = self.on("linux", ["kdialog", "zenity"])
        with first, second:
            self.assertEqual(self.desktop._chooser("Here")[:3], ["zenity", "--file-selection", "--directory"])
        first, second = self.on("linux", ["kdialog"])
        with first, second:
            self.assertEqual(self.desktop._chooser("Here")[0], "kdialog")
        for platform in ("linux", "win32", "darwin"):
            first, second = self.on(platform)
            with first, second:
                self.assertFalse(self.desktop.can_choose(), platform)
                with self.assertRaisesRegex(self.desktop.DesktopError, "type the folder's path"):
                    self.desktop.choose_folder("Here")

    def test_a_folder_chosen_a_dialog_closed_and_one_that_cannot_open(self):
        first, second = self.on("darwin", ["osascript"])
        ran = mock.Mock(returncode=0, stdout="/somewhere/picked/\n", stderr="")
        with first, second, mock.patch.object(self.desktop.subprocess, "run", return_value=ran) as run:
            self.assertEqual(self.desktop.choose_folder("Here"), Path("/somewhere/picked"))
            (command,), how = run.call_args
            self.assertIsInstance(command, list)
            self.assertNotIn("shell", how)
            self.assertEqual(how["timeout"], self.desktop.PATIENCE)
            ran.returncode, ran.stdout = 1, ""                                                 # cancelled
            self.assertIsNone(self.desktop.choose_folder("Here"))
            run.side_effect = subprocess.TimeoutExpired("osascript", 1)
            self.assertIsNone(self.desktop.choose_folder("Here"))
            run.side_effect = OSError(2, "No such file or directory")
            with self.assertRaisesRegex(self.desktop.DesktopError, "could not be opened"):
                self.desktop.choose_folder("Here")

    def test_a_file_or_a_folder_is_shown_in_the_file_manager(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, ignore_errors=True)
        file = write_bytes(folder / "one.jpg", 3)
        for platform, programs, of_file, of_folder in (
                ("darwin", [], ["open", "-R", str(file)], ["open", str(folder)]),
                ("win32", [], ["explorer", f"/select,{file}"], ["explorer", str(folder)]),
                ("linux", ["xdg-open"], ["/usr/bin/xdg-open", str(folder)], ["/usr/bin/xdg-open", str(folder)])):
            first, second = self.on(platform, programs)
            with first, second, mock.patch.object(self.desktop.subprocess, "Popen") as opened:
                self.desktop.reveal(file)
                self.desktop.reveal(folder)
                self.assertEqual([call.args[0] for call in opened.call_args_list], [of_file, of_folder], platform)
        first, second = self.on("linux")
        with first, second, self.assertRaisesRegex(self.desktop.DesktopError, "no file manager"):
            self.desktop.reveal(folder)
        first, second = self.on("darwin")
        with first, second, mock.patch.object(self.desktop.subprocess, "Popen", side_effect=OSError(2, "nothing")), \
                self.assertRaisesRegex(self.desktop.DesktopError, "could not be opened"):
            self.desktop.reveal(folder)


class RecognitionTest(unittest.TestCase):
    """What the engine already finds, said as notes: one name for each person, persona:SLUG, everywhere."""

    def setUp(self):
        from constructive_media.notes import recognition

        self.r = recognition
        self.slugs = {"p-ada": "ada-example", "p-ben": "ben-example"}

    def check(self, made):
        for one in made:
            notes.check_note(one)
        return made

    def test_faces_named_suggested_grouped_and_refused(self):
        base = {"x": 0.1, "y": 0.2, "w": 0.2, "h": 0.3, "model": "faces@2", "created_at": "2026-01-02T09:00:00Z"}
        named = self.check(self.r.face_notes({**base, "id": "f-1", "persona_id": "p-ada",
                                              "named_at": "2026-01-03T09:00:00Z", "not_ids": ["p-ben"]},
                                             slugs=self.slugs, person="person:ada"))
        self.assertEqual([(one["by"], one["who"], one.get("sign")) for one in named],
                         [("person:ada", ["persona:ada-example"], None), ("person:ada", ["persona:ben-example"], -1)])
        self.assertEqual(named[0]["where"], {"box": [0.1, 0.2, 0.2, 0.3], "face": "face:f-1"})
        suggested = self.check(self.r.face_notes({**base, "id": "f-2", "suggested_id": "p-ben", "likeness": 0.72},
                                                 slugs=self.slugs))
        self.assertEqual((suggested[0]["by"], suggested[0]["who"], suggested[0]["sure"]),
                         ("model:faces@2", ["persona:ben-example"], 0.72))
        grouped = self.check(self.r.face_notes({**base, "id": "f-3", "group_no": 4}, slugs=self.slugs,
                                               group_key="0a1b2c3d-4e5f-6789-abcd-ef0123456789"))
        self.assertEqual(grouped[0]["who"], ["cluster:faces-0a1b2c3d4e5f"])
        self.assertEqual(self.r.face_notes({**base, "id": "f-4", "ignored": True}, slugs=self.slugs), [])

    def test_naming_a_face_group_replaces_the_cluster_in_the_view(self):
        base = {"x": 0.1, "y": 0.2, "w": 0.2, "h": 0.3, "model": "faces@2", "created_at": "2026-01-02T09:00:00Z"}
        log = self.r.face_notes({**base, "id": "f-3", "group_no": 4}, slugs=self.slugs, group_key="g")
        naming = notes.note("person:ada", "person", who=["persona:ada-example"], where=log[0]["where"],
                            value={"seen": True}, replaces=[log[0]["id"]])
        current = notes.view([notes.check_note(one) for one in log + [naming]])
        self.assertEqual([one.note.who for one in current.standing], [("persona:ada-example",)])
        self.assertEqual([(face, slug) for face, slug, _ in self.r.named_faces(current)], [("f-3", "ada-example")])

    def test_who_spoke_each_line(self):
        clusters = {"c-1": {"id": "c-1", "persona_id": "p-ada", "model": "voices@1", "cohesion": 0.8},
                    "c-2": {"id": "c-2", "persona_id": None, "model": "voices@1", "cohesion": 0.6}}
        segments = [{"start_s": 0, "end_s": 4, "cluster_id": "c-1"}, {"start_s": 4.2, "end_s": 9, "cluster_id": "c-1"},
                    {"start_s": 9, "end_s": 12, "cluster_id": "c-2"},
                    {"start_s": 12, "end_s": 15, "cluster_id": "c-2", "persona_id": "p-ben"}]
        made = self.check(self.r.speaker_notes(segments, clusters, slugs=self.slugs, person="person:ada"))
        self.assertEqual([(one["by"], one["who"][0], one["when"]) for one in made], [
            ("model:voices@1", "persona:ada-example", [0.0, 9.0]),
            ("model:voices@1", "cluster:voice-c2", [9.0, 12.0]),
            ("person:ada", "persona:ben-example", [12.0, 15.0])])

    def test_flags_become_fillers_poor_sound_and_things_to_avoid(self):
        flags = [{"kind": "filler", "start_s": 1, "end_s": 1.4, "detail": "um", "producer": "fillers@1", "severity": 0.9},
                 {"kind": "off_record", "start_s": 30, "end_s": 50, "producer": "offrecord", "severity": 1.0},
                 {"kind": "buried_audio", "start_s": 60, "end_s": 61, "producer": "audible", "action": "avoid",
                  "severity": 0.5},
                 {"kind": "truncated_end", "start_s": 70, "end_s": 80, "producer": "ends", "severity": 0.5},
                 {"kind": "profanity", "start_s": 90, "end_s": 91, "producer": "words", "accepted": False}]
        made = self.check(self.r.flag_notes(flags))
        self.assertEqual([(one["kind"], one["when"]) for one in made], [
            ("filler", [1.0, 1.4]), ("avoid", [30.0, 50.0]), ("quality", [60.0, 61.0]), ("avoid", [60.0, 61.0]),
            ("cut", [80.0, 80.0])])
        self.assertEqual(made[0]["value"], {"word": "um"})
        self.assertEqual((made[-1]["value"], made[-1]["sign"]), ({"at": "out"}, -1))

    def test_detections_are_summed_up_not_copied(self):
        rows = [{"class_name": "laptop", "track_id": 3, "model": "objects@1", "t_s": t, "confidence": c,
                 "cx": 0.5, "cy": 0.5, "w": 0.2, "h": 0.2} for t, c in ((1, 0.6), (2, 0.9), (3, 0.7), (10, 0.8))]
        made = self.check(self.r.object_notes(rows))
        self.assertEqual([(one["when"], one["value"]["label"], one["value"]["count"]) for one in made],
                         [([1.0, 3.0], "laptop", 1), ([10.0, 10.0], "laptop", 1)])
        self.assertEqual(made[0]["where"], {"box": [0.4, 0.4, 0.2, 0.2]})
        self.assertAlmostEqual(made[0]["sure"], 0.7333, places=3)

    def test_decisions_and_dates(self):
        shots = {"s-1": {"asset_id": "a", "start_s": 0, "end_s": 5}, "s-2": {"asset_id": "a", "start_s": 5, "end_s": 9}}
        made = self.r.decision_notes([{"kind": "shot_pref", "chosen_shot": "s-1", "rejected_shot": "s-2",
                                       "source_of": "human", "decided_at": "2026-01-02T09:00:00Z"}], shots)
        self.assertEqual([(one["sign"], one["sure"], one["when"]) for one in self.check(made["a"])],
                         [(1, 0.5, [0.0, 5.0]), (-1, 0.5, [5.0, 9.0])])
        said = self.r.date_note({"taken_source": "person", "taken_at": "1990-07-14T00:00:00", "taken_precision": "month"})
        self.assertEqual(self.check([said])[0]["value"], {"at": "1990-07", "from": "a person"})
        self.assertIsNone(self.r.date_note({"taken_source": "camera", "taken_at": "1990-07-14T00:00:00"}))
        self.assertEqual(self.r.photo_taken({"taken_source": "camera", "taken_at": "1990-07-14T10:00:00",
                                             "taken_precision": "time"}), {"at": "1990-07-14T10:00:00", "from": "camera"})


class RecognitionDatabaseTest(DatabaseTest):
    def test_one_files_people_and_flags_come_out_as_notes(self):
        from constructive_media.notes import recognition

        ada = self.query("INSERT INTO media.personas (slug, name) VALUES ('ada-notes-test', 'Ada Example') RETURNING id")[0][0]
        asset = self.query("INSERT INTO media.assets (medium, path, content_hash) VALUES "
                           "('video', 'clips/notes-test.mov', 'notes-test-hash') RETURNING id")[0][0]
        cluster = self.query("INSERT INTO media_video.speaker_clusters (asset_id, label, persona_id, method) "
                             "VALUES (%s, 'A', %s, 'voices') RETURNING id", (asset, ada))[0][0]
        self.query("INSERT INTO media_video.segments (asset_id, idx, start_s, end_s, text, cluster_id) "
                   "VALUES (%s, 0, 1.0, 4.0, 'hello there', %s) RETURNING id", (asset, cluster))
        self.query("INSERT INTO media_video.flags (id, asset_id, subject_id, kind, start_s, end_s, producer) "
                   "VALUES (gen_random_uuid(), %s, gen_random_uuid(), 'off_record', 10, 20, 'offrecord') RETURNING id",
                   (asset,))
        self.query("INSERT INTO media_image.photos (asset_id) VALUES (%s) RETURNING asset_id", (asset,))
        self.query("INSERT INTO media_image.faces (asset_id, idx, model, x, y, w, h, embedding, persona_id, named_at) "
                   "VALUES (%s, 0, 'faces@2', 0.1, 0.1, 0.2, 0.3, '{0.1}', %s, now()) RETURNING id", (asset, ada))
        grouped = self.query("INSERT INTO media_image.faces (asset_id, idx, model, x, y, w, h, embedding, group_no) "
                             "VALUES (%s, 1, 'faces@2', 0.5, 0.1, 0.2, 0.3, '{0.2}', 4) RETURNING id", (asset,))[0][0]
        made = recognition.export(asset, person="person:ada")
        for one in made["notes"]:
            notes.check_note(one)
        self.assertEqual(sorted((one["kind"], tuple(one.get("who", []))) for one in made["notes"]), [
            ("avoid", ()), ("person", (recognition.face_cluster(grouped),)), ("person", ("persona:ada-notes-test",)),
            ("speaker", ("persona:ada-notes-test",))])
        self.assertEqual(made["people"], {"persona:ada-notes-test": "Ada Example"})


class IndexTest(DatabaseTest):
    def test_notes_files_are_mirrored_into_the_database(self):
        from constructive_media.notes import index

        self.assertIsNone(index.ready())
        data = json.loads((FIXTURES / "valid" / "video.mov.media-notes.json").read_text())
        path = Path("clips/harbour-talk.mov.media-notes.json")
        written = index.mirror(notes.parse(data), path)
        self.assertEqual(written, len(data["notes"]))
        rows = self.query("SELECT kind, said_by, start_s, end_s, who, sign, path FROM media.notes "
                          "WHERE subject_hash = %s AND kind = 'speaker'", (data["subject"]["hash"],))
        self.assertEqual([list(row) for row in rows], [["speaker", "model:diarize@1", 19.4, 26.0, ["persona:ada-example"], None, str(path)]])
        again = index.mirror(notes.parse(data), Path("moved/harbour-talk.mov.media-notes.json"))
        self.assertEqual(again, written)
        count = self.query("SELECT count(*), min(path) FROM media.notes WHERE subject_hash = %s",
                           (data["subject"]["hash"],))
        self.assertEqual([list(row) for row in count], [[written, "moved/harbour-talk.mov.media-notes.json"]])
        people = self.query("SELECT count(*) FROM media.notes WHERE who @> ARRAY['persona:ben-example']")
        self.assertEqual([list(row) for row in people], [[1]])


if __name__ == "__main__":
    unittest.main()
