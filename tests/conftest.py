"""Runs CopyDeck's backend without Decky, on made-up games in a temporary home folder."""
import logging
import sqlite3
import struct
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT), str(ROOT / "py_modules")]


class FakeSettings:
    def __init__(self, **_):
        self.values = {}

    def read(self):
        pass

    def getSetting(self, key, default=None):
        return self.values.get(key, default)

    def setSetting(self, key, value):
        self.values[key] = value


decky = types.ModuleType("decky")
decky.logger = logging.getLogger("decky")
decky.DECKY_PLUGIN_SETTINGS_DIR = "/nonexistent"
decky.DECKY_USER_HOME = "/nonexistent"
sys.modules["decky"] = decky
settings = types.ModuleType("settings")
settings.SettingsManager = FakeSettings
sys.modules["settings"] = settings

import lutris_config  # noqa: E402
import main  # noqa: E402


class Lutris:
    """A native Lutris install with a games table and config files."""

    def __init__(self, home: Path):
        self.data_dir = home / ".local" / "share" / "lutris"
        self.games_dir = self.data_dir / "games"
        self.games_dir.mkdir(parents=True)
        self.pga_db = self.data_dir / "pga.db"
        with sqlite3.connect(self.pga_db) as con:
            con.execute(
                "CREATE TABLE games (id INTEGER PRIMARY KEY, name TEXT, slug TEXT, runner TEXT,"
                " directory TEXT, installed INTEGER, configpath TEXT)"
            )

    def add(self, name, exe, prefix="", directory="", installed=1, timestamp=None, **game):
        timestamp = timestamp or 1700000000 + len(list(self.games_dir.iterdir()))
        slug = name.lower().replace(" ", "-")
        configpath = f"{slug}-{timestamp}"
        values = {"exe": str(exe), **game}
        if prefix:
            values["prefix"] = str(prefix)
        yml = self.games_dir / f"{configpath}.yml"
        lutris_config.write_config(str(yml), {"game": values, "system": {}, "wine": {}})
        with sqlite3.connect(self.pga_db) as con:
            game_id = con.execute(
                "INSERT INTO games (name, slug, runner, directory, installed, configpath) VALUES (?,?,?,?,?,?)",
                (name, slug, "wine", str(directory), installed, configpath),
            ).lastrowid
        return game_id, yml

    def add_to_steam(self, *game_ids, options="lutris:rungameid/{}", exe='"lutris"'):
        """Put games in the Steam library. The appid is 3000000000 plus the Lutris id."""
        entries = b""
        for i, game_id in enumerate(game_ids):
            entries += b"\0%d\0\x02appid\0%s" % (i, struct.pack("<I", 3000000000 + game_id))
            for key, value in (("AppName", "Game"), ("Exe", exe), ("LaunchOptions", options.format(game_id))):
                entries += b"\x01%s\0%s\0" % (key.encode(), value.encode())
            entries += b"\0tags\0\x08\x08"
        path = self.data_dir.parent / "Steam" / "userdata" / "1" / "config" / "shortcuts.vdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"\0shortcuts\0" + entries + b"\x08\x08")

    @staticmethod
    def values(yml):
        return lutris_config.game_values(lutris_config.read_config(str(yml)))


@pytest.fixture
def home(tmp_path, monkeypatch):
    path = tmp_path / "home" / "user"
    path.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: path)
    monkeypatch.setenv("HOME", str(path))
    monkeypatch.setattr(decky, "DECKY_USER_HOME", str(path))
    return path


@pytest.fixture
def lutris(home):
    return Lutris(home)


@pytest.fixture
def plugin():
    for state in ("_copy_progress", "_cancel_flag", "_pause_flag", "_remove_partial_on_cancel"):
        getattr(main.Plugin, state).clear()
    main.Plugin._copy_queue.clear()
    return main.Plugin()


def write(path: Path, content="data"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path
