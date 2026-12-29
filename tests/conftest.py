"""Runs CopyDeck's backend without Decky, on made-up games in a temporary home folder."""
import asyncio
import json
import logging
import os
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

import game_folders  # noqa: E402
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
def plugin(tmp_path, monkeypatch):
    monkeypatch.setattr(decky, "DECKY_PLUGIN_SETTINGS_DIR", str(tmp_path / "settings"))
    for state in ("_copy_progress", "_cancel_flag", "_pause_flag", "_remove_partial_on_cancel"):
        getattr(main.Plugin, state).clear()
    main.Plugin._copy_queue.clear()
    return main.Plugin()


def write(path: Path, content="data"):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)
    return path


def run(coro):
    return asyncio.run(coro)


@pytest.fixture
def drive(tmp_path, monkeypatch):
    """An external drive with collection folders switched on."""
    path = tmp_path / "media" / "DRIVE"
    path.mkdir(parents=True)
    is_mount = os.path.ismount
    monkeypatch.setattr(os.path, "ismount", lambda p: str(p) == str(path) or is_mount(p))
    main.settings.values["lutris_drives"] = json.dumps({str(path): {"base": "", "collections": True}})
    yield path
    main.settings.values.clear()


@pytest.fixture
def add_game(lutris, home):
    """Adds a game in the newer layout (files in a subfolder) or the older one."""
    def add(name="Quest", subfolder=True, parent=None):
        folder = (parent or home / "Games") / name
        exe = write((folder / name if subfolder else folder) / "game.exe", "x" * 1000)
        prefix = folder / "_prefix"
        write(prefix / "drive_c" / "saves" / "slot 1", "saved")
        (prefix / "drive_c" / "empty").mkdir()
        (prefix / "dosdevices").mkdir()
        (prefix / "dosdevices" / "c:").symlink_to("../drive_c")
        (prefix / "dosdevices" / "z:").symlink_to("/")
        (prefix / "dosdevices" / "g:").symlink_to(folder)
        game, yml = lutris.add(name, exe, prefix, working_dir=str(exe.parent), args=f'-data "{folder}/data"')
        return f"native:{game}", folder, yml
    return add


def plan(plugin, drive, key, collection="", **request):
    result = run(plugin.plan_game_folders(str(drive), [{"key": key, "collection": collection, **request}]))
    return result["games"][0]


def transfer(plugin, drive, key, collection="", move=False, **request):
    """Queue one game, run it to its end and return its progress entry."""
    main.Plugin._is_copying = True  # so that queueing doesn't start a thread
    result = run(plugin.queue_game_folders(str(drive), [{"key": key, "collection": collection, **request}], "move" if move else "copy"))
    main.Plugin._is_copying = False
    if not result["success"]:
        return {"status": "refused", "error": result["error"]}
    plugin._run_queue_sync()
    return list(plugin._copy_progress.values())[-1]


def tree(folder):
    return {p: (e.kind, e.size) for p, e in game_folders.scan(str(folder)).items()}


@pytest.fixture
def quest(lutris, add_game):
    key, folder, yml = add_game()
    lutris.add_to_steam(int(key.split(":")[1]))
    return key, folder, yml


class Crash(BaseException):
    """The device losing its power: nothing gets to react to it."""


def crash(*_, **__):
    raise Crash


def crash_after(function):
    def wrapped(*args, **kwargs):
        function(*args, **kwargs)
        raise Crash
    return wrapped
