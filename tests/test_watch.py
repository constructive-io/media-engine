"""Watch: stills from cameras, the people in them followed, traced and asked after. Made-up data only."""

from __future__ import annotations

import importlib.util
import json
import stat
import tempfile
import unittest
from datetime import UTC, datetime, timedelta
from pathlib import Path

from constructive_media import watch
from constructive_media.watch import index, look, seen, sources, trace, tracks

from .support import DatabaseTest

HAVE = all(importlib.util.find_spec(name) for name in ("PIL", "numpy"))
needs_pictures = unittest.skipUnless(HAVE, "numpy and pillow are needed")
T0 = datetime(2030, 5, 1, 12, 0, 0, tzinfo=UTC)


def unit(*values):
    import numpy as np

    v = np.asarray(values, dtype=np.float32)
    return v / np.linalg.norm(v)


class WhenTest(unittest.TestCase):
    def test_times_ago_and_dates(self):
        self.assertEqual(watch.when("15m", now=T0), T0 - timedelta(minutes=15))
        self.assertEqual(watch.when("-2h", now=T0), T0 - timedelta(hours=2))
        self.assertEqual(watch.when("now", now=T0), T0)
        self.assertEqual(watch.when("2030-05-01T12:00:00+00:00"), T0)
        self.assertIsNotNone(watch.when("2030-05-01T12:00").tzinfo)
        with self.assertRaises(watch.WatchError):
            watch.when("teatime")


class PlateTest(unittest.TestCase):
    def test_what_reads_like_a_plate(self):
        self.assertEqual(look.plate_text("7abc 123"), "7ABC123")
        self.assertEqual(look.plate_text("AB-12-CD"), "AB12CD")
        self.assertIsNone(look.plate_text("STOP"))
        self.assertIsNone(look.plate_text("12345"))
        self.assertIsNone(look.plate_text("A1"))


@needs_pictures
class AppearanceTest(unittest.TestCase):
    def picture(self, top, bottom):
        from PIL import Image, ImageDraw

        image = Image.new("RGB", (200, 200), (90, 90, 90))
        draw = ImageDraw.Draw(image)
        draw.rectangle((80, 40, 120, 100), fill=top)
        draw.rectangle((80, 100, 120, 180), fill=bottom)
        return image

    def test_the_same_clothes_are_alike_and_others_are_not(self):
        import numpy as np
        from constructive_media.watch.appearance import Colors

        box = (0.4, 0.15, 0.2, 0.8)
        colours = Colors()
        red_blue, = colours.describe(self.picture((200, 30, 30), (30, 30, 200)), [box])
        again, = colours.describe(self.picture((210, 35, 30), (30, 35, 210)), [box])
        green, = colours.describe(self.picture((30, 200, 30), (240, 240, 240)), [box])
        self.assertEqual(red_blue.shape, (256,))
        self.assertAlmostEqual(float(np.linalg.norm(red_blue)), 1.0, places=5)
        self.assertGreater(float(red_blue @ again), 0.9)
        self.assertLess(float(red_blue @ green), 0.6)

    def test_a_box_is_padded_to_a_square_for_clip(self):
        from constructive_media.watch.appearance import square

        self.assertEqual(square(self.picture((1, 2, 3), (4, 5, 6)), (0.4, 0.2, 0.2, 0.7)).shape, (3, 224, 224))


@needs_pictures
class FollowingTest(unittest.TestCase):
    def test_a_walker_is_one_track_and_a_stranger_another(self):
        rows = []
        for n in range(5):
            moment = T0 + timedelta(seconds=n)
            rows.append((f"a{n}", "cam", "person", moment, (0.1 + 0.05 * n, 0.2, 0.1, 0.5), unit(1, 0, 0)))
            rows.append((f"b{n}", "cam", "person", moment, (0.8, 0.2, 0.1, 0.5), unit(0, 1, 0)))
        rows.append(("late", "cam", "person", T0 + timedelta(seconds=60), (0.3, 0.2, 0.1, 0.5), unit(1, 0, 0)))
        numbers, made = tracks.link(rows)
        self.assertEqual(len({numbers[f"a{n}"] for n in range(5)}), 1)
        self.assertNotEqual(numbers["a0"], numbers["b0"])
        self.assertNotEqual(numbers["late"], numbers["a4"])
        self.assertEqual(len(made), 3)

    def test_two_people_seen_at_once_on_one_camera_are_never_grouped(self):
        same = unit(1, 0, 0)
        groups = tracks.clusters([
            (1, "cam-a", T0, T0 + timedelta(seconds=10), same),
            (2, "cam-a", T0 + timedelta(seconds=5), T0 + timedelta(seconds=20), same),
            (3, "cam-b", T0 + timedelta(seconds=60), T0 + timedelta(seconds=70), same),
        ], 0.9)
        self.assertEqual(len(groups), 1)
        self.assertEqual(len(groups[0]), 2)
        self.assertIn(3, groups[0])


@needs_pictures
class TraceTest(unittest.TestCase):
    def track(self, number, camera, start_s, end_s, look):
        return trace.Track(number, camera, T0 + timedelta(seconds=start_s), T0 + timedelta(seconds=end_s), 3,
                           reid=look)

    def test_a_path_is_followed_through_the_cameras_that_connect(self):
        walker, stranger = unit(1, 0.1, 0), unit(0, 1, 0)
        topology = trace.Topology.from_dict({
            "links": [{"cameras": ["door", "lobby"], "least_s": 0, "most_s": 60},
                      {"cameras": ["lobby", "garage"], "least_s": 5, "most_s": 120}],
            "unlinked_most_s": 0,
        })
        start = self.track(1, "lobby", 100, 120, walker)
        others = [
            self.track(2, "door", 50, 80, walker),         # came in by the door
            self.track(3, "garage", 150, 200, walker),     # went down to the garage
            self.track(4, "garage", 130, 140, stranger),   # someone else
            self.track(5, "street", 210, 220, walker),     # not connected to the garage
            self.track(6, "door", 400, 410, walker),       # too late to have come from the garage
        ]
        steps = trace.path(start, others, topology)
        self.assertEqual([s.track.number for s in steps], [2, 1, 3])
        self.assertTrue(topology.reachable("garage", "lobby", 60))
        self.assertFalse(topology.reachable("garage", "street", 10))
        self.assertTrue(trace.Topology().reachable("garage", "street", 10))


class VisitsTest(unittest.TestCase):
    def test_sightings_close_in_time_are_one_visit(self):
        seen_ = [seen.Seen(T0 + timedelta(seconds=s), cam, s, f"{cam}-{s}.jpg", "person")
                 for cam, s in (("door", 0), ("door", 5), ("door", 400), ("lobby", 10))]
        visits = seen.visits(seen_)
        self.assertEqual([(v.camera, v.stills) for v in visits], [("door", 2), ("lobby", 1), ("door", 1)])


class FrigateTest(unittest.TestCase):
    def test_a_recorder_reached_through_a_command(self):
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, folder, True)
        program = folder / "fetch"
        # Answers a list of recordings, or a made-up clip, by the address it is given.
        program.write_text("#!/bin/sh\ncase \"$1\" in\n"
                           "  *recordings*) printf '[{\"start_time\": 1904212800, \"end_time\": 1904212810, \"motion\": 9},"
                           "{\"start_time\": 1904212790, \"end_time\": 1904212800, \"motion\": 1}]' ;;\n"
                           "  *clip.mp4) head -c 4096 /dev/zero ;;\nesac\n")
        program.chmod(program.stat().st_mode | stat.S_IEXEC)
        camera = watch.Camera(None, "door", source="frigate", source_name="front", meta={"via": [str(program)]})
        recorder = sources.source(camera)
        segments = recorder.segments(camera, T0, T0 + timedelta(minutes=1))
        self.assertEqual([s.motion for s in segments], [1, 9])
        self.assertEqual([s.motion for s in sources.busiest(segments, 1)], [9])
        clip = recorder.clip(camera, segments[0].start, segments[0].end, folder / "c.mp4")
        self.assertEqual(clip.stat().st_size, 4096)
        self.assertFalse(sources.Frigate({"via": ["curl", "-s"]}).quote)
        self.assertTrue(sources.Frigate({"via": ["ssh", "host", "curl"]}).quote)

    def test_a_camera_handed_over_as_files_has_nothing_to_fetch(self):
        with self.assertRaises(watch.WatchError):
            sources.source(watch.Camera(None, "door"))


class IndexTest(unittest.TestCase):
    def test_stills_are_spread_across_an_event(self):
        start = datetime(2026, 1, 2, 3, 4, 0, tzinfo=UTC)
        spread = index.moments(start, start + timedelta(seconds=10), 2.0, 30)
        self.assertEqual(len(spread), 6)
        self.assertEqual(spread[-1], start + timedelta(seconds=10))
        self.assertEqual(len(index.moments(start, start + timedelta(minutes=30), 2.0, 30)), 30)
        self.assertEqual(index.moments(start, start, 2.0, 30), [start])

    def test_stretches_close_together_on_one_camera_are_one_clip(self):
        start = datetime(2026, 1, 2, 3, 4, 0, tzinfo=UTC)
        def later(**amount):
            return start + timedelta(**amount)

        stretches = index.merged([
            index.Stretch("a", start, later(seconds=20), "stayed"),
            index.Stretch("a", later(seconds=25), later(seconds=30), "a face"),
            index.Stretch("b", later(seconds=25), later(seconds=30), "a face"),
            index.Stretch("a", later(minutes=5), later(minutes=6), "stayed"),
        ])
        self.assertEqual([(s.camera, s.why) for s in stretches],
                         [("a", "stayed; a face"), ("b", "a face"), ("a", "stayed")])
        self.assertEqual(stretches[0].end, later(seconds=30))

    def test_a_recorders_person_events_are_read_in_order(self):
        rows = [{"id": "2", "label": "person", "start_time": 200.5, "end_time": 210.0, "top_score": 0.8},
                {"id": "1", "label": "person", "start_time": 100.0, "end_time": None, "has_snapshot": True}]
        frigate = sources.Frigate({"url": "http://recorder"})
        asked = []
        frigate.get = lambda path: asked.append(path) or json.dumps(rows).encode()
        camera = watch.Camera(1, "door", "Door", "frigate", "front")
        events = frigate.events(camera, datetime.fromtimestamp(0, UTC), datetime.fromtimestamp(1000, UTC))
        self.assertEqual([e.id for e in events], ["1", "2"])
        self.assertEqual(events[0].end, events[0].start)
        self.assertTrue(events[0].snapshot)
        self.assertIn("cameras=front&labels=person&after=0&before=1000", asked[0])


class Detected:
    def __init__(self, label, confidence, cx, cy, w, h):
        self.label, self.confidence, self.cx, self.cy, self.w, self.h = label, confidence, cx, cy, w, h


class Walker:
    """A detector that sees one person walking left to right, and a parked car."""

    name, model = "walker", "walker-1"

    def detect(self, images, confidence=0.35):
        found = []
        for path in images:
            n = int(Path(path).stem.split("T")[1][4:6])  # the seconds of the still's moment
            found.append([Detected("person", 0.9, 0.2 + 0.02 * n, 0.5, 0.1, 0.4),
                          Detected("car", 0.8, 0.8, 0.8, 0.2, 0.2)])
        return found


class Same:
    name, model, size = "same", "same-1", 512

    def describe(self, image, boxes):
        return [unit(*([1.0] + [0.0] * 511)) for _ in boxes]


@needs_pictures
class WatchStoreTest(DatabaseTest):
    def setUp(self):
        super().setUp()
        rows = self.query("SELECT 1 FROM pg_namespace WHERE nspname = 'media_watch'")
        if not rows:
            self.skipTest("media-watch is not deployed in the test database")
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(__import__("shutil").rmtree, self.folder, True)

    def stills(self, camera, start, count):
        from constructive_media.watch import frames
        from PIL import Image

        for n in range(count):
            moment = start + timedelta(seconds=n)
            path = self.folder / frames.still_name(camera, moment)
            path.parent.mkdir(parents=True, exist_ok=True)
            Image.new("RGB", (64, 48), (n * 20 % 255, 80, 120)).save(path)
            frames.register(path, camera, moment)

    def test_stills_looked_at_followed_traced_and_asked_after(self):
        from constructive_media.watch.appearance import Colors

        door = watch.keep_camera("door-test", name="Door")
        hall = watch.keep_camera("hall-test", name="Hall")
        self.stills(door, T0, 5)
        self.stills(hall, T0 + timedelta(seconds=30), 5)
        done = look.look([door.id, hall.id], detector=Walker(), describer=Colors(), reid=Same(),
                         plates=False, faces=False)
        self.assertEqual((done.stills, done.people, done.vehicles), (10, 10, 10))
        self.assertGreaterEqual(tracks.follow(), 4)
        [[number]] = self.query("""SELECT DISTINCT s.track_no FROM media_watch.sightings s
                                     JOIN media_watch.frames f ON f.asset_id = s.asset_id
                                    WHERE f.camera_id = %s AND s.kind = 'person'""", (door.id,))
        steps = trace.trace(f"track:{number}", topology=trace.Topology.from_dict(
            {"links": [{"cameras": ["door-test", "hall-test"], "least_s": 0, "most_s": 60}]}))
        self.assertEqual([s.track.camera for s in steps], ["door-test", "hall-test"])
        self.assertEqual(seen.name(f"track:{number}", "Visitor Test", new=True), 5)
        visits = seen.visits(seen.sightings_of("Visitor Test"))
        self.assertEqual([(v.camera, v.stills) for v in visits], [("door-test", 5)])
        entries = seen.timeline([door, hall], T0 - timedelta(minutes=1), T0 + timedelta(minutes=5))
        self.assertEqual(sorted({e.kind for e in entries}), ["person", "vehicle"])
        exported, manifest = seen.export([door], T0, T0 + timedelta(seconds=10), self.folder / "out", clips=False)
        self.assertEqual(len([f for f in manifest["files"] if f["path"].startswith("stills/")]), 5)
        self.assertTrue(all(len(f["sha256"]) == 64 for f in manifest["files"]))
        self.assertTrue((exported / "manifest.json").exists())


if __name__ == "__main__":
    unittest.main()
