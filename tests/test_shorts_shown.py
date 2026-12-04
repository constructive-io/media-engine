"""Captions in a line's written form: `{CVSS|C V S S}` shown as written and timed as said; `1.5{M|}` listed as shown
and not said."""

import importlib.util
import tempfile
import unittest
from pathlib import Path

HEAD = "@characters\nA: { persona: a }\n---\n[source talk.mp4]\n[output 1:1 size:240x240]\n[captions card]\n"


def text(said, shown=None):
    return {"type": "text", "text": said, **({"shown": shown} if shown is not None else {})}


class Shown(unittest.TestCase):
    def test_each_word_shown_stands_for_the_words_said(self):
        from constructive_media.shorts.edit import shown_words

        found = shown_words([text("Our C V S S score fell nineteen times", "Our CVSS score fell 19x"),
                             {"type": "mark", "kind": "key", "data": {}}, text("um, really.", "really.")])
        self.assertEqual(found, [("Our", (0, 1), ""), ("CVSS", (1, 5), ""), ("score", (5, 6), ""), ("fell", (6, 7), ""),
                                 ("19x", (7, 9), ""), ("really.", (10, 11), "")])

    def test_what_is_shown_and_not_said_is_told(self):
        from constructive_media.shorts.edit import shown_words, unsaid

        part = shown_words([text("It was 1.5 keys", "It was 1.5M keys")])
        self.assertEqual(part[2], ("1.5M", (2, 3), "M"))
        whole = shown_words([text("It was 1.5 keys", "It was 1.5 million keys")])
        self.assertEqual(whole[3], ("million", None, "million"))
        self.assertEqual(unsaid({"shown": part}), ["M"])
        self.assertEqual(unsaid({"shown": whole}), ["million"])
        self.assertEqual(unsaid({"shown": shown_words([text("plain words")])}), [])

    def test_a_word_shown_is_timed_by_the_words_said_for_it(self):
        from constructive_media.shorts.edit import captioned, shown_words

        clip = {"words": "It was 1.5 keys".split(), "start": 0.0, "end": 2.0,
                "timed": [(0.0, 0.2), (0.2, 0.5), (0.6, 1.2), (1.3, 1.8)],
                "shown": shown_words([text("It was 1.5 keys", "It was 1.5 million keys")])}
        self.assertEqual(captioned(clip), [("It", 0.0, 0.2), ("was", 0.2, 0.5), ("1.5", 0.6, 1.2),
                                           ("million", 1.2, 1.2), ("keys", 1.3, 1.8)])
        clip["shown"] = shown_words([text("C V S S", "CVSS")])
        clip.update(words=["C", "V", "S", "S"])
        self.assertEqual(captioned(clip), [("CVSS", 0.0, 1.8)])

    def test_the_captions_are_the_written_words(self):
        from constructive_media.shorts.edit import caption_pieces, caption_words, shown_words

        clip = {"line": 7, "words": "nineteen times faster".split(), "start": 0.0, "end": 2.0, "a": 0.0, "at": 0.0,
                "seconds": 2.0, "timed": [(0.0, 0.4), (0.4, 0.8), (0.9, 1.5)],
                "shown": shown_words([text("nineteen times faster", "19x faster")])}
        made = {"clips": [clip], "captions": {"style": "pop"}}
        self.assertEqual(caption_pieces(made), [(0.0, 1.85, "19x faster")])
        if importlib.util.find_spec("PIL") is not None:
            made["captions"] = {"style": "card"}
            first = caption_words(made)[0]
            self.assertEqual(" ".join(" ".join(line) if not isinstance(line, str) else line for line in first.lines),
                             "19X FASTER")


class Written(unittest.TestCase):
    def test_a_script_written_one_way_and_said_another(self):
        """A line read as the format's `{written|said}` reads it: its text as said, `shown` as written."""
        from unittest import mock

        from constructive_media import conv
        from constructive_media.shorts import edit

        real = conv.parse

        def parse(text, **how):
            scene = real(text.replace("{CVSS|C V S S}", "C V S S").replace("1.5{M|}", "1.5"), **how)
            for item in scene["items"]:
                for segment in item.get("segments", ()):
                    if segment["type"] == "text" and "C V S S" in segment["text"]:
                        segment["shown"] = segment["text"].replace("C V S S", "CVSS").replace("1.5", "1.5M")
            return scene

        with tempfile.TemporaryDirectory() as folder:
            script = Path(folder) / "short.conv"
            script.write_text(HEAD + "A[start:0, end:2]: Our {CVSS|C V S S} score fell to 1.5{M|} keys.\n",
                              encoding="utf-8")
            with mock.patch.object(conv, "parse", parse if not hasattr(conv, "shown") else real):
                made = edit.plan(script)
        clip = made["clips"][0]
        self.assertEqual(clip["words"], "Our C V S S score fell to 1.5 keys.".split())
        self.assertEqual([w for w, _, _ in edit.captioned(clip)], "Our CVSS score fell to 1.5M keys.".split())
        self.assertEqual(edit.unsaid(clip), ["M"])


if __name__ == "__main__":
    unittest.main()
