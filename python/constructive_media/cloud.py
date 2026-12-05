"""Files a cloud drive keeps only a placeholder of on this disk.

A synced folder may hold a file by name alone: its contents stay with the drive until something reads it, and
reading it fetches all of it. What runs unattended reads only what is already here (`in_cloud` says which is not),
so a night's work never downloads footage or fills the disk.

What does bring one down on purpose (`fetch`: `media scout`, a run whose plan says `fetch_cloud`) can give its
space back once done with it: `evict`, on macOS, asks the drive to keep the contents again and leave the name.
Only a file the caller brought down is given back.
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


# Bringing a file down

#: How much of a file is read at a time to bring it down, in bytes.
CHUNK = 8 << 20
#: What `fetch` says of a file that was on this disk already: not brought down by the caller, so not theirs to give
#: back.
ALREADY = "it was on this disk already"


def fetch(path: str | Path, *, keep_free: float = 0.0) -> tuple[bool, str]:
    """Bring a file kept only in the cloud down to this disk, by reading it through: the drive fetches what is read.
    Not when doing so would leave less than `keep_free` bytes free. Whether it is here now, and why not; a file that
    was here already is here with `ALREADY` said, as it was not brought down by this."""
    import shutil

    target = Path(path).expanduser()
    if not target.is_file():
        return False, f"{target} is not a file"
    if not in_cloud(target):
        return True, ALREADY
    size = target.stat().st_size
    free = shutil.disk_usage(target.parent).free
    if free - size < keep_free:
        return False, (f"bringing it down ({size / 1e9:.1f} GB) would leave {max(0.0, free - size) / 1e9:.0f} GB "
                       f"free, under the {keep_free / 1e9:.0f} GB to keep")
    try:
        with open(target, "rb") as stream:
            while stream.read(CHUNK):
                pass
    except OSError as error:
        return False, f"it could not be read: {error.strerror or error}"
    if in_cloud(target):
        return False, "it was read, but the drive keeps it only in the cloud still"
    return True, ""


# Giving a file's space back

#: What gives a file's contents back to the drive it is synced with (Foundation's `evictUbiquitousItem`), run with
#: `swift` and the paths: the file stays listed, its bytes go. It prints the paths it could not give back.
EVICT = """
import Foundation
var failed = false
for path in CommandLine.arguments.dropFirst() {
    do {
        try FileManager.default.evictUbiquitousItem(at: URL(fileURLWithPath: path))
    } catch {
        FileHandle.standardError.write("\\(path): \\(error.localizedDescription)\\n".data(using: .utf8)!)
        failed = true
    }
}
exit(failed ? 1 : 0)
"""
#: How long giving a file back may take, in seconds: the first run of `swift` compiles the few lines above.
EVICT_WAIT = 180.0


def evicting() -> tuple[list[str] | None, str]:
    """How to give files back on this machine, and why not when it cannot: `(["xcrun", "swift"], "")`, or
    `(None, why)` anywhere but macOS, or on a Mac without its developer tools (where asking for `swift` would open
    an installer instead of running)."""
    import shutil
    import subprocess
    import sys

    if sys.platform != "darwin":
        return None, "giving files back to a cloud drive is done on macOS only"
    if not shutil.which("xcrun") or not shutil.which("xcode-select"):
        return None, "this Mac has no xcrun to run swift with"
    try:
        tools = subprocess.run(["xcode-select", "-p"], capture_output=True, text=True, timeout=10)
    except (OSError, subprocess.SubprocessError) as error:
        return None, f"xcode-select could not be run: {error}"
    if tools.returncode != 0:
        return None, "this Mac has no developer tools for swift (xcode-select --install puts them in)"
    return ["xcrun", "swift"], ""


def evict(path: str | Path, *, runner: list[str] | None = None) -> tuple[bool, str]:
    """Give a downloaded file's space back to the cloud drive it is synced with: it stays listed and is downloaded
    again when read. Apple documents it for iCloud Drive; another drive that keeps its files through macOS (a
    File Provider) may accept it or refuse it, and a refusal is said, not raised. Whether that was done, and why
    not. Only for a file the caller brought down itself, that was kept only in the cloud before: one that was
    already here is the person's to keep. Anywhere it cannot be done it does nothing and says why."""
    import subprocess

    from . import scratch

    if runner is None:
        runner, why = evicting()
        if runner is None:
            return False, why
    target = Path(path).expanduser()
    if not target.is_file():
        return False, f"{target} is not a file"
    try:
        with scratch.folder("evict") as folder:
            script = Path(folder) / "evict.swift"
            script.write_text(EVICT, encoding="utf-8")
            done = subprocess.run([*runner, str(script), str(target)], capture_output=True, text=True,
                                  timeout=EVICT_WAIT)
    except (OSError, subprocess.SubprocessError) as error:
        return False, f"swift could not be run: {error}"
    if done.returncode != 0:
        said = (done.stderr or done.stdout).strip().splitlines()
        return False, (said[-1] if said else f"swift ended with {done.returncode}")[:300]
    return True, ""
