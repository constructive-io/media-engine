"""What a page's server asks of the desktop it runs on: a folder chosen in the system's own dialog, and a file or a
folder shown in its file manager.

A page in a browser cannot say where a folder is: the browser keeps paths from it. The server runs on the same
machine as the person, so it asks the system for them, where the system has a dialog to ask with. Where it has
none, the page takes a path typed in. Nothing here is needed by anything else, and every program is run with its
arguments as a list: nothing a page sends is ever part of a script.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

#: How long a folder dialog is waited on, in seconds, before it is taken as closed.
PATIENCE = 600


class DesktopError(RuntimeError):
    """The desktop could not be asked, in words."""


def manager() -> str:
    """What the file manager is called here."""
    if sys.platform == "darwin":
        return "Finder"
    if sys.platform.startswith("win"):
        return "File Explorer"
    return "the file manager"


def _chooser(prompt: str) -> list[str] | None:
    """The command that opens the system's folder dialog and prints the folder chosen, or None when there is none."""
    if sys.platform == "darwin" and shutil.which("osascript"):
        said = prompt.replace("\\", " ").replace('"', "'")
        return ["osascript", "-e", "try", "-e", "tell me to activate", "-e", "end try",
                "-e", f'POSIX path of (choose folder with prompt "{said}")']
    if sys.platform.startswith("linux"):
        if shutil.which("zenity"):
            return ["zenity", "--file-selection", "--directory", f"--title={prompt}"]
        if shutil.which("kdialog"):
            return ["kdialog", "--title", prompt, "--getexistingdirectory", str(Path.home())]
    return None


def can_choose() -> bool:
    """Whether this system has a folder dialog the server can open."""
    return _chooser("") is not None


def choose_folder(prompt: str) -> Path | None:
    """Open the system's folder dialog and wait for it: the folder chosen, or None when it was closed without one.
    `DesktopError` when there is no dialog to open here, or it could not be opened."""
    command = _chooser(prompt)
    if command is None:
        raise DesktopError("this system has no folder dialog the page can open: type the folder's path instead")
    try:
        ran = subprocess.run(command, capture_output=True, text=True, timeout=PATIENCE, check=False)
    except subprocess.TimeoutExpired:
        return None
    except OSError as error:
        raise DesktopError(f"the folder dialog could not be opened: {error.strerror or error}") from None
    chosen = ran.stdout.strip()
    if ran.returncode != 0 or not chosen:
        return None   # closed, or cancelled: every one of these dialogs says so with nothing printed
    return Path(chosen)


def reveal(path: str | Path) -> None:
    """Show a file (selected, where the file manager can) or a folder in the system's file manager."""
    path = Path(path)
    if sys.platform == "darwin":
        command = ["open", "-R", str(path)] if path.is_file() else ["open", str(path)]
    elif sys.platform.startswith("win"):
        command = ["explorer", f"/select,{path}"] if path.is_file() else ["explorer", str(path)]
    else:
        opener = shutil.which("xdg-open")
        if not opener:
            raise DesktopError(f"no file manager could be opened here; it is at {path}")
        command = [opener, str(path.parent if path.is_file() else path)]
    try:
        subprocess.Popen(command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # noqa: S603 - a list, never a shell
    except OSError as error:
        raise DesktopError(f"the file manager could not be opened: {error.strerror or error}; it is at {path}") from None
