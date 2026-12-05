"""Pages read over HTTP, by any vision or OCR model on a server that speaks the usual API.

The models that read documents best are vision models: olmOCR, PaddleOCR-VL,
LightOnOCR, GLM-OCR and their like. Each is run by a program that answers
`chat/completions` with a picture in the message (mlx-vlm's server, Ollama,
llama.cpp's server, vLLM), so one small client reaches every one of them, with
nothing imported:

    CONSTRUCTIVE_MEDIA_URL_READING=http://localhost:8090/v1
    CONSTRUCTIVE_MEDIA_MODEL_READING=the-name-the-server-knows-it-by

and `CONSTRUCTIVE_MEDIA_KEY_READING` for a server that wants a key. There is no
default server: a page is not sent anywhere it was not told to go.

Each of these models was trained on a prompt of its own and reads best when
asked with it. The prompt is chosen by the model's name (`PROMPTS`); one the
engine does not know is asked to write what it sees as plain text.
`CONSTRUCTIVE_MEDIA_EXTRA_READING` is a JSON object sent with every request,
and its `prompt`, when it has one, is the prompt:

    CONSTRUCTIVE_MEDIA_EXTRA_READING={"prompt": "Read this page.", "max_tokens": 8000}

A model has no idea where on the page each line is, nor how sure it is, so
its lines have neither. A model that runs out of room before it finishes has
very likely gone round in a loop, and its reading says so (`cut_off`).
"""

from __future__ import annotations

import base64
import hashlib
import mimetypes
import re
import time
from pathlib import Path
from typing import Any

from ..servers import Server
from . import Line, Reading, ReadingError

#: The most a page may take, in tokens; a page of small print is some 2,000.
LONGEST = 6000
#: How long a page may take, in seconds: a large model on a dense page, or one stuck in a loop, is slow.
TIMEOUT_S = 900.0

#: What to ask for: each model is asked as it was trained to be, chosen by a word in its name.
PROMPTS: tuple[tuple[str, str], ...] = (
    ("olmocr", "Attached is one page of a document that you must process. Just return the plain text "
               "representation of this document as if you were reading it naturally. Convert equations to "
               "LateX and tables to HTML. If there are any figures or charts, label them with the following "
               "markdown syntax ![Alt text describing the contents of the figure](page_startx_starty_width_height.png). "
               "Return your output as markdown, with a front matter section on top specifying values for the "
               "primary_language, is_rotation_valid, rotation_correction, is_table, is_diagram parameters."),
    ("paddleocr-vl", "OCR:"),
    ("lightonocr", "Convert this page to markdown."),
    ("glm-ocr", "Text Recognition:"),
)
#: What any other model is asked.
PLAIN = ("Write out every word on this page, in reading order, exactly as it is printed, mistakes included. "
         "Keep each line of the page on a line of its own and write tables as HTML. Write nothing else.")


def prompt_for(model: str) -> str:
    """The prompt a model is asked with, by its name."""
    plain = re.sub(r"[^a-z0-9]+", "", model.lower())
    for word, prompt in PROMPTS:
        if re.sub(r"[^a-z0-9]+", "", word) in plain:
            return prompt
    return PLAIN


class PageServer(Server):
    """A model that reads pages, on a server that answers `chat/completions`."""

    slot, serves, path = "reading", "reading", "chat/completions"
    error = ReadingError
    extra_example = '{"prompt": "Read this page.", "max_tokens": 8000}'

    def __init__(self, model: str | None = None, url: str | None = None, key: str | None = None, *,
                 settings: Any = None, timeout_s: float = TIMEOUT_S) -> None:
        super().__init__(model, url, key, settings=settings, timeout_s=timeout_s)
        self.prompt = str(self.extra.pop("prompt", "") or prompt_for(self.model))
        told = repr(sorted(self.extra.items())) + self.prompt
        self.recipe = hashlib.sha256(told.encode()).hexdigest()[:12]

    def read(self, image: Path) -> Reading:
        began = time.monotonic()
        held = Path(image).read_bytes()
        kind = picture_kind(held) or mimetypes.guess_type(str(image))[0]
        if not kind or not kind.startswith("image/"):
            raise ReadingError(f"{image}: not a picture this reader can send (PNG, JPEG, GIF, WebP, TIFF or BMP)")
        picture = base64.b64encode(held).decode("ascii")
        body: dict[str, Any] = {"temperature": 0, "max_tokens": LONGEST}
        body = {**body, **self.extra, "model": self.model, "stream": False, "messages": [{"role": "user", "content": [
            {"type": "image_url", "image_url": {"url": f"data:{kind};base64,{picture}"}},
            {"type": "text", "text": self.prompt},
        ]}]}
        answer = self._ask(body)
        try:
            choice = answer["choices"][0]
            written = choice["message"]["content"] or ""
        except (KeyError, IndexError, TypeError):
            raise ReadingError(f"the reading model at {self.url} answered without a message in it") from None
        text, notes = front_matter(written)
        lines = tuple(Line(line.strip()) for line in text.splitlines() if line.strip())
        return Reading(text.strip(), lines, self.name, self.model, time.monotonic() - began,
                       choice.get("finish_reason") == "length", notes)


def picture_kind(held: bytes) -> str | None:
    """What kind of picture some bytes are, by how they begin, whatever the file is called."""
    for start, kind in ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"GIF8", "image/gif"),
                        (b"II*\x00", "image/tiff"), (b"MM\x00*", "image/tiff"), (b"BM", "image/bmp")):
        if held.startswith(start):
            return kind
    if held[:4] == b"RIFF" and held[8:12] == b"WEBP":
        return "image/webp"
    return None


#: What a model's front matter says, as olmOCR writes it: a block that says none of these is the page's own text.
FRONT = ("primary_language", "is_rotation_valid", "rotation_correction", "is_table", "is_diagram")


def front_matter(written: str) -> tuple[str, tuple[str, ...]]:
    """What a model wrote, without the front matter some put above the page (olmOCR's), and what that said worth
    knowing: a page it found turned, or a table or a drawing on it."""
    found = re.match(r"\A\s*---\s*\n(.*?)\n---\s*\n?", written, flags=re.S)
    if not found:
        return written, ()
    said = dict(re.findall(r"^\s*([a-z_]+)\s*:\s*(.*?)\s*$", found.group(1), flags=re.M))
    if not said or not set(said) <= set(FRONT):
        return written, ()
    notes = []
    if said.get("is_rotation_valid", "").lower() == "false" or said.get("rotation_correction", "0") not in ("0", ""):
        notes.append(f"the page looks turned by {said.get('rotation_correction', '?')} degrees")
    if said.get("is_table", "").lower() == "true":
        notes.append("a table")
    if said.get("is_diagram", "").lower() == "true":
        notes.append("a drawing")
    return written[found.end():], tuple(notes)
