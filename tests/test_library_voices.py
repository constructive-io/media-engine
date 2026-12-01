"""Voices recognised as faces are: a voice found in a recording offered the library persona it sounds like.

The clips are made-up voices, each a wavering note; the embedder is a stand-in that tells them apart by pitch.
Nothing here needs a database: the library is handed over, and offers are only offers.
"""

import tempfile
import unittest
from pathlib import Path

from constructive_media.speakers import library
from constructive_media.speech import GivenVoices, Voice

from .support import HAVE_FFMPEG, HAVE_NUMPY, ByNote, make_voices, settings_in


class Offers(unittest.TestCase):
    def test_the_closest_are_offered_best_first_each_person_once(self):
        centre = [1.0, 0.0, 0.0]
        clips = [("ada", None, [0.9, 0.436, 0.0]), ("ben", None, [0.6, 0.8, 0.0]), ("cy", None, [0.0, 0.0, 1.0])]
        named = [("Ada Example", None, [0.95, 0.312, 0.0]), ("ada", None, [0.7, 0.714, 0.0])]
        offered = library.offers(centre, clips, named)
        self.assertEqual([(offer.who, offer.alike, offer.source) for offer in offered],
                         [("Ada Example", 0.95, "named"), ("ada", 0.9, "library"), ("ben", 0.6, "library")])

    def test_a_voice_like_nobody_is_offered_nobody(self):
        self.assertEqual(library.offers([1.0, 0.0], [("cy", None, [0.0, 1.0])]), [])
        # Rows of another model's length are not compared.
        self.assertEqual(library.offers([1.0, 0.0], [("ada", None, [1.0, 0.0, 0.0])]), [])

    def test_no_more_than_a_few_are_offered(self):
        clips = [(f"p{n}", None, [1.0, 0.0]) for n in range(6)]
        self.assertEqual(len(library.offers([1.0, 0.0], clips)), library.OFFERS)


@unittest.skipUnless(HAVE_FFMPEG and HAVE_NUMPY, "ffmpeg and numpy are needed")
class Library(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.settings = settings_in(self.root)
        make_voices(self.root / "ada.wav", [("ada", 8.0)])
        make_voices(self.root / "ben.wav", [("ben", 8.0)])
        make_voices(self.root / "meeting.wav", [("ben", 9.0), ("cy", 9.0)])
        self.voices = GivenVoices([
            Voice("ada", reference_audio=str(self.root / "ada.wav")),
            Voice("ada", emotion="happy", reference_audio=str(self.root / "ada.wav")),
            Voice("ben", reference_audio=str(self.root / "ben.wav")),
            Voice("cy"),  # spoken by a server's own voice: no clip to hear
        ])

    def test_every_clip_is_heard_once(self):
        self.assertEqual([(who, clip.name) for who, clip in library.clips(self.voices)],
                         [("ada", "ada.wav"), ("ben", "ben.wav")])

    def test_a_voice_in_a_recording_is_offered_the_persona_whose_clip_it_sounds_like(self):
        from constructive_media.speakers import voices

        embedder = ByNote()
        known = library.known(embedder, voices=self.voices, settings=self.settings)
        self.assertEqual([who for who, _, _ in known], ["ada", "ben"])
        segments = [(0.0, 9.0), (9.0, 18.0)]
        spans = voices.lay(segments)
        telling = voices.tell(segments, voices.cuts(self.root / "meeting.wav",
                                                     [(a, b) for _, a, b in spans[0] + spans[1]]),
                              spans, embedder, voices=2)
        offered = {voice.label: [offer.who for offer in library.offers(voice.centre, known)]
                   for voice in telling.voices}
        bens = [label for label, who in offered.items() if who[:1] == ["ben"]]
        self.assertEqual(len(bens), 1, offered)
        # The other voice is nobody in the library: it is left unknown, not given the nearest name.
        (other,) = set(offered) - set(bens)
        self.assertNotIn("ben", offered[other][:1])

    def test_a_clip_is_heard_again_only_when_it_changes(self):
        embedder = ByNote()
        library.known(embedder, voices=self.voices, settings=self.settings)
        asked = embedder.asked
        self.assertGreater(asked, 0)
        library.known(embedder, voices=self.voices, settings=self.settings)
        self.assertEqual(embedder.asked, asked)
        self.assertEqual([who for who, _, _ in library.cached(embedder.model, settings=self.settings)], ["ada", "ben"])
        make_voices(self.root / "ben.wav", [("ben", 6.0)])
        library.known(embedder, voices=self.voices, settings=self.settings)
        self.assertGreater(embedder.asked, asked)

    def test_nothing_worked_out_is_nothing_cached(self):
        self.assertEqual(library.cached("no-such-model", settings=self.settings), [])

    def test_a_clip_two_people_share_is_offered_as_either(self):
        shared = GivenVoices([Voice("ada", reference_audio=str(self.root / "ada.wav")),
                              Voice("ann", reference_audio=str(self.root / "ada.wav"))])
        self.assertEqual([who for who, _ in library.clips(shared)], ["ada", "ann"])

    def test_two_models_whose_names_differ_only_in_a_slash_are_kept_apart(self):
        self.assertNotEqual(library._kept("acme/voice-v1", self.settings), library._kept("acme-voice-v1", self.settings))

    def test_a_clip_changed_since_it_was_heard_is_not_offered_from_what_it_was(self):
        import os

        embedder = ByNote()
        library.known(embedder, voices=self.voices, settings=self.settings)
        clip = self.root / "ben.wav"
        os.utime(clip, ns=(clip.stat().st_atime_ns, clip.stat().st_mtime_ns + 10**9))
        self.assertEqual([who for who, _, _ in library.cached(embedder.model, settings=self.settings)], ["ada"])


if __name__ == "__main__":
    unittest.main()
