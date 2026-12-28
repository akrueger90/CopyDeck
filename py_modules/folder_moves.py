"""What moving a game folder needs on top of copying it: knowing whether the
game runs, and a record of the move, so that an interruption can be sorted out
at the next start."""
import json
import os
from pathlib import Path
from typing import Any, Dict, List

from game_folders import FolderError, is_inside, spellings

PREFIX_VARIABLES = (b"WINEPREFIX=", b"STEAM_COMPAT_DATA_PATH=")


def is_in_use(folder: str) -> bool:
    """Whether a program runs from folder, works in it or uses a Wine prefix in it."""
    names = [name.encode() for name in spellings(folder)]

    def inside(path: bytes) -> bool:
        return any(path == name or path.startswith(name + b"/") for name in names)

    for pid in os.listdir("/proc"):
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        for link in ("exe", "cwd"):
            try:
                if inside(os.readlink(f"/proc/{pid}/{link}".encode())):
                    return True
            except OSError:
                pass  # ended, or belongs to someone else
        try:
            arguments = Path("/proc", pid, "cmdline").read_bytes().split(b"\0")
            variables = Path("/proc", pid, "environ").read_bytes().split(b"\0")
        except OSError:
            continue
        prefixes = [v.split(b"=", 1)[1] for v in variables if v.startswith(PREFIX_VARIABLES)]
        if any(map(inside, arguments + prefixes)):
            return True
    return False


def check_removable(folder: str) -> None:
    """Refuse folders whose removal would fail or would reach something else."""
    if os.path.islink(folder):
        raise FolderError("The game folder is a link to another place, so it can't be moved.")
    for parent, folders, _ in os.walk(folder):
        for name in folders:
            if os.path.ismount(os.path.join(parent, name)):
                raise FolderError(f"Another drive is mounted inside the game folder, at {name}.")
    if not os.access(os.path.dirname(folder.rstrip("/")), os.W_OK | os.X_OK):
        raise FolderError("CopyDeck isn't allowed to remove the game from its current place.")


def mount_point(path: str) -> str:
    path = os.path.realpath(path)
    while not os.path.ismount(path):
        path = os.path.dirname(path)
    return path


class Journal:
    """The moves that have started to change something, kept on disk."""

    def __init__(self, path: Path):
        self._path = path

    def entries(self) -> List[Dict[str, Any]]:
        try:
            entries = json.loads(self._path.read_text(encoding="utf-8"))
            return entries if isinstance(entries, list) else []
        except (OSError, ValueError):
            return []

    def add(self, entry: Dict[str, Any]) -> None:
        self._write([*self.entries(), entry])

    def remove(self, entry: Dict[str, Any]) -> None:
        self._write([e for e in self.entries() if e != entry])

    def _write(self, entries: List[Dict[str, Any]]) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(entries, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self._path)
        sync_folder(self._path.parent)


def sync_folder(folder: Any) -> None:
    """Make sure that a file replaced in folder stays replaced after a power cut."""
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def points_into(values: Dict[str, str], folder: str) -> bool:
    return bool(values["exe"]) and is_inside(os.path.expanduser(values["exe"]), folder)
