"""Finding, reading and changing the config files of Lutris games.

Lutris keeps one YAML file per game. It wraps long values over several lines
and escapes some characters, so the files have to go through a YAML parser:
matching single lines cuts long paths short. PyYAML is bundled because Decky
doesn't provide it, and it is also what Lutris reads and writes them with.
"""
import os
import re
import shlex
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml


class LutrisConfigError(Exception):
    """A game's config can't be read or changed."""


def locations(home: Path) -> List[Dict[str, Any]]:
    """The Lutris installs to look at, as { games_dir, pga_db, kind }."""
    app = home / ".var" / "app" / "net.lutris.Lutris"
    return [
        _location("flatpak", app / "config" / "lutris", app / "data" / "lutris"),
        _location("native", home / ".config" / "lutris", home / ".local" / "share" / "lutris"),
    ]


def _location(kind: str, config_dir: Path, data_dir: Path) -> Dict[str, Any]:
    # Newer Lutris versions keep the configs in the data folder, unless the
    # older config folder already exists.
    root = config_dir if config_dir.exists() else data_dir
    return {"kind": kind, "games_dir": root / "games", "pga_db": data_dir / "pga.db"}


def read_games(pga_db: Path) -> List[Dict[str, Any]]:
    """All rows of Lutris' games table."""
    # Closing is separate from the transaction that `with con` would handle.
    con = sqlite3.connect(f"{pga_db.absolute().as_uri()}?mode=ro", uri=True, timeout=5)
    try:
        con.row_factory = sqlite3.Row
        return [dict(row) for row in con.execute("SELECT * FROM games")]
    finally:
        con.close()


def move_directory(pga_db: Path, game_id: int, old_dirs: List[str], new_dir: str) -> None:
    """Update the install folder in Lutris' games table, if it was inside of the old one."""
    con = sqlite3.connect(pga_db, timeout=5)
    try:
        with con:
            row = con.execute("SELECT directory FROM games WHERE id = ?", (game_id,)).fetchone()
            directory = row[0] if row else None
            for old in old_dirs:
                moved = moved_path(directory or "", old, new_dir)
                if moved:
                    con.execute("UPDATE games SET directory = ? WHERE id = ?", (moved, game_id))
                    break
    finally:
        con.close()


def find_config(games_dir: Path, game: Dict[str, Any]) -> str:
    """Path of a game's config file, or "" if it isn't certain which one it is."""
    configpath = game.get("configpath")
    if configpath:
        path = games_dir / f"{configpath}.yml"
        return str(path) if path.is_file() else ""
    # Without a recorded name, use the naming scheme "<slug>-<timestamp>.yml".
    # The digits matter: "quest-*" would also match "quest-4-1700000000".
    slug = game.get("slug")
    if not slug or not games_dir.is_dir():
        return ""
    pattern = re.compile(re.escape(slug) + r"-\d+\.yml")
    matches = [p for p in games_dir.iterdir() if pattern.fullmatch(p.name)]
    return str(matches[0]) if len(matches) == 1 else ""


def read_config(yml_path: str) -> Dict[str, Any]:
    try:
        data = yaml.safe_load(Path(yml_path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as e:
        raise LutrisConfigError(f"Can't read the Lutris config: {e}") from e
    if not isinstance(data, dict):
        raise LutrisConfigError("The Lutris config is empty or damaged")
    return data


def write_config(yml_path: str, data: Dict[str, Any]) -> None:
    """Replace a config file in one step, so that it is never half written."""
    tmp = f"{yml_path}.copydeck.tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(yaml.safe_dump(data, default_flow_style=False))
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, yml_path)
        # So that the change is on the drive before any files of the game are removed
        sync_folder(os.path.dirname(yml_path))
    except OSError as e:
        raise LutrisConfigError(f"Can't write the Lutris config: {e}") from e
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def sync_folder(folder: Any) -> None:
    """Make sure that a file replaced in folder stays replaced after a power cut."""
    fd = os.open(folder, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def game_values(data: Dict[str, Any]) -> Dict[str, str]:
    """The settings CopyDeck uses, as strings, with "" for the ones not set."""
    game = data.get("game")
    if not isinstance(game, dict):
        game = {}
    return {
        key: str(game[key]) if game.get(key) is not None else ""
        for key in ("exe", "prefix", "args", "working_dir")
    }


def _words(text: str) -> List[str]:
    """The arguments in a text, and what follows a "=" in them."""
    try:
        words = shlex.split(text)
    except ValueError:
        words = text.split()
    return words + [word.split("=", 1)[1] for word in words if "=" in word]


def full_paths(*texts: str) -> List[str]:
    """The full paths among texts, each of which is a path or holds paths as arguments."""
    found = [os.path.expanduser(part) for text in texts for part in (text, *_words(text))]
    return list(dict.fromkeys(os.path.normpath(path) for path in found if os.path.isabs(path)))


def all_paths(value: Any) -> List[str]:
    """Every full path in a config (or a part of it), whatever the runner calls its settings."""
    if isinstance(value, dict):
        value = list(value.values())
    if isinstance(value, list):
        return [path for item in value for path in all_paths(item)]
    return full_paths(value) if isinstance(value, str) else []


def moved_path(path: str, old_dir: str, new_dir: str) -> Optional[str]:
    """`path` with `old_dir` replaced by `new_dir`, or None if it isn't inside it."""
    old_dir = old_dir.rstrip("/")
    if not old_dir or not (path == old_dir or path.startswith(old_dir + "/")):
        return None
    return new_dir.rstrip("/") + path[len(old_dir):]


def is_unavailable(game: Dict[str, Any]) -> bool:
    """Whether a game can't start because its .exe or its prefix can't be reached.

    False whenever that isn't certain, because the answer is used to block
    launches. `game` needs exe and prefix as set in the config.
    """
    paths = [os.path.expanduser(p) for p in (game["exe"], game["prefix"]) if p]
    # Lutris resolves relative paths in ways that depend on its version
    if not game["exe"] or not all(os.path.isabs(p) for p in paths):
        return False
    return any(_is_missing(p) for p in paths)


def _is_missing(path: str) -> bool:
    try:
        os.stat(path)
        return False
    except PermissionError:
        return False
    except OSError:
        pass
    # Like Lutris, accept a path that differs only in upper and lower case
    current = "/"
    for part in Path(path).parts[1:]:
        try:
            names = os.listdir(current)
        except PermissionError:
            return False
        except OSError:
            return True
        if part not in names:
            part = next((n for n in names if n.lower() == part.lower()), "")
            if not part:
                return True
        current = os.path.join(current, part)
    return False


def relocate_config(data: Dict[str, Any], old_dirs: List[str], new_dir: str) -> Dict[str, Any]:
    """relocate for a whole config. In its arguments, a space can end a path."""
    after = relocate(data, old_dirs, new_dir)
    game = after.get("game")
    args = game.get("args") if isinstance(game, dict) else None
    if isinstance(args, str):
        # Outside of quotes each word is on its own, unlike in "/Games/Quest 2"
        words = re.split(r"""("(?:\\.|[^"\\])*"|'[^']*'|(?<!\\)\s+)""", args)
        game["args"] = "".join(_relocate_text(word, old_dirs, new_dir) for word in words)
    return after


def relocate(value: Any, old_dirs: List[str], new_dir: str) -> Any:
    """A copy of a config (or a part of it) in which every path inside one of
    old_dirs points into new_dir, also within longer texts such as arguments."""
    if isinstance(value, dict):
        return {k: relocate(v, old_dirs, new_dir) for k, v in value.items()}
    if isinstance(value, list):
        return [relocate(v, old_dirs, new_dir) for v in value]
    if not isinstance(value, str):
        return value
    value = _relocate_text(value, old_dirs, new_dir)
    whole = os.path.expanduser(value)
    if os.path.isabs(whole):
        # Written in a way that a comparison of the text would miss, such as
        # with "..", or leading there through a link
        for path in (os.path.normpath(whole), os.path.realpath(whole)):
            for old in old_dirs:
                moved = moved_path(path, old, new_dir)
                if moved:
                    return moved
    return value


def _relocate_text(text: str, old_dirs: List[str], new_dir: str) -> str:
    for old in sorted(old_dirs, key=len, reverse=True):
        # Arguments may hold Windows paths, such as Z:\home\user\Games
        for sep in ("/", "\\"):
            text = re.sub(_pattern(old, sep), lambda _: new_dir.replace("/", sep), text)
    return text


def _pattern(folder: str, sep: str) -> str:
    """Matches a folder in a longer text, also with doubled separators or "~"."""
    between = re.escape(sep) + "+"

    def joined(path: str) -> str:
        return between.join(re.escape(part) for part in path.strip("/").split("/"))

    start = re.escape(sep) + joined(folder)
    in_home = moved_path(folder, os.path.expanduser("~"), "~")
    if in_home and sep == "/":
        start = f"(?:{start}|{joined(in_home)})"
    # "\\ " is a space in a longer name
    return r"(?<![\w./\\~-])" + start + r"(?=/|\\(?!\s)|[\"']|\Z)"
