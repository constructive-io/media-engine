"""Notes wired into the engine: a short's notes written as it is made, what the review page says carried back to the
footage, and what a recording's notes say to the next cut made from it (docs/MEDIA-NOTES.md).

The people, recordings and takes are made up. Renders are a few seconds of a generated recording.
"""

import json
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from constructive_media import notes
from constructive_media.notes import clocks, store
from constructive_media.shorts import noted, review, steer

from .support import HAVE_FFMPEG, HAVE_NUMPY, DatabaseTest

try:
    import PIL  # noqa: F401
    HAVE_PIL = True
except ImportError:
    HAVE_PIL = False


def source(folder, name="talk.mp4", size=4096):
    """A file standing for a recording: its bytes are all that is read of it here."""
    path = Path(folder) / name
    path.write_bytes(name.encode() + bytes((n * 7 + len(name)) % 256 for n in range(size)))
    return path


def short_with_origin(folder, recording, spans, *, name="cut.small.mp4", lines=None, cast=None, framing=None,
                      frame=None):
    """A short's small copy with notes saying it was made from `recording`: `spans` (src, out) pairs."""
    small = Path(folder) / name
    small.write_bytes(f"a short, made up: {small}".encode() * 64)
    trace = noted.Trace()
    for src, out in spans:
        trace.add(recording, "picture", out, src, frame or [])
        trace.add(recording, "sound", out, src)
    recipe = {"lines": lines or [], "cast": cast or {}, "framing": framing or []}
    made_from = noted.origin(trace, script=Path(folder) / "cut.conv", recipe=recipe)
    noted.write(small, made_from, seconds=max(out[1] for _, out in spans))
    return small


class Joined(unittest.TestCase):
    def test_stretches_of_a_source_a_few_seconds_apart_are_carried_back_as_one(self):
        made = {"spans": [{"src": [10, 14], "out": [0, 4]}, {"src": [15.5, 18], "out": [4, 6.5]},
                          {"src": [40, 42], "out": [6.5, 8.5]}]}
        self.assertEqual(clocks.out_to_src(None, made), [(10.0, 18.0), (40.0, 42.0)])
        self.assertEqual(clocks.out_to_src((3.0, 5.0), made), [(13.0, 16.5)])


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class Rendered(unittest.TestCase):
    def setUp(self):
        from .test_shorts_edit import make_room

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        make_room(self.root / "talk.mp4")

    def render(self, body):
        from constructive_media.shorts import edit

        from .test_shorts_edit import write

        return edit.render(write(self.root, body), self.root / "short.mp4", recipe={"seed": 7})

    def test_a_short_says_what_it_was_made_from_stretch_by_stretch_and_where_its_frame_was(self):
        told = self.render("[output 1:1 size:360x360]\n[captions off]\n[frame centre]\n"
                           "A[start:1, end:3, zoom:1->2]: one two three\n[cut]\n"
                           "B[start:6, end:9, zoom:2, offset:-1/0->1/0, ease:linear]: four five six\n")
        made = store.read(told["notes_file"])
        self.assertEqual(Path(told["notes_file"]).name, "short.mp4.media-notes.json")
        self.assertEqual(made.hash, store.identify(self.root / "short.mp4"))
        self.assertEqual(made.subject["seconds"], 5.0)
        origin = made.origin
        self.assertEqual(origin["made_by"], "media shorts render")
        self.assertEqual(origin["recipe"]["seed"], 7)
        self.assertEqual(origin["recipe"]["cast"], {"A": "persona:a", "B": "persona:b"})
        picture = next(s for s in origin["from"] if s["role"] == "picture")
        self.assertEqual(picture["hash"], store.identify(self.root / "talk.mp4"))
        self.assertEqual(picture["spans"], [{"src": [1.0, 3.0], "out": [0.0, 2.0]}, {"src": [6.0, 9.0], "out": [2.0, 5.0]}])
        # The frame read as the picture is made: zoom 1, a square as tall as the 640x360 room, in its middle ...
        first = clocks.frame_at(picture, 0.0)
        self.assertAlmostEqual(first[2], 360 / 640, places=3)
        self.assertAlmostEqual(first[0] + first[2] / 2, 0.5, places=3)
        # ... then zoom 2 panned from the left of the room to its right.
        self.assertAlmostEqual(clocks.frame_at(picture, 2.0)[0], 0.0, places=3)
        self.assertAlmostEqual(sum(clocks.frame_at(picture, 5.0)[0::2]), 1.0, places=3)
        self.assertIn("sound", [s["role"] for s in origin["from"]])

    def test_made_again_the_old_notes_go_to_the_store_and_the_new_names_them(self):
        first = self.render("[output 1:1 size:240x240]\n[captions off]\n[frame centre]\nA[start:1, end:2]: one\n")
        notes.add(first["output"], store.note("person:ada-example", "verdict", value={"value": "keep"}), flow=False)
        old = store.identify(first["output"])
        again = self.render("[output 1:1 size:240x240]\n[captions off]\n[frame centre]\nA[start:2, end:3]: two\n")
        made = store.read(again["notes_file"])
        self.assertEqual(made.notes, ())
        self.assertIn({"hash": old, "name": "short.mp4", "role": "previous"},
                      [{k: s[k] for k in ("hash", "name", "role")} for s in made.origin["from"] if "hash" in s])
        kept = store.read(store.paths.in_store(old))
        self.assertEqual([n.kind for n in kept.notes], ["verdict"])

    def test_a_small_copy_has_the_same_origin(self):
        from constructive_media.shorts import edit

        told = self.render("[output 1:1 size:240x240]\n[captions off]\n[frame centre]\nA[start:1, end:2]: one\n")
        small = edit.preview(told["output"], width=120)
        copied = store.read(store.paths.beside(small))
        self.assertEqual(copied.origin["from"], store.read(told["notes_file"]).origin["from"])
        self.assertEqual(copied.origin["recipe"]["copy_of"], "short.mp4")


class Reviewed(unittest.TestCase):
    """The page's answers and corrections, as notes on the cut and on the footage."""

    def setUp(self):
        from .test_shorts_review import job, make_run

        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.run = make_run(root, [job("c00001", "talk", 40), job("c00002", "talk", 80)])
        self.talk = source(root, "talk.mp4")
        for ident in ("c00001", "c00002"):
            small = self.run / "cuts" / ident / f"{ident}-cut.small.mp4"
            small.unlink()
            short_with_origin(small.parent, self.talk, [((100.0, 103.0), (0.0, 3.0)), ((104.5, 107.0), (3.0, 5.5))],
                              name=small.name, cast={"ADA": "persona:ada", "GRACE": "persona:grace"},
                              lines=[{"line": 7, "who": "ADA", "out": [0.0, 3.0]},
                                     {"line": 9, "who": "GRACE", "out": [3.0, 5.5]}],
                              framing=[{"out": [0.0, 5.5], "follow": "ADA"}])
        self.served = review.Review(self.run, port=0, seed=1).start()
        self.addCleanup(self.served.stop)

    def post(self, path, body):
        request = urllib.request.Request(f"http://127.0.0.1:{self.served.port}{path}", data=json.dumps(body).encode(),
                                         headers={"Content-Type": "application/json", "X-Token": self.served.token})
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, json.loads(response.read())
        except urllib.error.HTTPError as error:
            return error.code, json.loads(error.read())

    def footage(self):
        return notes.gather(self.talk).notes

    def test_a_kill_is_a_verdict_on_the_cut_and_weighs_its_footage_down(self):
        status, told = self.post("/api/verdict", {"cut": "c00002", "verdict": "kill", "reason": "dull"})
        self.assertEqual((status, told.get("copies")), (200, 1), told)
        cut = notes.gather(self.run / "cuts" / "c00002" / "c00002-cut.small.mp4").notes
        self.assertEqual([(n.kind, n.value["value"]) for n in cut], [("verdict", "kill")])
        carried = [n for n in self.footage() if n.kind == "moment"]
        self.assertEqual([(n.when, n.sign, n.value["verdict"]) for n in carried], [((100.0, 107.0), -1, "kill")])
        self.assertEqual(review.verdicts(self.run)[-1]["verdict"], "kill")

    def test_the_wrong_person_framed_frames_who_was_talking_next_time(self):
        status, told = self.post("/api/correction", {"cut": "c00002", "what": "frame", "t": 4.0})
        self.assertEqual(status, 200, told)
        cut = notes.gather(self.run / "cuts" / "c00002" / "c00002-cut.small.mp4").notes
        self.assertEqual(cut[-1].value, {"what": "frame", "was": "follow:persona:ada",
                                         "should": "follow:persona:grace"})
        self.assertEqual(cut[-1].when, (3.0, 5.5))
        looks = sorted((n.sign, n.who, n.when) for n in self.footage() if n.kind == "look")
        self.assertEqual(looks, [(-1, ("persona:ada",), (104.5, 107.0)), (1, ("persona:grace",), (104.5, 107.0))])
        self.assertEqual(review.verdicts(self.run)[-1]["type"], "correction")

    def test_start_later_end_earlier_bad_sound_and_a_place_in_the_picture(self):
        for body in ({"what": "start", "t": 1.0}, {"what": "end", "t": 5.0}, {"what": "sound", "t": 0.5},
                     {"what": "look", "t": 2.0, "point": [0.25, 0.5]}):
            status, told = self.post("/api/correction", {"cut": "c00001", **body})
            self.assertEqual(status, 200, (body, told))
        kinds = sorted(n.kind for n in self.footage())
        self.assertEqual(kinds, ["cut", "cut", "cut", "cut", "look", "quality"])
        hints = sorted((n.value["at"], n.sign, n.when[0]) for n in self.footage() if n.kind == "cut")
        self.assertEqual(hints, [("in", -1, 100.0), ("in", 1, 101.0), ("out", -1, 107.0), ("out", 1, 106.5)])
        self.assertEqual(self.post("/api/correction", {"cut": "c00001", "what": "nonsense"})[0], 400)

    def test_a_correction_is_listed_and_taken_back_from_the_cut_and_from_its_footage(self):
        status, told = self.post("/api/correction", {"cut": "c00001", "what": "look", "t": 2.0, "point": [0.25, 0.5]})
        self.assertEqual(status, 200, told)
        self.assertEqual([(c["id"], c["what"], c["said"], c["t"], c["point"]) for c in told["corrections"]],
                         [(told["id"], "look", "look here", 2.0, [0.25, 0.5])])
        status, more = self.post("/api/correction", {"cut": "c00001", "what": "frame", "t": 4.0,
                                                     "should": "persona:grace"})
        self.assertEqual((status, [c["should"] for c in more["corrections"]]), (200, [None, "persona:grace"]), more)
        self.assertEqual([n.kind for n in self.footage() if n.kind == "look"], ["look"] * 3)
        with urllib.request.urlopen(f"http://127.0.0.1:{self.served.port}/api/review", timeout=10) as response:
            shown = {item["id"]: item for item in json.loads(response.read())["items"]}
        self.assertEqual([c["id"] for c in shown["c00001"]["corrections"]], [told["id"], more["id"]])
        self.assertEqual((shown["c00002"]["corrections"], shown["c00001"]["people"]),
                         ([], ["persona:ada", "persona:grace"]))
        # Taken back: withdrawn on the cut, the copy on the footage with it, and no longer listed.
        status, back = self.post("/api/withdraw", {"cut": "c00001", "id": told["id"]})
        self.assertEqual((status, [c["id"] for c in back["corrections"]], back["said"]),
                         (200, [more["id"]], "look here"), back)
        cut = notes.view(notes.gather(self.run / "cuts" / "c00001" / "c00001-cut.small.mp4").notes).notes()
        self.assertEqual([n.id for n in cut], [more["id"]])
        self.assertEqual(len([n for n in notes.view(self.footage()).notes() if n.kind == "look"]), 2)
        self.assertEqual([line["type"] for line in review.verdicts(self.run)],
                         ["correction", "correction", "withdrawn"])
        # Only what stands on that cut can be: not twice, not another cut's, not a note from elsewhere.
        for body in ({"cut": "c00001", "id": told["id"]}, {"cut": "c00002", "id": more["id"]},
                     {"cut": "c00001", "id": "01ARZ3NDEKTSV4RRFFQ69G5FAV"}, {"cut": "c99999", "id": more["id"]},
                     {"cut": "c00001"}):
            self.assertEqual(self.post("/api/withdraw", body)[0], 400, body)
        self.assertEqual(review.report(self.run)["judged"], 0)

    def test_a_pair_says_which_is_better_on_both_and_on_their_footage(self):
        status, told = self.post("/api/verdict", {"pair": ["c00001", "c00002"], "chose": "b"})
        self.assertEqual((status, told.get("copies")), (200, 2), told)
        moments = [n for n in self.footage() if n.kind == "moment"]
        self.assertEqual(sorted((n.sign, n.sure) for n in moments), [(-1, 0.5), (1, 0.5)])


class FakeRecording:
    def __init__(self, label, file, *, offset=0.0, picture=False, sound=False, role="camera"):
        self.label, self.file, self.offset = label, Path(file), offset
        self.picture, self.sound, self.role, self.seconds = picture, sound, role, 1000.0
        self.here, self.wearer = True, ()

    @property
    def shown(self):
        return self.label

    @property
    def microphone(self):
        return self.sound and self.role in ("lav", "board")

    def covers(self, start, end):
        return self.offset <= start and end <= self.offset + self.seconds


class FakeTake:
    def __init__(self, recordings):
        self.name, self.recordings = "panel", recordings

    @property
    def cameras(self):
        return [r for r in self.recordings if r.picture]

    @property
    def microphones(self):
        return [r for r in self.recordings if r.microphone]

    def find(self, named):
        for recording in self.recordings:
            if named in (recording.label, recording.file.name):
                return recording
        raise KeyError(named)


SCRIPT = """# a short
@characters
ADA: { persona: ada-example }
BEN: { persona: ben-example }
---
[source talk.mp4]
[output 9:16 size:1080x1920]
[frame follow:faces]
ADA[start:1:40.00, end:1:43.00]: One.
BEN[start:1:43.20, end:1:46.00]: Two.
ADA[start:1:46.50, end:1:50.00]: Three.
[cut]
BEN[start:2:10.00, end:2:14.00]: Four.
"""


class Steered(unittest.TestCase):
    """What a recording's notes say to the next cut of it."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.talk = source(self.root, "talk.mp4")

    def say(self, recording, kind, **fields):
        store.append(store.paths.beside(recording), [store.note(fields.pop("by", "person:ada-example"), kind, **fields)],
                     create=lambda: store.new_file(store.subject_for(recording)))

    def test_never_used_what_is_avoided_nor_someone_not_to_be_shown(self):
        self.say(self.talk, "avoid", when=[200.0, 230.0], value={"reason": "off-record"})
        self.say(self.talk, "permission", who=["persona:ben-example"], value={"ok": False, "for": "public"})
        self.say(self.talk, "speaker", who=["persona:ben-example"], when=[300.0, 320.0])
        self.say(self.talk, "private", when=[400.0, 410.0], value={"level": "house"})
        kept = steer.for_file(self.talk).avoided()
        self.assertEqual(sorted((k["start"], k["end"]) for k in kept), [(200.0, 230.0), (300.0, 320.0)])

    def test_a_kept_stretch_is_liked_and_a_killed_one_weighed_down(self):
        self.say(self.talk, "moment", when=[100.0, 110.0], value={"label": "cut", "verdict": "keep"}, sign=1)
        self.say(self.talk, "moment", when=[200.0, 210.0], value={"label": "cut", "verdict": "kill"}, sign=-1)
        self.say(self.talk, "moment", when=[300.0, 310.0], value={"label": "laugh"}, by="model:laughs@1")
        noted_ = steer.for_file(self.talk)
        self.assertEqual(noted_.favour([(100.0, 110.0)])[0], steer.FAVOUR)
        self.assertEqual(noted_.favour([(200.0, 210.0)])[0], -steer.FAVOUR)
        self.assertEqual(noted_.favour([(300.0, 310.0)])[0], steer.FAVOUR * 0.5)     # a model, half as sure
        self.assertEqual(noted_.favour([(500.0, 510.0)])[0], 0.0)
        self.assertEqual(noted_.factor(200.0, 210.0), steer.DRAWN_LEAST)
        self.assertEqual(noted_.used, {})                       # weighing is not steering until a pick is made
        noted_.picked([(195.0, 215.0)])
        self.assertEqual(len(noted_.used), 1)

    def test_a_stretch_is_weighed_by_its_stars(self):
        self.say(self.talk, "rating", when=[100.0, 110.0], value={"stars": 5})
        self.say(self.talk, "rating", when=[200.0, 210.0], value={"stars": 1})
        self.say(self.talk, "rating", when=[300.0, 310.0], value={"stars": 4})
        self.say(self.talk, "rating", when=[400.0, 410.0], value={"stars": 3})
        noted_ = steer.for_file(self.talk)
        self.assertEqual(noted_.favour([(100.0, 110.0)])[0], steer.FAVOUR)
        self.assertEqual(noted_.favour([(200.0, 210.0)])[0], -steer.FAVOUR)
        self.assertEqual(noted_.favour([(300.0, 310.0)])[0], steer.FAVOUR * 0.5)
        self.assertEqual(noted_.favour([(400.0, 410.0)]), (0.0, []))                # three stars says nothing
        self.assertEqual(noted_.factor(200.0, 210.0), steer.DRAWN_LEAST)
        self.assertIn("rating 5 stars", noted_.picked([(100.0, 110.0)])[0])

    def test_counting_picks_what_people_liked(self):
        from constructive_media.shorts import pick

        lines = [{"who": "A", "start": float(10 * k), "end": float(10 * k + 9), "text": f"Line number {k} is said here."}
                 for k in range(12)]
        plain = pick(lines, 1, shortest=25, longest=35)[0]
        self.say(self.talk, "moment", when=[80.0, 115.0], value={"label": "cut", "verdict": "keep"}, sign=1)
        liked = pick(lines, 1, shortest=25, longest=35, favour=steer.for_file(self.talk).favour)[0]
        self.assertNotEqual((plain["start"], plain["end"]), (liked["start"], liked["end"]))
        self.assertGreaterEqual(liked["start"], 80.0)
        self.assertTrue(any(w.startswith("notes +") for w in liked["why"]))

    def test_a_script_is_moved_framed_and_given_its_speakers_as_the_notes_say(self):
        script = self.root / "short.conv"
        script.write_text(SCRIPT, encoding="utf-8")
        self.say(self.talk, "cut", when=[99.0, 99.0], value={"at": "in"}, sign=1)            # a moment more room
        self.say(self.talk, "look", when=[106.0, 110.0], who=["persona:ben-example"], sign=1)
        self.say(self.talk, "speaker", when=[130.0, 134.0], who=["persona:cy-example"])
        noted_ = steer.for_file(self.talk)
        done = noted_.apply(script)
        text = script.read_text(encoding="utf-8")
        self.assertIn("ADA[start:1:39.00, end:1:43.00]: One.", text)
        self.assertIn("ADA[start:1:46.50, end:1:50.00, follow:BEN]: Three.", text)
        self.assertIn("CY_EXAMPLE: { persona: cy-example }", text)
        self.assertIn("CY_EXAMPLE[start:2:10.00, end:2:14.00]: Four.", text)
        self.assertEqual(len([line for line in text.splitlines() if line.startswith("# notes: ")]), 3)
        self.assertEqual(len(done), 3)
        from constructive_media.shorts.edit import plan

        made = plan(script, video=self.talk, words=False)
        self.assertEqual([c["who"] for c in made["clips"]], ["ADA", "BEN", "ADA", "CY_EXAMPLE"])

    def test_a_start_later_moves_a_short_to_the_line_nearest_it(self):
        script = self.root / "short.conv"
        script.write_text(SCRIPT, encoding="utf-8")
        self.say(self.talk, "cut", when=[103.0, 103.0], value={"at": "in"}, sign=1)
        self.say(self.talk, "cut", when=[100.0, 100.0], value={"at": "in"}, sign=-1)
        steer.for_file(self.talk).apply(script)
        text = script.read_text(encoding="utf-8")
        self.assertNotIn("One.", text)
        self.assertIn("BEN[start:1:43.20, end:1:46.00]: Two.", text)

    def test_in_a_take_a_camera_kept_out_and_a_microphone_that_sounds_bad_are_not_used(self):
        wide, tight = source(self.root, "wide.mov"), source(self.root, "tight.mov")
        lav_a, lav_b = source(self.root, "lav-a.wav"), source(self.root, "lav-b.wav")
        take = FakeTake([FakeRecording("WIDE", wide, picture=True), FakeRecording("TIGHT", tight, picture=True),
                         FakeRecording("LAV_A", lav_a, sound=True, role="lav", offset=-5.0),
                         FakeRecording("LAV_B", lav_b, sound=True, role="lav")])
        self.say(tight, "camera", when=[10.0, 20.0], value={"camera": store.identify(tight)}, sign=-1)
        self.say(lav_a, "quality", when=[15.0, 25.0], value={"aspect": "sound", "level": "bad"}, sign=-1)
        script = self.root / "take.conv"
        script.write_text("@characters\nADA: { persona: ada-example }\n---\n[source take:panel]\n"
                          "[output 9:16 size:1080x1920]\nADA[start:12, end:18, camera:TIGHT, sound:LAV_A]: Hello.\n"
                          "ADA[start:40, end:44, camera:TIGHT, sound:LAV_A]: Again.\n", encoding="utf-8")
        noted_ = steer.for_take(take)
        noted_.apply(script, shot=take)
        text = script.read_text(encoding="utf-8")
        self.assertIn("ADA[start:12, end:18, camera:WIDE, sound:LAV_B]: Hello.", text)    # lav A's 15-25 is take 10-20
        self.assertIn("ADA[start:40, end:44, camera:TIGHT, sound:LAV_A]: Again.", text)


class Backfilled(unittest.TestCase):
    def test_a_runs_cuts_made_before_are_given_notes_read_from_their_scripts(self):
        from .test_shorts_review import job, make_run

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source(root, "talk.mp4")
            (root / "run").mkdir()
            run = make_run(root / "run", [job("c00001", "talk", 40)])
            script = run / "cuts" / "c00001" / "c00001-cut.conv"
            script.write_text(script.read_text().replace("[source talk.mp4]", f"[source {root / 'talk.mp4'}]"))
            told = noted.for_run(run)
            self.assertEqual((told["written"], told["approximate"]), (1, 1))
            made = store.read(store.paths.beside(run / "cuts" / "c00001" / "c00001-cut.small.mp4"))
            self.assertIn("approximate", made.origin)
            picture = next(s for s in made.origin["from"] if s["role"] == "picture")
            self.assertEqual(picture["spans"], [{"src": [1.0, 4.0], "out": [0.0, 3.0]},
                                                {"src": [10.0, 12.5], "out": [3.0, 5.5]}])
            self.assertEqual(made.origin["recipe"]["cut"], "c00001")
            self.assertEqual(noted.for_run(run)["had"], 1)


class FacesAndNotice(DatabaseTest):
    """Faces named in photographs, and what the database knows of a recording, said in notes."""

    def setUp(self):
        super().setUp()
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.ada = self.query("INSERT INTO media.personas (slug, name) VALUES ('ada-wired-test', 'Ada Example') "
                              "RETURNING id")[0][0]
        self.ben = self.query("INSERT INTO media.personas (slug, name) VALUES ('ben-wired-test', 'Ben Example') "
                              "RETURNING id")[0][0]

    def asset(self, path, medium):
        found = store.identify(path)
        return self.query("INSERT INTO media.assets (medium, path, content_hash) VALUES (%s, %s, %s) RETURNING id",
                          (medium, str(path), found.split(":", 1)[1]))[0][0]

    def test_a_face_named_is_a_person_note_in_the_store_and_named_again_replaces_it(self):
        from constructive_media.faces import store as faces

        photo = source(self.root, "lake.jpg")
        asset = self.asset(photo, "image")
        self.query("INSERT INTO media_image.photos (asset_id) VALUES (%s) RETURNING asset_id", (asset,))
        face = self.query("INSERT INTO media_image.faces (asset_id, idx, model, x, y, w, h, embedding) "
                          "VALUES (%s, 0, 'faces@2', 0.1, 0.2, 0.2, 0.3, '{0.1}') RETURNING id", (asset,))[0][0]
        faces.name_faces([face], "ada-wired-test")
        self.assertFalse(store.paths.beside(photo).exists())          # a library's folders are left alone
        kept = store.paths.in_store(store.identify(photo))
        said = store.read(kept)
        self.assertEqual([(n.kind, n.who, n.where) for n in said.notes],
                         [("person", ("persona:ada-wired-test",), {"box": [0.1, 0.2, 0.2, 0.3], "face": f"face:{face}"})])
        self.assertEqual(said.people, {"persona:ada-wired-test": "Ada Example"})
        faces.name_faces([face], "ada-wired-test")                     # said again: nothing new
        self.assertEqual(len(store.read(kept).notes), 1)
        faces.name_faces([face], "ben-wired-test", beside=True)
        beside = store.read(store.paths.beside(photo))
        self.assertEqual([n.who for n in beside.notes], [("persona:ben-wired-test",)])
        faces.name_faces([face], "ada-wired-test")
        now = notes.gather(photo).view(kinds=["person"]).standing
        self.assertEqual([one.note.who for one in now], [("persona:ada-wired-test",)])

    def test_notice_says_what_the_database_knows_once(self):
        from constructive_media.notes import notice

        talk = source(self.root, "talk.mov")
        asset = self.asset(talk, "video")
        cluster = self.query("INSERT INTO media_video.speaker_clusters (asset_id, label, persona_id, method) "
                             "VALUES (%s, 'A', %s, 'voices') RETURNING id", (asset, self.ada))[0][0]
        self.query("INSERT INTO media_video.segments (asset_id, idx, start_s, end_s, text, cluster_id) "
                   "VALUES (%s, 0, 1.0, 4.0, 'hello there', %s) RETURNING id", (asset, cluster))
        self.query("INSERT INTO media_video.flags (id, asset_id, subject_id, kind, start_s, end_s, producer) "
                   "VALUES (gen_random_uuid(), %s, gen_random_uuid(), 'off_record', 10, 20, 'offrecord') "
                   "RETURNING id", (asset,))
        source(self.root, "stranger.mov")
        told = notice.notice(self.root)
        self.assertEqual((told.files, told.known, told.added), (2, 1, 2))
        self.assertEqual([Path(one).name for one in told.unknown], ["stranger.mov"])
        said = store.read(store.paths.beside(talk))
        self.assertEqual(sorted(n.kind for n in said.notes), ["avoid", "speaker"])
        self.assertEqual(notice.notice(self.root).added, 0)               # run again: nothing twice
        kept = steer.for_file(talk).avoided()
        self.assertEqual([(k["start"], k["end"]) for k in kept], [(10.0, 20.0)])


if __name__ == "__main__":
    unittest.main()
