"""Files a cloud drive keeps only a placeholder of on this disk.

A synced folder may hold a file by name alone: its contents stay with the drive until something reads it, and
reading it fetches all of it. What runs unattended reads only what is already here (`in_cloud` says which is not),
so a night's work never downloads footage or fills the disk.
"""

from __future__ import annotations

import os
from pathlib import Path

#: A file whose contents are not on this disk (macOS's `SF_DATALESS`, as `ls -lO` shows `dataless`).
DATALESS = 0x40000000
#: A file the file system keeps compressed, whose blocks are fewer than its size for that reason (`UF_COMPRESSED`).
COMPRESSED = 0x20
#: A file this big or bigger with less than this share of its size on the disk is a placeholder.
LARGE, HELD = 1 << 20, 0.5


def in_cloud(path: str | Path) -> bool:
    """Whether reading `path` would fetch it from a cloud drive: marked as having no contents here, or (where the
    file system has no such mark) a large file with most of its size not on the disk. A file that is not there is
    not in the cloud: reading it fails as it would anyway."""
    try:
        found = os.stat(Path(path).expanduser())
    except OSError:
        return False
    flags = getattr(found, "st_flags", 0)
    if flags & DATALESS:
        return True
    if flags & COMPRESSED or found.st_size < LARGE or not hasattr(found, "st_blocks"):
        return False
    return found.st_blocks * 512 < found.st_size * HELD
