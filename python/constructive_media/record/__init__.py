"""Recording the clips a voice is cloned from, mood by mood, into a library.

`media record` serves a page that walks a person through it: it gives them
words to read in each mood, records them, checks the take, and puts the one
they choose into the library with `libraries.clip`. The takes are kept in the
library's `originals/takes/PERSONA/MOOD/`, which a library never commits.
"""

from __future__ import annotations


class RecordError(RuntimeError):
    """The recorder could not be served."""
