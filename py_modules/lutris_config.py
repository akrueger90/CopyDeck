"""Finding, reading and changing the config files of Lutris games.

Lutris keeps one YAML file per game. It wraps long values over several lines
and escapes some characters, so the files have to go through a YAML parser:
matching single lines cuts long paths short. PyYAML is bundled because Decky
doesn't provide it, and it is also what Lutris reads and writes them with.
"""
import os
import re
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
    except OSError as e:
        raise LutrisConfigError(f"Can't write the Lutris config: {e}") from e
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def game_values(data: Dict[str, Any]) -> Dict[str, str]:
    """The settings CopyDeck uses, as strings, with "" for the ones not set."""
    game = data.get("game")
    if not isinstance(game, dict):
        game = {}
    return {
        key: str(game[key]) if game.get(key) is not None else ""
        for key in ("exe", "prefix", "args", "working_dir")
    }


def moved_path(path: str, old_dir: str, new_dir: str) -> Optional[str]:
    """`path` with `old_dir` replaced by `new_dir`, or None if it isn't inside it."""
    old_dir = old_dir.rstrip("/")
    if not old_dir or not (path == old_dir or path.startswith(old_dir + "/")):
        return None
    return new_dir.rstrip("/") + path[len(old_dir):]
