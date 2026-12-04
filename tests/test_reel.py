"""Reels: grading footage for the moments that look good, finding a piece of music's beats, cutting the one to the
other, and the reel's script.

Every picture and sound is made up on the spot: checkerboards, flat colours, noise, ffmpeg's test pictures and a
click track. Faces are stand-ins, given as numbers.
"""

import importlib.util
import math
import tempfile
import unittest
from pathlib import Path

from constructive_media import ffmpeg
from constructive_media.reel import cut, script

from .support import HAVE_FFMPEG, HAVE_NUMPY

HAVE_PIL = importlib.util.find_spec("PIL") is not None
needs_pixels = unittest.skipUnless(HAVE_NUMPY and HAVE_PIL, "numpy and Pillow are needed")


def board(size=(180, 320), square=16, colours=((30, 30, 30), (220, 220, 220))):
    import numpy as np

    rows, cols = np.indices(size)
    picture = np.zeros((*size, 3), dtype=np.uint8)
    picture[((rows // square + cols // square) % 2) == 0] = colours[0]
    picture[((rows // square + cols // square) % 2) == 1] = colours[1]
    return picture


def sample(t, **changes):
    """One frame's measures, as `scouting.read` keeps them: a sharp, lit, still frame unless changed."""
    base = {"t": t, "bright": 110.0, "contrast": 50.0, "dark": 0.02, "clipped": 0.01, "sharp": 2.8, "colour": 40.0,
            "warm": 0.05, "neon": 0.0, "detail": 7.3, "columns": [0.5] * 24, "signature": None,
            "dx": 0.0, "dy": 0.0, "sure": 0.6, "change": 0.02}
    base.update(changes)
    return base


@needs_pixels
class Looking(unittest.TestCase):
    def test_a_blurred_picture_is_less_sharp(self):
        import numpy as np

        from constructive_media.reel import look

        sharp = board()
        soft = sharp.astype(np.float32)
        for _ in range(6):
            soft = (soft + np.roll(soft, 1, 0) + np.roll(soft, -1, 0) + np.roll(soft, 1, 1) + np.roll(soft, -1, 1)) / 5
        self.assertGreater(look.still(sharp).sharp, look.still(soft.astype(np.uint8)).sharp + 0.5)

    def test_dark_warm_and_neon_are_told_apart(self):
        import numpy as np

        from constructive_media.reel import look

        dark = look.still(np.full((90, 160, 3), 8, dtype=np.uint8))
        self.assertGreater(dark.dark, 0.99)
        self.assertLess(dark.detail, 1.0)
        warm = look.still(np.dstack([np.full((90, 160), v, dtype=np.uint8) for v in (230, 150, 60)]))
        self.assertGreater(warm.warm, 0.9)
        self.assertEqual(warm.neon, 0.0)
        neon = np.zeros((90, 160, 3), dtype=np.uint8)
        neon[30:60, 40:120] = (240, 40, 220)    # a magenta sign in the dark
        lit = look.still(neon)
        self.assertGreater(lit.neon, 0.1)
        self.assertGreater(lit.colour, warm.colour * 0 + 20)

    def test_a_slide_of_the_whole_picture_is_found(self):
        import numpy as np

        from constructive_media.reel import look

        rng = np.random.default_rng(3)
        scene = rng.integers(0, 255, (200, 340)).astype(np.float32)
        before, after = scene[10:190, 10:330], scene[13:193, 16:336]   # the camera moved 6 right and 3 down
        moved = look.step(before, after)
        self.assertAlmostEqual(abs(moved.dx) * 320, 6, delta=0.6)
        self.assertAlmostEqual(abs(moved.dy) * 180, 3, delta=0.6)
        self.assertGreater(moved.sure, 0.3)
        self.assertLess(moved.change, 0.05)
        lost = look.step(before, rng.integers(0, 255, (180, 320)).astype(np.float32))
        self.assertLess(lost.sure, look.LOST)

    def test_alike_pictures_have_alike_signatures(self):
        import numpy as np

        from constructive_media.reel import look, scouting

        a = look.still(board())
        b = look.still(np.clip(board().astype(int) + 10, 0, 255).astype(np.uint8))
        c = look.still(np.dstack([np.tile(np.linspace(0, 255, 320, dtype=np.uint8), (180, 1))] * 3))
        self.assertGreater(scouting.alike(a.signature, b.signature), 0.95)
        self.assertLess(scouting.alike(a.signature, c.signature), scouting.alike(a.signature, b.signature))

    def test_a_light_in_the_frame_a_tint_and_a_blank_picture_are_measured(self):
        import numpy as np

        from constructive_media.reel import look

        room = np.full((90, 160, 3), 40, dtype=np.uint8)
        room[40:46, 70:80] = 255                     # a spotlight's point in a dark room
        lit = look.still(room)
        self.assertGreater(lit.hot, 0.002)
        self.assertEqual(look.still(np.full((90, 160, 3), 40, dtype=np.uint8)).hot, 0.0)
        red = look.still(np.dstack([np.full((90, 160), v, dtype=np.uint8) for v in (200, 40, 40)]))
        blue = look.still(np.dstack([np.full((90, 160), v, dtype=np.uint8) for v in (40, 40, 200)]))
        self.assertGreater(red.rg, 100)
        self.assertLess(blue.yb, -100)
        # A flat, featureless frame (a back against the lens) is blank; a detailed one is not.
        self.assertEqual(look.still(np.full((90, 160, 3), 70, dtype=np.uint8)).blank, 1.0)
        self.assertLess(look.still(board(size=(90, 160), square=4)).blank, 0.1)

    def test_columns_show_where_the_interest_is(self):
        import numpy as np

        from constructive_media.reel import look

        picture = np.full((180, 320, 3), 90, dtype=np.uint8)
        picture[:, 240:] = board()[:, 240:]
        columns = look.still(picture).columns
        self.assertGreater(sum(columns[-6:]), 5 * sum(columns[:6]) + 0.01)


class Grading(unittest.TestCase):
    def grade(self, samples):
        from constructive_media.reel import scouting

        measured = scouting.measure(samples)
        return measured, scouting.grade(measured, {})

    def test_a_good_stretch_is_kept_and_says_what_it_shows(self):
        samples = [sample(k / 8, dx=0.01, warm=0.3, bright=120.0) for k in range(24)]
        for k in range(0, 24, 4):
            samples[k]["faces"] = [[0.4, 0.4, 0.2], [0.7, 0.4, 0.12]]
        measured, graded = self.grade(samples)
        self.assertEqual(graded["why_not"], [])
        self.assertIn("golden light", graded["shows"])
        self.assertIn("smooth move", graded["shows"])
        self.assertIn("2 faces", graded["shows"])
        self.assertEqual(measured["faces"], 2)
        self.assertGreater(graded["score"], 0.6)

    def test_bad_footage_is_left_out_with_why(self):
        shaking = [sample(k / 8, dx=0.06 * (-1) ** k) for k in range(24)]
        self.assertIn("shaking", self.grade(shaking)[1]["why_not"])
        whip = [sample(k / 8, dx=0.3, sure=0.02) for k in range(24)]
        self.assertIn("whip pan or lost picture", self.grade(whip)[1]["why_not"])
        dark = [sample(k / 8, bright=12.0, detail=3.0, sharp=1.0) for k in range(24)]
        why = self.grade(dark)[1]["why_not"]
        self.assertIn("too dark", why)
        self.assertIn("blurred", why)
        self.assertIn("nothing in it (a floor, a wall, a pocket)", why)
        neon = [sample(k / 8, bright=20.0, neon=0.2) for k in range(24)]
        self.assertNotIn("too dark", self.grade(neon)[1]["why_not"])

    def test_meant_motion_is_not_left_out(self):
        # A selfie: the background flies about, but one big face stays put in the frame.
        selfie = [sample(k / 8, dx=0.06 * (-1) ** k, sure=0.03 if k % 3 == 0 else 0.5) for k in range(24)]
        for k in range(0, 24, 4):
            selfie[k]["faces"] = [[0.5 + 0.02 * (-1) ** k, 0.4, 0.4]]
        measured, graded = self.grade(selfie)
        self.assertEqual(graded["why_not"], [])
        self.assertIn("moving with a face", graded["shows"])
        # A sustained turn one way, fast, followed throughout: a ride or a pan with someone.
        turn = [sample(k / 8, dx=0.12 + 0.03 * (-1) ** k) for k in range(24)]
        self.assertEqual(self.grade(turn)[1]["why_not"], [])
        # A held camera on something that moves so much it cannot be lined up: the picture's, not a whip pan.
        ride = [sample(k / 8, sure=0.02 if k % 2 else 0.4, change=0.1) for k in range(24)]
        self.assertNotIn("whip pan or lost picture", self.grade(ride)[1]["why_not"])
        # The same faceless jerking back and forth is still shaking.
        jerk = [sample(k / 8, dx=0.06 * (-1) ** k, sure=0.03 if k % 3 == 0 else 0.5) for k in range(24)]
        self.assertIn("shaking", self.grade(jerk)[1]["why_not"])

    def test_a_scene_with_no_one_in_it_can_still_be_a_subject(self):
        from constructive_media.reel import scouting

        lit = [sample(k / 8, neon=0.2, bright=60.0, colour=70.0, detail=7.6, sharp=3.2, hot=0.01) for k in range(24)]
        for k in range(0, 24, 4):
            lit[k]["faces"] = []
        against = {"sharp": [2.0, 2.5, 3.0], "colour": [20.0, 30.0, 40.0], "change": [0.01, 0.02, 0.03],
                   "detail": [6.0, 7.0, 7.5]}
        graded = scouting.grade(scouting.measure(lit), against)
        self.assertGreater(graded["grades"]["subject"], 0.6)
        self.assertIn("wide", graded["shows"])
        self.assertIn("a light in the frame", graded["shows"])

    def test_a_shot_gives_its_best_moments_without_overlap(self):
        from constructive_media.reel import scouting

        samples = [sample(k / 8) for k in range(8 * 30)]
        for k in range(8 * 4, 8 * 8):
            samples[k]["warm"] = 0.4
        for k in range(8 * 20, 8 * 24):
            samples[k].update(sharp=1.0)
        clip = {"file": "a.mp4", "size": [1920, 1080], "fps": 30.0, "cuts": [], "samples": samples}
        found = scouting.scored([clip])
        kept = [m for m in found if not m["why_not"]]
        left = [m for m in found if m["why_not"]]
        self.assertTrue(2 <= len(kept) <= 1 + 30 // scouting.MORE_EVERY)
        # Each moment is 1.5 to 5 s, in half-second steps, and no two overlap.
        for m in kept:
            self.assertTrue(scouting.SHORTEST - 1e-6 <= m["end"] - m["start"] <= scouting.LONGEST + 1e-6)
            self.assertAlmostEqual((m["end"] - m["start"]) / scouting.STEP, round((m["end"] - m["start"]) / scouting.STEP))
        self.assertTrue(all(a["end"] <= b["start"] or b["end"] <= a["start"] for a in kept for b in kept if a is not b))
        best = max(kept, key=lambda m: m["score"])
        self.assertTrue(2.5 <= best["start"] <= 4.0 and 7.5 <= best["end"] <= 8.5)
        # The blurred stretch is in no moment kept, and is given as one left out, with why.
        self.assertTrue(all(m["end"] <= 20.5 or m["start"] >= 23.5 for m in kept))
        self.assertTrue(any("blurred" in m["why_not"] and m["start"] <= 21 and m["end"] >= 23 for m in left))

    def test_a_moment_starts_once_a_whip_pan_has_settled(self):
        from constructive_media.reel import scouting

        samples = [sample(k / 8) for k in range(8 * 8)]
        for k in range(8 * 2, 8 * 3):
            samples[k].update(dx=0.3, sure=0.02)        # a whip pan from 2 to 3 s
        clip = {"file": "a.mp4", "size": [1920, 1080], "fps": 30.0, "cuts": [], "samples": samples}
        kept = [m for m in scouting.scored([clip]) if not m["why_not"]]
        whip_end = max(m["end"] for m in scouting.scored([clip]) if "whip pan or lost picture" in m["why_not"])
        for m in kept:
            self.assertTrue(m["end"] <= 2.0 or m["start"] >= whip_end + scouting.STEP)

    def test_camera_jerk_counts_against_a_shot_and_movement_in_a_still_frame_for_it(self):
        from constructive_media.reel import scouting

        against = {"change": [0.01, 0.02, 0.03, 0.04], "jerk": [0.0, 0.02, 0.05, 0.1]}
        # People moving through a still frame: the camera holds, the picture changes.
        through = [sample(k / 8, change=0.05) for k in range(12)]
        graded = scouting.grade(scouting.measure(through), against)
        self.assertIn("moving in a still frame", graded["shows"])
        # The same change in the picture with the camera jolting about: not counted as life in the picture.
        jolted = [sample(k / 8, change=0.05, dx=0.012 * (-1) ** k) for k in range(12)]
        measured = scouting.measure(jolted)
        self.assertGreater(measured["jerk"], 0.1)
        worse = scouting.grade(measured, against)
        self.assertLess(worse["grades"]["energy"], graded["grades"]["energy"])
        self.assertLess(worse["grades"]["motion"], graded["grades"]["motion"])

    def test_a_shot_is_graded_against_its_own_event(self):
        from constructive_media.reel import scouting

        stretch = scouting.measure([sample(k / 8, bright=50.0) for k in range(12)])
        dark_party = {"bright": [20.0, 30.0, 40.0, 45.0]}
        bright_beach = {"bright": [120.0, 140.0, 160.0, 180.0]}
        at_party = scouting.grade(stretch, dark_party)
        on_beach = scouting.grade(stretch, bright_beach)
        self.assertGreater(at_party["grades"]["look"], on_beach["grades"]["look"])
        self.assertNotIn("too dark", at_party["why_not"])
        # Far darker than its own event, with no light in it: too dark for it.
        self.assertIn("too dark", scouting.grade(scouting.measure([sample(k / 8, bright=40.0) for k in range(12)]),
                                                bright_beach)["why_not"])

    def test_light_changing_colour_while_the_camera_holds_counts(self):
        from constructive_media.reel import scouting

        against = {"recolour": [0.0, 1.0, 2.0, 5.0]}
        shifting = [sample(k / 8, rg=10.0 * k, yb=-5.0 * k) for k in range(12)]
        graded = scouting.grade(scouting.measure(shifting), against)
        self.assertIn("colour changing", graded["shows"])
        flat = scouting.grade(scouting.measure([sample(k / 8) for k in range(12)]), against)
        self.assertGreater(graded["grades"]["light"], flat["grades"]["light"])
        # The same change with the camera moving is not counted: it may be the camera's.
        panned = [sample(k / 8, rg=10.0 * k, yb=-5.0 * k, dx=0.03) for k in range(12)]
        self.assertNotIn("colour changing", scouting.grade(scouting.measure(panned), against)["shows"])

    def test_a_face_toward_the_lens_counts_more(self):
        from constructive_media.reel import scouting

        def faced(toward):
            samples = [sample(k / 8) for k in range(12)]
            for k in range(0, 12, 4):
                samples[k]["faces"] = [[0.5, 0.4, 0.2, toward, 0.0]]
            return scouting.grade(scouting.measure(samples), {})

        self.assertGreater(faced(1.0)["grades"]["subject"], faced(0.0)["grades"]["subject"])
        self.assertIn("facing the lens", faced(1.0)["shows"])
        # From landmarks: straight on, in profile, and on its side.
        straight = scouting.facing((0.4, 0.4, 0.6, 0.4, 0.5, 0.5, 0.42, 0.6, 0.58, 0.6))
        profile = scouting.facing((0.4, 0.4, 0.6, 0.4, 0.62, 0.5, 0.5, 0.6, 0.6, 0.6))
        side = scouting.facing((0.5, 0.4, 0.5, 0.6, 0.45, 0.5, 0.4, 0.42, 0.4, 0.58))
        self.assertGreater(straight[0], 0.9)
        self.assertLess(profile[0], 0.2)
        self.assertAlmostEqual(abs(side[1]), 90.0, delta=1.0)

    def test_what_leaves_a_stretch_out(self):
        from constructive_media.reel import scouting

        # Something over the lens: much of the picture blank, and darker than the shot is.
        covered = scouting.measure([sample(k / 8, blank=0.8, bright=30.0) for k in range(12)], around=110.0)
        self.assertIn("something over the lens", scouting.grade(covered, {})["why_not"])
        # Faces on their side: the phone was turned.
        turned = [sample(k / 8) for k in range(12)]
        for k in range(0, 12, 4):
            turned[k]["faces"] = [[0.5, 0.5, 0.3, 0.9, 88.0]]
        self.assertIn("the phone turned (faces on their side)",
                      scouting.grade(scouting.measure(turned), {})["why_not"])
        # Speech kept up through a long held shot is a talk: better as a short. A word or a laugh is not.
        talk = dict(scouting.measure([sample(k / 8) for k in range(12)]), talky=0.9, shot_start=0.0, shot_end=60.0)
        self.assertIn("someone talking (a short, not a reel)", scouting.grade(talk, {})["why_not"])
        laugh = dict(talk, talky=0.4, shot_end=8.0)
        graded = scouting.grade(laugh, {})
        self.assertEqual(graded["why_not"], [])
        self.assertIn("talking", graded["shows"])
        self.assertLess(graded["score"], scouting.grade(dict(laugh, talky=0.0), {})["score"])

    def test_slow_motion_is_let_shake_more(self):
        from constructive_media.reel import scouting

        shaking = [sample(k / 8, dx=0.06 * (-1) ** k) for k in range(24)]
        clip = {"file": "a.mov", "size": [1080, 1920], "fps": 30.0, "made": 30.0, "cuts": [], "samples": shaking}
        quick = scouting.steps(clip)
        slow = scouting.steps(dict(clip, made=120.0))
        self.assertEqual(scouting.slowed(dict(clip, made=120.0)), 0.5)
        self.assertLess(slow[0]["shake"], quick[0]["shake"])
        graded = [scouting.grade(s, {}) for s in (quick[1], slow[1])]
        self.assertIn("shaking", graded[0]["why_not"])
        self.assertNotIn("shaking", graded[1]["why_not"])

    def test_variety_is_weighed_in_the_ranking(self):
        from constructive_media.reel import scouting

        def moment(score, signature, file):
            return {"score": score, "signature": signature, "file": file, "why_not": []}

        same = [1.0, 0.0, 0.0]
        found = [moment(0.9, same, "a.mp4"), moment(0.89, same, "b.mp4"), moment(0.8, [0.0, 1.0, 0.0], "c.mp4"),
                 {"score": 0.95, "signature": same, "file": "d.mp4", "why_not": ["blurred"]}]
        ranked = scouting.rank(found)
        self.assertEqual([m["file"] for m in ranked], ["a.mp4", "c.mp4", "b.mp4", "d.mp4"])

    def test_copies_of_one_file_are_scouted_once(self):
        from constructive_media.reel import scouting

        with tempfile.TemporaryDirectory() as folder:
            one = Path(folder) / "clip.mp4"
            one.write_bytes(b"x" * 5000)
            (Path(folder) / "clip (conflicted copy).mp4").write_bytes(b"x" * 5000)
            (Path(folder) / "other.mov").write_bytes(b"y" * 5000)
            (Path(folder) / "notes.txt").write_text("not a video")
            (Path(folder) / "empty.mp4").write_bytes(b"")
            made = Path(folder) / "shorts"
            made.mkdir()
            for name in ("short.mp4", "short.conv", "reel.mp4", "reel.reel", "cut.mp4", "cut.small.mp4"):
                (made / name).write_bytes(name.encode())
            kept, notes = scouting.videos([folder])
        self.assertEqual(sorted(p.name for p in kept), ["clip (conflicted copy).mp4", "other.mov"])
        self.assertEqual(len(notes), 2)


@unittest.skipUnless(HAVE_NUMPY, "numpy is needed")
class Beats(unittest.TestCase):
    def clicks(self, bpm, seconds=20.0, rate=22050):
        import numpy as np

        samples = np.zeros(int(seconds * rate), dtype=np.float32)
        period = 60.0 / bpm
        for k in range(int(seconds / period)):
            start = int(k * period * rate)
            burst = np.random.default_rng(k).normal(0, 0.6 if k % 4 == 0 else 0.3, 400).astype(np.float32)
            samples[start:start + 400] += burst * np.hanning(400).astype(np.float32)
        return samples

    def test_a_click_track_is_heard_at_its_tempo(self):
        from constructive_media.reel import beats

        found = beats.track(self.clicks(120))
        self.assertAlmostEqual(found.tempo, 120, delta=3)
        gaps = [b - a for a, b in zip(found.times, found.times[1:])]
        self.assertAlmostEqual(sum(gaps) / len(gaps), 0.5, delta=0.02)
        # Each beat on a click: within a hop or two of a multiple of half a second.
        self.assertTrue(all(min(t % 0.5, 0.5 - t % 0.5) < 0.05 for t in found.times))
        # The loud click opens each bar.
        self.assertTrue(all(min(t % 2.0, 2.0 - t % 2.0) < 0.05 for t in found.downbeats))

    def test_a_slow_and_a_fast_tempo(self):
        from constructive_media.reel import beats

        self.assertAlmostEqual(beats.track(self.clicks(90)).tempo, 90, delta=3)
        self.assertAlmostEqual(beats.track(self.clicks(150)).tempo, 150, delta=4)

    def test_the_beats_are_set_on_where_the_sound_rises(self):
        import numpy as np

        from constructive_media.reel import beats

        # Clicks that start sharply 30 ms after each half second: found within a few ms of where they start.
        rate = 22050
        samples = np.zeros(20 * rate, dtype=np.float32)
        for k in range(40):
            at = int((k * 0.5 + 0.03) * rate)
            samples[at:at + 300] += np.random.default_rng(k).normal(0, 0.5, 300).astype(np.float32) * np.exp(
                -np.arange(300) / 80.0).astype(np.float32)
        found = beats.track(samples)
        misses = [min(abs(t - (k * 0.5 + 0.03)) for k in range(40)) for t in found.times]
        self.assertLess(sorted(misses)[len(misses) // 2], 0.006)

    def test_a_drop_is_where_the_music_comes_back_in(self):
        from constructive_media.reel import beats

        times = [k * 0.5 for k in range(64)]
        loud = [0.9] * 16 + [0.25] * 8 + [0.95] * 40          # a breakdown of two bars, then it comes back
        self.assertEqual(beats.drops_of(times, loud), [12.0])
        found = beats.Beats(tempo=120, times=times, downbeats=times[::4], strength=[1.0] * 64, loud=loud,
                            seconds=32.0, drops=[12.0])
        # A reel opens two bars (eight beats) before the drop, and the drop comes eight beats in.
        self.assertEqual(beats.start_for(found, 10.0), 8.0)
        self.assertEqual(beats.drop_after(found, 8.0), 8)
        self.assertIsNone(beats.drop_after(found, 14.0))

    def test_the_music_starts_past_a_quiet_opening(self):
        from constructive_media.reel import beats

        found = beats.Beats(tempo=120, times=[k * 0.5 for k in range(80)], downbeats=[k * 2.0 for k in range(20)],
                            strength=[1.0] * 80, loud=[0.2] * 16 + [1.0] * 64, seconds=40.0)
        self.assertEqual(beats.start_for(found, 10.0), 8.0)


class Cutting(unittest.TestCase):
    def test_holds_are_two_beats_four_on_the_best_eight_to_end(self):
        self.assertEqual(cut.holds(0.5), {"plain": 2, "long": 4, "last": 8})
        # At a fast tempo every hold doubles, so no cut is quicker than QUICKEST.
        self.assertEqual(cut.holds(60 / 220), {"plain": 4, "long": 8, "last": 16})
        # At a slow one the last shot is a bar, not two.
        self.assertEqual(cut.holds(60 / 80)["last"], 4)

    def test_a_reel_opens_before_the_drop_and_lands_its_best_shot_on_it(self):
        from constructive_media.reel import beats

        times = [round(k * 0.5, 3) for k in range(120)]
        music = beats.Beats(tempo=120, times=times, downbeats=times[::4], strength=[1.0] * 120,
                            loud=[0.3] * 24 + [1.0] * 96, seconds=60.0, drops=[12.0])

        def moment(n, shows=()):
            return {"file": f"/footage/{n}.mp4", "start": 1.0, "end": 5.0, "shot_start": 0.0, "shot_end": 10.0,
                    "best": 3.0, "fps": 30.0, "size": [1080, 1920], "score": 0.9 - n * 0.004, "shows": list(shows),
                    "why_not": [], "signature": None}

        found = {"moments": [moment(0), moment(1), *(moment(n, ["wide"] if n in (5, 6) else []) for n in range(2, 30))]}
        reel = cut.plan(found, "/music/bed.mp3", length=24.0, beats=music)
        files = [Path(s.file).stem for s in reel.shots]
        self.assertEqual(reel.music_from, 8.0)
        # Two wide shots of four beats lead up to the drop; the best lands on it, the second best closes.
        self.assertEqual(files[:3], ["5", "6", "0"])
        self.assertEqual([round(s.seconds, 2) for s in reel.shots[:3]], [2.0, 2.0, 2.0])
        self.assertEqual(files[-1], "1")
        self.assertAlmostEqual(reel.shots[-1].seconds, 4.0)
        self.assertEqual(reel.fade_out, cut.FADE_OUT)
        middle = [round(s.seconds, 2) for s in reel.shots[3:-1]]
        self.assertTrue(set(middle) <= {1.0, 2.0})
        self.assertGreaterEqual(middle.count(1.0), middle.count(2.0))
        self.assertIn("before the drop at 12.00 s", "\n".join(reel.header))

    def test_slow_motion_footage_plays_at_half_speed_and_a_small_source_is_named(self):
        moment = {"file": "a.mov", "start": 1.0, "end": 5.0, "shot_start": 0.0, "shot_end": 10.0, "best": 3.0,
                  "fps": 30.0, "made": 120.0, "size": [1920, 1080], "score": 0.9, "shows": []}
        shot = cut._place(moment, 2.0, script.Reel(), None)
        self.assertEqual(shot.speed, 0.5)
        self.assertAlmostEqual(shot.seconds, 2.0, delta=0.01)
        self.assertIn("half speed", shot.note)
        # A 1080-high landscape picture cropped to 9:16 at 1080x1920 is blown up 1.8 times.
        self.assertGreater(shot.upscale, cut.UPSCALE)
        self.assertIn("blown up 1.8x", shot.note)
        self.assertEqual(cut._place(dict(moment, made=30.0), 2.0, script.Reel(), None).speed, 1.0)

    def test_a_group_wider_than_the_frame_is_shown_whole(self):
        picture = (1920, 1080)
        held = cut.window(picture, (1080, 1920))
        two = [(k / 4, [(0.25, 0.45, 0.3), (0.75, 0.45, 0.3)]) for k in range(8)]
        self.assertTrue(cut.crowded(two, picture, held))
        close = [(k / 4, [(0.45, 0.45, 0.2), (0.55, 0.45, 0.2)]) for k in range(8)]
        crowd_near = [(k / 4, [(0.1 * n + 0.05, 0.45, 0.16) for n in range(9)]) for k in range(8)]
        self.assertFalse(cut.crowded(crowd_near, picture, held))   # a packed tent: cropping into it is fine
        self.assertFalse(cut.crowded(close, picture, held))
        crowd = [(k / 4, [(0.1, 0.4, 0.1), (0.9, 0.4, 0.1)]) for k in range(8)]
        self.assertFalse(cut.crowded(crowd, picture, held))     # people across the room: nobody to cut off

    def test_the_best_opens_a_strong_one_closes_and_alike_shots_are_kept_apart(self):
        def moment(name, file, signature):
            return {"name": name, "file": file, "signature": signature}

        a, b = [1.0, 0.0], [0.0, 1.0]
        ranked = [moment("best", "1.mp4", a), moment("second", "2.mp4", b), moment("third", "1.mp4", a),
                  moment("fourth", "3.mp4", a), moment("fifth", "4.mp4", b)]
        played = cut.order(ranked, 5)
        self.assertEqual(played[0]["name"], "best")
        wide = dict(moment("wide room", "5.mp4", b), shows=["wide"])
        opened = cut.order([*ranked, wide], 5)
        self.assertEqual([m["name"] for m in opened[:2]], ["best", "wide room"])
        self.assertEqual(played[-1]["name"], "second")
        for before, after in zip(played, played[1:]):
            self.assertNotEqual(before["file"], after["file"])

    def test_a_face_is_followed_as_the_camera_moves(self):
        looks = [(k / 4, [(0.3 + 0.05 * k, 0.4, 0.2), (0.9, 0.5, 0.05)]) for k in range(8)]
        face = cut.follow(looks, 2.0)
        self.assertAlmostEqual(face["x"], 0.3, delta=0.01)
        self.assertAlmostEqual(face["x_to"], 0.7, delta=0.01)
        self.assertAlmostEqual(face["h"], 0.2)
        framed = cut.placed(face, (1920, 1080), cut.window((1920, 1080), (1080, 1920)))
        self.assertLess(framed["x"], framed["x_to"])
        self.assertEqual(framed["zoom"], 1.0)
        self.assertIn("moving with it", framed["why"])
        self.assertIsNone(cut.follow([(0.0, [(0.5, 0.5, 0.2)])] + [(k / 4, []) for k in range(1, 8)], 2.0))

    def test_the_frame_does_not_jump_to_someone_else(self):
        # One face on the left all along; someone on the right seen only now and then, and bigger when seen.
        looks = [(k / 4, [(0.2, 0.4, 0.15)] + ([(0.8, 0.4, 0.2)] if k == 3 else [])) for k in range(8)]
        face = cut.follow(looks, 2.0)
        self.assertAlmostEqual(face["x"], face["x_to"])
        self.assertIn(face["x"], (0.2, 0.8))
        alone = [(k / 4, [(0.2 if k % 2 else 0.8, 0.4, 0.15)]) for k in range(8)]
        followed = cut.follow(alone, 2.0)
        self.assertAlmostEqual(followed["x"], followed["x_to"])

    def test_two_people_near_each_other_are_not_joined(self):
        a, b = (1.0, 0.0), (0.0, 1.0)
        # One person leaves on the left as another, near, comes in: their numbers differ.
        looks = [(k / 4, [(0.36, 0.4, 0.2, a)] if k < 4 else [(0.44, 0.4, 0.2, b)]) for k in range(8)]
        face = cut.follow(looks, 2.0)
        self.assertEqual(face["x"], face["x_to"])
        # Without numbers, position is all there is to go by, and the two are taken for one who moved.
        joined = cut.follow([(t, [f[:3] for f in faces]) for t, faces in looks], 2.0)
        self.assertGreater(joined["x_to"] - joined["x"], 0.05)

    def test_a_reel_of_wide_scenes_suggests_a_wider_shape(self):
        wide = [{"size": [3840, 2160], "face": 0.03}] * 6 + [{"size": [3840, 2160], "face": 0.3}] * 2
        self.assertIn("4:5", cut.advice(wide, "9:16"))
        self.assertEqual(cut.advice(wide, "4:5"), "")
        self.assertEqual(cut.advice([{"size": [1080, 1920], "face": 0.0}] * 6, "9:16"), "")

    def test_a_small_face_is_zoomed_in_to_but_not_too_far(self):
        framed = cut.placed({"x": 0.5, "y": 0.4, "h": 0.04}, (1920, 1080), cut.window((1920, 1080), (1080, 1920)))
        self.assertEqual(framed["zoom"], cut.CLOSEST)

    def test_a_long_hold_stays_inside_a_short_shot(self):
        moment = {"file": "a.mp4", "start": 3.0, "end": 4.0, "shot_start": 3.0, "shot_end": 4.0, "best": 3.5,
                  "fps": 30.0, "size": [1080, 1920], "score": 0.9, "shows": []}
        shot = cut._place(moment, 4.1, script.Reel(), None)
        self.assertGreaterEqual(shot.start, 3.0)
        self.assertLessEqual(shot.end, 4.0)
        self.assertAlmostEqual(shot.seconds, 4.1, delta=0.01)

    def test_with_no_face_the_frame_goes_where_there_is_most(self):
        moment = {"columns": [0.1] * 18 + [1.0] * 6, "face_x": None}
        self.assertGreater(cut.across(moment, (1920, 1080), cut.window((1920, 1080), (1080, 1920))), 0.8)
        self.assertEqual(cut.across({"columns": [0.5] * 24}, (1080, 1920), (1080, 1920)), 0.0)


class Light(unittest.TestCase):
    def test_hdr_is_brought_down_to_ordinary_video(self):
        from constructive_media.reel import hdr

        for which in ("hlg", "pq"):
            self.assertEqual(hdr.ordinary((0.0, 0.0, 0.0), which), (0.0, 0.0, 0.0))
            greys = [hdr.ordinary((v, v, v), which)[1] for v in (0.1, 0.3, 0.5, 0.7, 0.9, 1.0)]
            self.assertEqual(greys, sorted(greys))                  # brighter stays brighter
            self.assertTrue(all(0.0 <= g <= 1.0 for g in greys))    # and never past white
            self.assertGreater(greys[-1], 0.9)
        # Its colours: BT.2020's red is redder than BT.709 can show, so it comes out as BT.709's own red.
        red = hdr.ordinary((0.75, 0.0, 0.0), "hlg")
        self.assertGreater(red[0], 0.5)
        self.assertLess(max(red[1], red[2]), 0.05)
        table = hdr.table("hlg", points=5).splitlines()
        self.assertIn("LUT_3D_SIZE 5", table)
        self.assertEqual(len([line for line in table if line[:1].isdigit()]), 125)
        self.assertIn("lut3d", hdr.filters("hlg"))
        self.assertEqual(hdr.filters(None), "")

    @unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY and HAVE_PIL, "ffmpeg, numpy and Pillow are needed")
    def test_an_hdr_clip_is_known_and_made_into_ordinary_video(self):
        from constructive_media.reel import hdr

        with tempfile.TemporaryDirectory() as folder:
            clip = Path(folder) / "hlg.mov"
            ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                       "testsrc2=s=320x180:r=30:d=1", "-vf",
                       "setparams=color_trc=arib-std-b67:color_primaries=bt2020:colorspace=bt2020nc",
                       "-pix_fmt", "yuv420p10le", "-c:v", "libx264", clip)
            self.assertEqual(hdr.kind(clip), "hlg")
            self.assertIsNone(hdr.kind(make_clip(Path(folder) / "sdr.mp4", "testsrc2", seconds=1.0)))
            reel = script.Reel(size=(180, 320), shots=[script.Shot(file=str(clip), start=0.0, end=0.5)])
            made = cut.render(reel, Path(folder) / "reel.mp4")
            self.assertTrue(Path(made["output"]).is_file())


@unittest.skipUnless(HAVE_NUMPY, "numpy is needed")
class Sound(unittest.TestCase):
    def test_talk_is_told_from_music(self):
        import numpy as np

        from constructive_media.reel import sound

        rate = sound.RATE
        t = np.arange(8 * rate) / rate
        # Speech-like: a voiced tone in the voice's band, in syllables four times a second, with gaps.
        syllables = (np.sin(2 * np.pi * 4 * t) > 0.2).astype(np.float32)
        voice = (0.4 * np.sin(2 * np.pi * 600 * t) + 0.2 * np.sin(2 * np.pi * 1200 * t)) * syllables
        hum = 0.003 * np.random.default_rng(1).normal(size=t.size)
        talk = sound.listen((voice + hum).astype(np.float32))
        # Music-like: a steady chord with a low kick: no gaps, much of it below the voice's band.
        chord = 0.2 * (np.sin(2 * np.pi * 110 * t) + np.sin(2 * np.pi * 165 * t) + np.sin(2 * np.pi * 220 * t))
        kick = 0.6 * np.sin(2 * np.pi * 55 * t) * np.exp(-((t % 0.5) * 12))
        music = sound.listen((chord + kick + hum).astype(np.float32))
        middle = len(talk) // 2

        def said(step):
            return sound.speech(step["band"], step["gaps"], step["near"])

        self.assertGreater(said(talk[middle]), 0.5)
        self.assertLess(said(music[middle]), 0.1)


class Scripts(unittest.TestCase):
    TEXT = """# a reel
[reel aspect:9:16 fps:30]
[music "beds/a bed.mp3" from:1:07.04 fade-in:0.3 fade-out:2 loud:-16]
[footage "~/footage/a party"]

# the opening
"clip 1.mp4" 1:02.40-1:04.40 follow:centre zoom:1.2 x:0.3 y:-0.1
clip-2.mp4 12-13 follow:fit speed:0.5
clip-3.mp4 0:01.00-0:02.00 x:-0.5->0.5 y:0.2->0
"""

    def test_a_script_is_read(self):
        reel = script.parse(self.TEXT)
        self.assertEqual(reel.size, (1080, 1920))
        self.assertEqual(reel.music, "beds/a bed.mp3")
        self.assertAlmostEqual(reel.music_from, 67.04)
        self.assertEqual((reel.fade_in, reel.fade_out, reel.loud), (0.3, 2.0, -16.0))
        first, second, third = reel.shots
        self.assertEqual((first.file, first.start, first.end, first.zoom, first.x, first.y),
                         ("clip 1.mp4", 62.4, 64.4, 1.2, 0.3, -0.1))
        self.assertEqual((second.follow, second.speed, second.seconds), ("fit", 0.5, 2.0))
        self.assertEqual((third.x, third.x_to, third.y, third.y_to), (-0.5, 0.5, 0.2, 0.0))
        self.assertAlmostEqual(reel.seconds, 5.0)

    def test_a_script_written_reads_back_the_same(self):
        reel = script.parse(self.TEXT)
        again = script.parse(script.write(reel))
        self.assertEqual([vars(s) | {"note": ""} for s in again.shots], [vars(s) | {"note": ""} for s in reel.shots])
        self.assertEqual((again.music, again.music_from, again.footage), (reel.music, reel.music_from, reel.footage))

    def test_odd_file_names_read_back_as_written(self):
        for name in ("take\\1.mp4", 'my "clip".mov', "a b/c #2.mp4", "[x].mp4"):
            reel = script.Reel(shots=[script.Shot(file=name, start=1.0, end=2.0)])
            self.assertEqual(script.parse(script.write(reel)).shots[0].file, name)

    def test_a_reel_never_writes_over_its_own_clip(self):
        with tempfile.TemporaryDirectory() as folder:
            clip = Path(folder) / "clip.mp4"
            clip.write_bytes(b"footage")
            reel = script.Reel(shots=[script.Shot(file=str(clip), start=0.0, end=1.0)])
            with self.assertRaises(cut.ReelError):
                cut.render(reel, clip)
            self.assertEqual(clip.read_bytes(), b"footage")

    def test_every_wrong_line_is_named(self):
        with self.assertRaises(script.ScriptError) as said:
            script.parse("[reel aspect:3:2]\nclip.mp4 5-4\nclip.mp4 1-2 zoom:0.5\nclip.mp4 1-2 tilt:3\n[lights on]\n")
        told = str(said.exception)
        for line in ("line 1", "line 2", "line 3", "line 4", "line 5"):
            self.assertIn(line, told)
        with self.assertRaises(script.ScriptError):
            script.parse("# nothing but notes\n")

    def test_a_shot_is_found_in_the_footage_folder(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "a.mp4").write_bytes(b"")
            reel = script.Reel(footage=folder)
            self.assertEqual(reel.where("a.mp4"), Path(folder) / "a.mp4")
            self.assertEqual(reel.where("/elsewhere/b.mp4"), Path("/elsewhere/b.mp4"))


def make_clip(path, source, seconds=4.0, size="320x180", rate=30):
    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
               f"{source}{':' if '=' in source else '='}s={size}:r={rate}:d={seconds}", "-pix_fmt", "yuv420p", "-c:v", "libx264", path)
    return path


def make_music(path, seconds=12.0, bpm=120):
    beat = 60 / bpm
    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
               f"aevalsrc='0.8*sin(2*PI*880*t)*exp(-30*mod(t\\,{beat}))':s=22050:d={seconds}", path)
    return path


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY and HAVE_PIL, "ffmpeg, numpy and Pillow are needed")
class Making(unittest.TestCase):
    def test_a_folder_is_scouted_cut_to_music_and_made_again_from_its_script(self):
        from constructive_media import reel

        with tempfile.TemporaryDirectory() as folder:
            here = Path(folder)
            footage = here / "footage"
            footage.mkdir()
            make_clip(footage / "bars.mp4", "testsrc2")
            make_clip(footage / "pattern.mp4", "smptehdbars")
            make_clip(footage / "pocket.mp4", "color=c=black", seconds=3.0)
            make_music(here / "bed.wav")
            found = reel.scout([footage], here / "picks", faces=False)
            good = [m for m in found["moments"] if not m["why_not"]]
            left = [m for m in found["moments"] if m["why_not"]]
            self.assertTrue(good)
            self.assertTrue(all(Path(m["file"]).name != "pocket.mp4" for m in good))
            self.assertTrue(any(Path(m["file"]).name == "pocket.mp4" for m in left))
            for name in ("scout.json", "scout.md", "contact.jpg", "rejects.jpg"):
                self.assertTrue((here / "picks" / name).is_file(), name)

            made = reel.make([here / "picks"], here / "out" / "reel.mp4", music=here / "bed.wav", length=6.0,
                             faces=False)
            self.assertTrue(Path(made["output"]).is_file())
            self.assertTrue(4.0 <= made["seconds"] <= 9.0)
            probe = ffmpeg.probe(made["output"])
            self.assertEqual((probe.width, probe.height), (1080, 1920))
            self.assertTrue(probe.has_audio)
            written = reel.load(made["script"])
            self.assertEqual(len(written.shots), made["shots"])
            # Each cut lands on a beat of the music: every half second.
            at = 0.0
            for shot in written.shots[:-1]:
                at += shot.seconds
                self.assertLess(min(at % 0.5, 0.5 - at % 0.5), 0.03)

            # Edited: the first shot shown whole and slowed down, then made again.
            lines = Path(made["script"]).read_text().splitlines()
            first = next(k for k, line in enumerate(lines) if line.startswith(("bars", "pattern")))
            lines[first] = lines[first].split(" follow:")[0] + " follow:fit speed:0.5"
            Path(made["script"]).write_text("\n".join(lines) + "\n")
            again = reel.remake(made["script"], here / "out" / "again.mp4")
            self.assertGreater(again["seconds"], made["seconds"])
            self.assertTrue(math.isclose(ffmpeg.probe(again["output"]).duration_s, again["seconds"], abs_tol=0.15))


if __name__ == "__main__":
    unittest.main()
