"""Following one person by their face (`face:` on a character), and never leaving a face half in the frame.

The faces and their numbers are made up: three directions stand for three people, a little noise for a face seen
far away or turned.
"""

import importlib.util
import tempfile
import unittest
from pathlib import Path

from .support import HAVE_FFMPEG

HAVE_PIL = importlib.util.find_spec("PIL") is not None
HAVE_NUMPY = importlib.util.find_spec("numpy") is not None

HD, HD_WINDOW = (1920, 1080), (607.5, 1080)


def person(n, noise=0.0, seed=0):
    """Made-up numbers for person `n`: their own direction, and a little noise."""
    import numpy as np

    v = np.zeros(8)
    v[n] = 1.0
    v += np.random.default_rng(seed).normal(0, noise, 8)
    return v / np.linalg.norm(v)


def seen(x, n=None, h=0.2, y=0.3, track=0, noise=0.0, seed=0):
    from constructive_media.reframe import Seen

    return Seen(x - h / 4, y, h / 2, h, track=track, numbers=None if n is None else person(n, noise, seed),
                patch=object())


@unittest.skipUnless(HAVE_NUMPY, "numpy is needed")
class HalfFaces(unittest.TestCase):
    def test_a_face_cut_at_the_edge_is_moved_out_of_the_frame(self):
        from constructive_media.shorts.shots import _clear

        # The frame is 0.316 wide, on a face at 0.5; another sits at 0.30-0.35, mostly outside its left edge (0.342).
        x = _clear(0.5, 0.158, [(0.45, 0.55)], [(0.30, 0.35)])
        self.assertGreaterEqual(x - 0.158, 0.35)                  # out of it ...
        self.assertLessEqual(0.55, x + 0.158)                     # ... and the one followed still whole
        self.assertLess(x - 0.5, 0.03)                            # by the least move that does it
        # Mostly inside (0.33-0.40): taking it in is the smaller move.
        x = _clear(0.5, 0.158, [(0.45, 0.55)], [(0.33, 0.40)])
        self.assertLessEqual(x - 0.158, 0.33)

    def test_a_face_that_cannot_be_left_out_is_taken_in(self):
        from constructive_media.shorts.shots import _clear

        # Moving it out would cut the one followed (0.36-0.56); so the frame takes it in.
        x = _clear(0.5, 0.158, [(0.36, 0.56)], [(0.30, 0.38)])
        self.assertLessEqual(x - 0.158, 0.30)
        self.assertGreaterEqual(x + 0.158, 0.56)

    def test_a_listener_beside_the_one_framed_is_not_cut_in_a_planned_shot(self):
        from constructive_media.shorts import shots as shooting

        looks = [[seen(0.5, h=0.2, track=0), seen(0.35, h=0.2, track=1)] for _ in range(40)]
        shot = shooting.plan(looks, 4.0, [(0.0, 10.0)], HD, HD_WINDOW, subject=[0])[0]
        half = HD_WINDOW[0] / HD[0] / shot.zoom / 2
        for _, x, _ in shot.path:
            left, right = x - half, x + half
            for a, b in ((0.35 - 0.05, 0.35 + 0.05), (0.45, 0.55)):
                self.assertFalse(a < left < b or a < right < b, (x, a, b))


@unittest.skipUnless(HAVE_NUMPY, "numpy is needed")
class Likeness(unittest.TestCase):
    def test_the_face_like_the_reference_is_theirs_and_strangers_are_not(self):
        from constructive_media.shorts import likeness

        looks = [[seen(0.3, 0, track=5), seen(0.7, 1, track=6)] for _ in range(6)]
        looks += [[seen(0.31, 0, noise=0.3, seed=k, track=5), seen(0.7, 2, track=8)] for k in range(4)]
        looks += [[seen(0.7, 2, track=8)] for _ in range(4)]            # the camera turned to the room
        count = likeness.mark(looks, person(1), 2.0)
        marked = [[s.track == likeness.SUBJECT for s in look] for look in looks]
        self.assertEqual(marked[:6], [[False, True]] * 6)                # theirs, wherever they sit
        self.assertEqual(sum(any(m) for m in marked[6:]), 0)             # a stranger is never them
        self.assertEqual(count, 6)

    def test_a_face_far_away_is_still_theirs_near_where_they_were(self):
        import numpy as np

        from constructive_media.shorts import likeness

        far = person(1, noise=0.0)
        blurred = far * 0.3 + person(3) * np.sqrt(1 - 0.3 ** 2)         # a cosine of 0.3 with their face
        looks = [[seen(0.6, 1)]] + [[seen(0.61, None)] for _ in range(1)]
        looks[1][0].numbers = blurred
        self.assertEqual(likeness.mark(looks, person(1), 2.0), 2)       # near where they were: theirs
        lone = [[seen(0.2, None)]]
        lone[0][0].numbers = blurred
        self.assertEqual(likeness.mark(lone, person(1), 2.0), 0)        # alone, so little alike is no one

    def test_a_turned_face_where_they_were_is_theirs_not_a_stranger_more_like_them(self):
        import numpy as np

        from constructive_media.shorts import likeness

        def alike(x, cosine, other):
            face = seen(x, None)
            face.numbers = person(1) * cosine + person(other) * np.sqrt(1 - cosine ** 2)
            return face

        looks = [[alike(0.70, 0.6, 3), alike(0.2, 0.2, 4)],
                 [alike(0.72, 0.25, 3), alike(0.2, 0.38, 4)],      # their head turned; a stranger a bit like them
                 [alike(0.2, 0.38, 4)]]                            # gone: the stranger is still not them
        likeness.mark(looks, person(1), 2.0)
        self.assertEqual([[f.track == likeness.SUBJECT for f in look] for look in looks],
                         [[True, False], [True, False], [False]])

    def test_a_seat_is_told_from_the_shots_that_show_them_all(self):
        import numpy as np

        from constructive_media.shorts import likeness

        wide = [[seen(0.2, 0), seen(0.5, 1), seen(0.8, 2)] for _ in range(3)]
        close = [[seen(0.5, 2, h=0.5)] for _ in range(5)]
        for seat, n in (("left", 0), ("middle", 1), ("right", 2)):
            ref = likeness.reference({"seat": seat}, finder=None, looks=wide + close)
            self.assertGreater(float(np.dot(ref, person(n))), 0.99)
        with self.assertRaisesRegex(likeness.LikenessError, "no shot shows two or more people"):
            likeness.reference({"seat": "left"}, finder=None, looks=close)

    def test_away_from_them_is_the_whole_picture_and_strangers_are_not_framed(self):
        from constructive_media.shorts import likeness
        from constructive_media.shorts import shots as shooting

        S = likeness.SUBJECT
        looks = ([[seen(0.6, h=0.06, track=S)] for _ in range(12)]          # 3 s on them, far away
                 + [[seen(0.3, h=0.2, track=4)] for _ in range(12)]         # 3 s of the room, a big face in it
                 + [[seen(0.62, h=0.06, track=S)] for _ in range(16)])      # and back to them
        shots = shooting.plan(looks, 4.0, [(0.0, 10.0)], (3840, 2160), (1215, 2160), subject=[S], only="A")
        self.assertEqual([(s.start, s.end, s.how) for s in shots],
                         [(0.0, 3.0, "closer"), (3.0, 6.0, "fit"), (6.0, 10.0, "closer")])
        self.assertEqual(shots[1].why, "A not in view")
        self.assertEqual(shots[0].zoom, 2.5)                                  # 0.15 / 0.06, past 2.5x ...
        far = shooting.plan([[seen(0.6, h=0.04, track=S)] for _ in range(8)], 4.0, [(0.0, 2.0)], (3840, 2160),
                            (1215, 2160), subject=[S], only="A")[0]
        self.assertEqual(far.zoom, 3.7)                                       # ... on a 4K picture, up to 4x
        # Their face cut by the picture's own side (a close-up across the table): on someone shown whole instead.
        sides = shooting.plan([[seen(0.97, h=0.3, track=S), seen(0.45, h=0.3, track=2), seen(0.02, h=0.3, track=3)]
                               for _ in range(8)], 4.0, [(0.0, 2.0)], HD, HD_WINDOW, subject=[S], only="A")[0]
        self.assertEqual(sides.how, "face")
        self.assertAlmostEqual(sides.path[0][1], 0.45, delta=0.02)
        self.assertTrue(sides.why.startswith("A's face is cut by the picture's side; the only face"), sides.why)
        nobody = shooting.plan([[seen(0.3, h=0.2, track=4)] for _ in range(8)], 4.0, [(0.0, 2.0)], HD, HD_WINDOW,
                               subject=[S], only="A")[0]
        self.assertEqual((nobody.how, nobody.why), ("fit", "A not in view"))


class Following(unittest.TestCase):
    def test_a_face_followed_look_by_look_is_reached_in_straight_lines(self):
        from constructive_media.shorts.edit import glide

        from .test_shorts_shots import evaluate

        said = glide([(0.0, 0.5, False), (0.5, 0.6, "linear"), (1.0, 0.6, "linear"), (1.5, 0.4, "linear")], "t", 0.5)
        self.assertAlmostEqual(evaluate(said, 0.25), 0.55)                 # half way, in a straight line
        self.assertAlmostEqual(evaluate(said, 0.75), 0.6)                  # held where it did not move
        self.assertAlmostEqual(evaluate(said, 1.25), 0.5)
        self.assertAlmostEqual(evaluate(said, 3.0), 0.4)

    @unittest.skipUnless(HAVE_NUMPY, "numpy is needed")
    def test_a_handheld_shot_follows_them_as_they_move(self):
        from constructive_media.shorts import likeness
        from constructive_media.shorts import shots as shooting

        S = likeness.SUBJECT
        looks = [[seen(0.4 + 0.02 * k, h=0.08, track=S)] for k in range(16)]       # the camera pans across them
        shot = shooting.plan(looks, 4.0, [(0.0, 4.0)], HD, HD_WINDOW, subject=[S], only="A")[0]
        self.assertTrue(shot.flow)
        xs = [x for _, x, _ in shot.path]
        self.assertGreater(len(xs), 8)
        self.assertEqual(xs, sorted(xs))
        self.assertIn("followed as it moves", shot.why)


@unittest.skipUnless(HAVE_NUMPY, "numpy is needed")
class FollowedEdges(unittest.TestCase):
    def test_a_subject_too_small_to_frame_is_the_whole_picture_not_someone_else(self):
        from constructive_media.shorts import likeness
        from constructive_media.shorts import shots as shooting

        S = likeness.SUBJECT
        # Them as a speck at the back; a stranger close up, big enough to frame on.
        looks = [[seen(0.7, h=0.004, track=S), seen(0.3, h=0.12, track=4)] for _ in range(8)]
        shot = shooting.plan(looks, 4.0, [(0.0, 2.0)], HD, HD_WINDOW, subject=[S], only="A")[0]
        self.assertEqual((shot.how, shot.why), ("fit", "A's face too small to frame on"))
        # Without likeness, the faces are framed as before: the stranger is the only face big enough.
        plain = shooting.plan(looks, 4.0, [(0.0, 2.0)], HD, HD_WINDOW)[0]
        self.assertNotEqual(plain.how, "fit")

    def test_out_of_view_is_measured_inside_the_shot(self):
        from constructive_media.shorts import likeness
        from constructive_media.shorts import shots as shooting

        S = likeness.SUBJECT
        # Two looks a second over a shot of 2.25 s: them at 0, gone for the last four looks (0.5 s to its end,
        # 1.75 s): under AWAY, so still in view, not the whole picture.
        looks = [[seen(0.5, h=0.2, track=S)]] + [[] for _ in range(4)]
        pieces = shooting._away(looks, 2.0, [(0.0, 2.25)], {S})
        self.assertEqual(pieces, [(0.0, 2.25, False)])
        # Gone for longer than AWAY inside the shot is away.
        looks = [[seen(0.5, h=0.2, track=S)]] + [[] for _ in range(6)]
        self.assertEqual(shooting._away(looks, 2.0, [(0.0, 3.25)], {S}), [(0.0, 0.5, False), (0.5, 3.25, True)])

    def test_two_looks_far_apart_are_two_places_each_holding_the_face(self):
        from constructive_media.shorts.shots import _flowing

        half_w = 0.158
        path = _flowing([(0.0, 0.3, 0.4, 0.02, 0.04), (0.5, 0.7, 0.4, 0.02, 0.04)], half_w, 0.5)
        self.assertEqual(len(path), 2)
        for (_, x, _), face in zip(path, (0.3, 0.7)):
            self.assertLessEqual(abs(x - face), half_w - 0.02)
        # A face as wide as the frame that moves a little is followed, not left a sliver outside it.
        tight = _flowing([(0.0, 0.4, 0.4, 0.15, 0.04), (0.5, 0.409, 0.4, 0.15, 0.04)], half_w, 0.5)
        self.assertEqual([round(x, 3) for _, x, _ in tight], [0.4, 0.409])
        # Someone sitting still is a still frame, the hand's tremor smoothed out.
        still = _flowing([(k * 0.5, 0.5 + (0.004 if k % 2 else 0.0), 0.4, 0.02, 0.04) for k in range(6)], half_w, 0.5)
        self.assertEqual(len(still), 1)


@unittest.skipUnless(HAVE_NUMPY, "numpy is needed")
class Voiced(unittest.TestCase):
    """A character's face found by their voice, where no `face:` says which it is."""

    def talking(self, n, moving, k):
        face = seen(0.2 + 0.3 * n, n=n, h=0.1, noise=0.05, seed=10 * n + k)
        face.mouth = (0.9 if moving else 0.1) + 0.02 * (k % 3)
        return face

    def test_the_face_whose_mouth_moves_while_they_talk_is_theirs(self):
        from constructive_media.shorts import likeness

        import numpy as np

        # Three people in every look; person 1 talks in `theirs`, person 2 in `others`.
        theirs = [[self.talking(n, n == 1, k) for n in range(3)] for k in range(8)]
        others = [[self.talking(n, n == 2, k) for n in range(3)] for k in range(8)]
        ref, why = likeness.voiced(theirs, others)
        self.assertGreater(float(np.dot(ref, person(1))), 0.95)
        self.assertEqual(why, "the face whose mouth moved most while they talked, seen in 8 of 8 looks")
        # Someone who talks all the time is not taken for the one talking now: against the others' lines, they lift
        # nothing, so the one whose mouth moves only now is theirs.
        busy = [[self.talking(n, n in (0, 1), k) for n in range(3)] for k in range(8)]
        also = [[self.talking(n, n == 0, k) for n in range(3)] for k in range(8)]
        ref, _ = likeness.voiced(busy, also)
        self.assertGreater(float(np.dot(ref, person(1))), 0.95)

    def test_no_face_when_none_is_clearly_theirs(self):
        from constructive_media.shorts import likeness

        still = [[self.talking(n, False, k) for n in range(3)] for k in range(8)]
        self.assertIsNone(likeness.voiced(still))
        two = [[self.talking(n, n in (0, 1), k) for n in range(3)] for k in range(8)]
        self.assertIsNone(likeness.voiced(two))                          # two mouths alike: neither clearly
        self.assertIsNone(likeness.voiced([]))

    def test_head_and_hands_when_a_microphone_hides_the_mouth(self):
        from constructive_media.shorts import likeness

        import numpy as np

        theirs = []
        for k in range(8):
            look = [self.talking(n, False, k) for n in range(3)]
            for n, face in enumerate(look):
                face.patch, face.stir = None, 4.0 if n == 2 else 0.5
            theirs.append(look)
        ref, why = likeness.voiced(theirs)
        self.assertGreater(float(np.dot(ref, person(2))), 0.95)
        self.assertIn("head and hands", why)


def make_talking_panel(path, seconds=6.0, talking=(0.0, 3.0)):
    """The panel recording, the right one's mouth flickering from `talking[0]` to `talking[1]` seconds."""
    from constructive_media import ffmpeg

    a, b = talking
    box = "between(X/W,0.79,0.87)*between(Y/H,0.40,0.48)"
    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
               "-f", "lavfi", "-i", f"nullsrc=s=1280x720:r=24:d={seconds}",
               "-f", "lavfi", "-i", f"aevalsrc='0.5*sin(2*PI*440*t)':s=48000:d={seconds}",
               "-vf", f"geq=lum='if({box}*between(T,{a},{b}),mod(T*7.3,1)*255,X/W*255)':cb=128:cr=128,format=yuv420p",
               "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-c:a", "aac", "-shortest", path)
    return path


def make_panel(path, seconds=4.0):
    """A plain grey recording with a steady tone: the stand-in finder below sees the people in it."""
    from constructive_media import ffmpeg

    ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y",
               "-f", "lavfi", "-i", f"nullsrc=s=1280x720:r=24:d={seconds}",
               "-f", "lavfi", "-i", f"aevalsrc='0.5*sin(2*PI*440*t)':s=48000:d={seconds}",
               "-vf", "geq=lum='X/W*255':cb=128:cr=128,format=yuv420p",
               "-c:v", "libx264", "-preset", "ultrafast", "-crf", "12", "-c:a", "aac", "-shortest", path)
    return path


class Panel:
    """A stand-in face finder: three people seated left to right, the one on the left the biggest."""

    name, model = "stand-in", "made-up"

    def faces(self, picture):
        from constructive_media.faces import Face

        return [Face(x=0.12, y=0.3, w=0.12, h=0.24, score=0.9, embedding=person(0)),
                Face(x=0.47, y=0.35, w=0.06, h=0.12, score=0.9, embedding=person(1)),
                Face(x=0.80, y=0.35, w=0.06, h=0.12, score=0.9, embedding=person(2))]


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class Made(unittest.TestCase):
    def test_a_character_is_followed_by_the_face_the_script_gives(self):
        from constructive_media import ffmpeg
        from constructive_media.shorts import edit

        import numpy as np

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            make_panel(root / "talk.mp4")
            script = root / "short.conv"
            script.write_text("@characters\nA: { persona: a, face: right }\nB: { persona: b, face: 1.0 middle }\n---\n"
                              "[source talk.mp4]\n[output 9:16 size:360x640]\n[captions off]\n"
                              "A[start:0, end:2, follow:A]: one two\nB[start:2, end:4, follow:B]: three four\n",
                              encoding="utf-8")
            told = edit.render(script, root / "short.mp4", finder=Panel())
            middles = []
            for at in (1.0, 3.0):
                raw = ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", f"{at}", "-i", told["output"], "-frames:v", "1",
                                 "-f", "rawvideo", "-pix_fmt", "gray", "-", binary=True).stdout
                row = np.frombuffer(raw, dtype=np.uint8).reshape(640, 360)[320].astype(float)
                middles.append(row[180] / 255)
        # Where the frame's middle sits, read from the picture's brightness (black at the left, white at the right).
        self.assertEqual([f["shots"][0]["path"][0][1] for f in told["framed"]], [0.83, 0.5])
        self.assertGreater(middles[0], 0.75)                          # on the right, not the biggest face
        self.assertAlmostEqual(middles[1], 0.5, delta=0.08)           # in the middle
        self.assertTrue(any("A told by likeness to their face" in n for n in told["notes"]), told["notes"])


@unittest.skipUnless(HAVE_FFMPEG and HAVE_PIL and HAVE_NUMPY, "ffmpeg, Pillow and numpy are needed")
class FollowedInATake(unittest.TestCase):
    def test_a_character_with_no_face_is_followed_by_the_face_their_voice_comes_from(self):
        from constructive_media import ffmpeg
        from constructive_media.shorts import edit
        from constructive_media.shorts.shoot import Recording, Shoot

        import numpy as np

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            make_talking_panel(root / "cam1.mp4")
            ffmpeg.run(ffmpeg.FFMPEG, "-hide_banner", "-loglevel", "error", "-y", "-f", "lavfi", "-i",
                       "sine=frequency=440:sample_rate=48000:duration=7", "-c:a", "pcm_s16le", root / "lav1.wav")
            take = Shoot("panel-01", [
                Recording("CAM1", root / "cam1.mp4", 0.0, 6.0, picture=True, sound=True, primary=True),
                Recording("LAV1", root / "lav1.wav", -0.5, 7.0, sound=True, role="lav", wearer=("Jo Example", "jo")),
            ])
            script = root / "short.conv"
            script.write_text("@characters\nJO: { persona: jo }\nSAM: { persona: sam }\n---\n"
                              "[source take:panel-01]\n[output 9:16 size:360x640]\n[captions off]\n"
                              "JO[start:0, end:3, follow:JO]: one two three four\n"
                              "SAM[start:3, end:6, follow:JO]: five six seven eight\n", encoding="utf-8")
            told = edit.render(script, root / "short.mp4", finder=Panel(), shoot=take)
            middles = []
            for at in (1.5, 4.5):
                raw = ffmpeg.run(ffmpeg.FFMPEG, "-v", "error", "-ss", f"{at}", "-i", told["output"], "-frames:v", "1",
                                 "-f", "rawvideo", "-pix_fmt", "gray", "-", binary=True).stdout
                row = np.frombuffer(raw, dtype=np.uint8).reshape(640, 360)[100].astype(float)
                middles.append(row[180] / 255)
        said = "; ".join(told["notes"])
        self.assertIn("JO: their face found by their voice (the face whose ", said)
        self.assertIn("heard through LAV1, the microphone they wore", said)
        # On the right one, not the biggest face on the left, while they talk and while they listen.
        self.assertGreater(middles[0], 0.7)
        self.assertGreater(middles[1], 0.7)


if __name__ == "__main__":
    unittest.main()
