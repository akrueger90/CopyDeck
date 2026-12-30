"""Copying the whole folder of a Lutris game to another drive.

The game folder is the folder that contains the game's Wine prefix. It is
always copied completely and unchanged.
"""
import json
import os
import re
import shutil
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional

import lutris_config

try:
    import ctypes
except ImportError:  # the Python that Decky comes with may lack parts
    ctypes = None

PARTIAL_SUFFIX = ".copydeck-partial"
INFO_FILE = ".copydeck-partial.json"
CHUNK = 1024 * 1024
# What is redone at the end of an interrupted file, as it may not have reached the drive
RESUME_OVERLAP = 64 * CHUNK


class FolderError(Exception):
    """Something the user has to know about. The text is shown as it is."""


class Cancelled(Exception):
    pass


# ── Paths ─────────────────────────────────────────────────────────────────────

def is_inside(path: str, folder: str) -> bool:
    """Whether path is folder or something in it, seeing through links."""
    path, folder = os.path.realpath(path), os.path.realpath(folder)
    return path == folder or path.startswith(folder.rstrip("/") + "/")


def spellings(folder: str) -> List[str]:
    """The ways in which paths may refer to a folder.

    /home is a link to /var/home on some systems, and configs can hold either.
    """
    found = {folder, os.path.realpath(folder)}
    for path in list(found):
        for a, b in (("/var/home/", "/home/"), ("/home/", "/var/home/")):
            if path.startswith(a) and os.path.realpath(b + path[len(a):]) == os.path.realpath(path):
                found.add(b + path[len(a):])
    return list(found)


def leads_into(values: Dict[str, str], folder: str) -> bool:
    """Whether the paths in a game's settings (see lutris_config.game_values) lead into folder."""
    paths = lutris_config.full_paths(*(values[key] for key in ("exe", "prefix", "working_dir", "args")))
    return any(is_inside(path, folder) for path in paths)


def clean_name(name: str) -> str:
    """A collection's name as a folder name that every kind of drive can store."""
    name = re.sub(r'[\x00-\x1f\x7f/\\:*?"<>|]', "_", name).strip().rstrip(". ")
    return name or "_"


def existing_name(parent: str, name: str) -> str:
    """name, or the folder in parent that differs from it only in upper and lower case."""
    try:
        names = [e.name for e in os.scandir(parent) if e.is_dir()]
    except OSError:
        return name
    if name in names:
        return name
    return next((n for n in sorted(names) if n.casefold() == name.casefold()), name)


def collection_folder_name(base: str, collection: str) -> str:
    """The name of a collection's folder in base, whether or not it is there yet."""
    exact = existing_name(base, collection)
    # A folder made by hand can have characters that CopyDeck itself avoids
    if "/" not in exact and exact not in (".", "..") and os.path.isdir(os.path.join(base, exact)):
        return exact
    return existing_name(base, clean_name(collection))


def destination(base: str, collection: str, game_folder: str) -> str:
    """Where a game folder goes. An empty collection means no collection folder."""
    parent = base
    if collection:
        parent = os.path.join(base, collection_folder_name(base, collection))
    return os.path.join(parent, os.path.basename(game_folder.rstrip("/")))


# ── Finding the game folder ───────────────────────────────────────────────────

def _absolute(path: str) -> str:
    path = os.path.expanduser(path)
    return os.path.normpath(path) if os.path.isabs(path) else ""


def game_paths(game: Dict[str, Any]) -> List[str]:
    """Where a game has files, as far as Lutris knows."""
    # Not every runner has an .exe or a prefix, but they all have paths in the config
    paths = [_absolute(game["exe"]), _absolute(game["prefix_path"]), *game["paths"]]
    if not game["exe"]:
        # The config can't be read, or it doesn't say. Otherwise this may be out of date.
        paths.append(_absolute(game["directory"]))
    return [p for p in paths if p]


def check_folder(folder: str, game: Dict[str, Any], games: List[Dict[str, Any]], keep: Iterable[str]) -> str:
    """Why folder can't be the game folder of game, or "" if it can.

    keep: folders that hold more than games or more than one game, such as the
    home folder and the base folders.
    """
    if not os.path.isdir(folder):
        return "The folder can't be reached."
    if os.path.ismount(folder) or any(is_inside(k, folder) for k in keep):
        return "This folder is meant for more than one game."
    exe = _absolute(game["exe"])
    if not exe or not is_inside(exe, folder):
        return "The game's .exe isn't inside this folder."
    for other in games:
        if other["key"] != game["key"] and any(is_inside(p, folder) for p in game_paths(other)):
            return f"{other['name']} is inside this folder too."
    return ""


def check_replaceable(folder: str, games: List[Dict[str, Any]]) -> str:
    """Why a game folder can't go to folder, replacing what is there, or "" if it can."""
    for game in games:
        paths = game_paths(game)
        if any(is_inside(p, folder) for p in paths):
            return f"{game['name']} uses the destination folder."
        if game["unreadable"] and not paths and os.path.lexists(folder):
            return f"The Lutris config of {game['name']} can't be read, so this folder could be in use."
    return ""


def find_folder(game: Dict[str, Any], games: List[Dict[str, Any]], keep: Iterable[str]) -> Dict[str, str]:
    """The game folder as { folder, problem }.

    With a problem, folder is only a suggestion (or empty) that the user has to confirm.
    """
    exe, prefix = _absolute(game["exe"]), _absolute(game["prefix_path"])
    if not exe:
        return {"folder": "", "problem": "Lutris has no full path to an .exe for this game."}
    if prefix:
        folder = os.path.dirname(prefix)
        problem = check_folder(folder, game, games, keep)
        if not problem:
            return {"folder": folder, "problem": ""}
    else:
        problem = "Lutris has no prefix set for this game."
    # Some games are installed inside of their prefix
    for folder in ([prefix] if prefix else []) + [os.path.dirname(exe)]:
        if not check_folder(folder, game, games, keep):
            return {"folder": folder, "problem": problem}
    return {"folder": "", "problem": problem}


# ── Copying ───────────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Entry:
    kind: str  # "dir", "file" or "link"
    size: int = 0
    mtime: float = 0
    target: str = ""


def scan(folder: str) -> Dict[str, Entry]:
    """Everything in a folder by relative path, parents before their contents."""
    entries: Dict[str, Entry] = {}

    def walk(relative: str) -> None:
        with os.scandir(os.path.join(folder, relative)) as found:
            for item in sorted(found, key=lambda e: e.name):
                path = os.path.join(relative, item.name)
                if path in (INFO_FILE, INFO_FILE + ".tmp"):
                    continue
                info = item.stat(follow_symlinks=False)
                if stat.S_ISLNK(info.st_mode):
                    entries[path] = Entry("link", target=os.readlink(item.path))
                elif stat.S_ISDIR(info.st_mode):
                    entries[path] = Entry("dir")
                    walk(path)
                elif stat.S_ISREG(info.st_mode):
                    entries[path] = Entry("file", info.st_size, info.st_mtime)
                # Sockets and pipes only mean something to running programs

    walk("")
    return entries


def total_size(entries: Dict[str, Entry]) -> int:
    return sum(e.size for e in entries.values())


def outside_target(folder: str, path: str, target: str) -> str:
    """The full path a relative link in folder leads to if that is outside of folder, or ""."""
    if os.path.isabs(target):
        return ""
    folder = os.path.realpath(folder)
    full = os.path.normpath(os.path.join(folder, os.path.dirname(path), target))
    return "" if full == folder or full.startswith(folder + "/") else full


def partial_path(destination_folder: str) -> str:
    return destination_folder + PARTIAL_SUFFIX


def _read_info(folder: str) -> Dict[str, Any]:
    """What CopyDeck noted about an unfinished copy, or {} if folder isn't one."""
    try:
        info = json.loads(Path(folder, INFO_FILE).read_text(encoding="utf-8"))
        return info if isinstance(info, dict) and not os.path.islink(folder) else {}
    except (OSError, ValueError):
        return {}


def _is_own(folder: str, source: str) -> bool:
    """Whether folder is an unfinished copy that CopyDeck made of source."""
    return _read_info(folder).get("source") == os.path.realpath(source)


def unfinished_copy(source: str, destination_folder: str) -> str:
    """The unfinished copy of source that belongs to a destination, or "".

    It has the destination's own name if only the last step was interrupted.
    """
    for folder in (partial_path(destination_folder), destination_folder):
        if _is_own(folder, source):
            return folder
    return ""


def delete_tree(folder: str) -> None:
    if os.path.islink(folder):
        raise FolderError(f"{folder} is a link, so CopyDeck won't delete it.")
    try:
        shutil.rmtree(folder)
    except PermissionError:
        # Things can't be deleted from read-only folders
        os.chmod(folder, 0o700)
        for parent, folders, _ in os.walk(folder):
            for name in folders:
                path = os.path.join(parent, name)
                if not os.path.islink(path):
                    os.chmod(path, 0o700)
        shutil.rmtree(folder)


def _sync(folder: str) -> None:
    """Wait until everything has reached the drive that folder is on."""
    if ctypes is None:
        os.sync()
        return
    fd = os.open(folder, os.O_RDONLY)
    try:
        if ctypes.CDLL(None, use_errno=True).syncfs(fd) != 0:
            error = ctypes.get_errno()
            raise OSError(error, os.strerror(error), folder)
    finally:
        os.close(fd)


class FolderCopy:
    """Copies source to destination, by way of a folder with a name of its own.

    That way a finished folder is never mistaken for an unfinished one, and an
    interrupted copy can be continued.
    """

    def __init__(
        self,
        source: str,
        destination_folder: str,
        progress: Callable[[int, int], None] = lambda copied, total: None,
        checkpoint: Callable[[], None] = lambda: None,
    ):
        self.source = source
        self.destination = destination_folder
        self.partial = partial_path(destination_folder)
        self._progress = progress
        self._checkpoint = checkpoint  # pauses, or raises Cancelled
        self._sources = spellings(source)

    def run(self, overwrite: bool = False) -> None:
        if is_inside(self.destination, self.source) or is_inside(self.source, self.destination):
            raise FolderError("The source and the destination are in each other.")
        entries = scan(self.source)
        if os.path.lexists(self.destination) and not overwrite and not _is_own(self.destination, self.source):
            raise FolderError("The destination folder already exists.")
        # Before anything is deleted
        self._check_space(entries)
        self._prepare(overwrite)
        total = total_size(entries)
        present = scan(self.partial)
        self._remove_extras(entries, present)
        done = self._finished_files(entries, present)
        copied = sum(entries[path].size for path in done)
        self._progress(copied, total)

        for path, entry in entries.items():
            self._checkpoint()
            target = os.path.join(self.partial, path)
            if entry.kind == "dir":
                if os.path.islink(target) or not os.path.isdir(target):
                    _remove(target)
                    os.mkdir(target)
                else:
                    os.chmod(target, 0o700)
            elif entry.kind == "link":
                self._copy_link(path, entry, target)
            elif path not in done:
                copied = self._copy_file(path, entry, copied, total)
        # Last, because a folder may be read-only
        for path, entry in reversed(entries.items()):
            if entry.kind == "dir":
                _copy_attributes(os.path.join(self.source, path), os.path.join(self.partial, path))
        self._checkpoint()
        self.verify(self.partial)
        _sync(self.partial)
        if scan(self.source) != entries:
            raise FolderError("The game's files changed while they were copied.")
        self._checkpoint()
        os.rename(self.partial, self.destination)

    def finish(self) -> None:
        """Turn the copy into an ordinary folder. Until then it can be continued."""
        _remove(os.path.join(self.destination, INFO_FILE + ".tmp"))
        _remove(os.path.join(self.destination, INFO_FILE))

    def verify(self, folder: str) -> None:
        """Check that folder has everything that is in the source right now."""
        found = scan(folder)
        for path, entry in scan(self.source).items():
            copy = found.get(path)
            same = copy and copy.kind == entry.kind and copy.size == entry.size
            if same and entry.kind == "link":
                same = copy.target == self._link_target(path, entry)
            if not same:
                raise FolderError(f"The copy is not complete, or the game changed meanwhile: {path}")

    def _prepare(self, overwrite: bool) -> None:
        unfinished = unfinished_copy(self.source, self.destination)
        if unfinished == self.destination:
            if os.path.lexists(self.partial):
                delete_tree(self.partial)
            os.rename(self.destination, self.partial)
        elif os.path.lexists(self.destination):
            if not overwrite:
                raise FolderError("The destination folder already exists.")
            delete_tree(self.destination)
        if not unfinished:
            if os.path.lexists(self.partial):  # left over from another source
                delete_tree(self.partial)
            os.makedirs(self.partial)
            self._write_info()

    def _write_info(self, file: Optional[List[Any]] = None) -> None:
        """Mark the unfinished copy as CopyDeck's own. file: see _identity."""
        info = Path(self.partial, INFO_FILE)
        tmp = Path(f"{info}.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"source": os.path.realpath(self.source), "file": file}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, info)

    def _identity(self, path: str) -> List[Any]:
        """Tells whether a file of the source is still the one that was being copied."""
        info = os.stat(os.path.join(self.source, path))
        return [path, info.st_size, info.st_mtime_ns, info.st_ctime_ns]

    def _remove_extras(self, entries: Dict[str, Entry], present: Dict[str, Entry]) -> None:
        """Remove what the game had when the copy was interrupted, but doesn't have any more."""
        for path in [p for p in present if p not in entries]:
            target = os.path.join(self.partial, path)
            if os.path.lexists(target):
                os.chmod(os.path.dirname(target), 0o700)
                _remove(target)
            del present[path]

    @staticmethod
    def _finished_files(entries: Dict[str, Entry], present: Dict[str, Entry]) -> set:
        # The time is set after a file is complete, so it tells finished files
        # from those that only have the right size. Some drives round it.
        return {
            path for path, copy in present.items()
            if copy.kind == "file" and path in entries and entries[path].kind == "file"
            and copy.size == entries[path].size and abs(copy.mtime - entries[path].mtime) <= 2
        }

    def _check_space(self, entries: Dict[str, Entry]) -> None:
        unfinished = unfinished_copy(self.source, self.destination)
        present = scan(unfinished) if unfinished else {}
        reused = sum(min(present[path].size, e.size) for path, e in entries.items() if path in present)
        extras = sum(e.size for path, e in present.items() if path not in entries)
        needed = total_size(entries) - reused
        parent = os.path.dirname(self.destination)
        while not os.path.isdir(parent):
            parent = os.path.dirname(parent)
        free = shutil.disk_usage(parent).free + extras
        for folder in (self.partial, self.destination):
            if folder != unfinished and os.path.isdir(folder) and not os.path.islink(folder):
                free += total_size(scan(folder))  # will be deleted
        if needed > free:
            raise FolderError(f"Not enough space: {_gigabytes(needed)} needed, {_gigabytes(free)} free.")

    def _link_target(self, path: str, entry: Entry) -> str:
        """Links into the game folder have to lead into the copy, and all others where they led."""
        for source in self._sources:
            if entry.target == source or entry.target.startswith(source + "/"):
                return self.destination + entry.target[len(source):]
        return outside_target(self.source, path, entry.target) or entry.target

    def _copy_link(self, path: str, entry: Entry, target: str) -> None:
        wanted = self._link_target(path, entry)
        if os.path.islink(target) and os.readlink(target) == wanted:
            return
        _remove(target)
        try:
            os.symlink(wanted, target)
        except OSError as e:
            raise FolderError(f"This drive can't store links, which Wine prefixes need ({e.strerror}).") from e

    def _copy_file(self, path: str, entry: Entry, copied: int, total: int) -> int:
        source, target = os.path.join(self.source, path), os.path.join(self.partial, path)
        offset = 0
        if os.path.islink(target) or not os.path.isfile(target):
            _remove(target)
        else:
            os.chmod(target, 0o600)
            size = os.path.getsize(target)
            if size <= entry.size:
                offset = max(0, size - RESUME_OVERLAP)
        if entry.size > RESUME_OVERLAP:
            # Only a file this large is ever continued, and only if it didn't change
            identity = self._identity(path)
            if _read_info(self.partial).get("file") != identity:
                offset = 0
                if os.path.lexists(target):
                    _remove(target)
                    _sync(self.partial)  # before the note says that it can be continued
                self._write_info(identity)
        copied += offset
        with open(source, "rb") as read, open(target, "r+b" if offset else "wb") as write:
            read.seek(offset)
            write.seek(offset)
            while True:
                self._checkpoint()
                data = read.read(CHUNK)
                if not data:
                    break
                write.write(data)
                copied += len(data)
                self._progress(copied, total)
            write.truncate()
        _copy_attributes(source, target)
        return copied


def _copy_attributes(source: str, target: str) -> None:
    try:
        shutil.copystat(source, target)
    except OSError:
        # Not every drive can store permissions
        info = os.stat(source)
        os.utime(target, ns=(info.st_atime_ns, info.st_mtime_ns))


def _remove(path: str) -> None:
    if os.path.isdir(path) and not os.path.islink(path):
        delete_tree(path)
    elif os.path.lexists(path):
        os.unlink(path)


def _gigabytes(size: int) -> str:
    return f"{size / 1e9:.1f} GB"
