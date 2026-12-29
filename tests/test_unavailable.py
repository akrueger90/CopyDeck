import asyncio
import shutil
import threading

import drive_watch
import lutris_config
import main
import pytest
from conftest import write


def unavailable(exe, prefix=""):
    return lutris_config.is_unavailable({"exe": str(exe), "prefix": str(prefix)})


def test_exe_and_prefix_both_count(tmp_path):
    exe, prefix = write(tmp_path / "Quest" / "quest.exe"), tmp_path / "Quest" / "_prefix"
    prefix.mkdir()
    assert not unavailable(exe, prefix)
    assert not unavailable(exe)
    assert unavailable(exe, tmp_path / "gone")
    assert unavailable(tmp_path / "gone" / "quest.exe", prefix)


@pytest.mark.parametrize("exe", ["", "quest.exe"])
def test_never_unavailable_when_unsure(exe, tmp_path):
    assert not unavailable(exe, tmp_path / "gone")


def test_differences_in_case_are_accepted(tmp_path):
    write(tmp_path / "Quest" / "Bin" / "Quest.EXE")
    assert not unavailable(tmp_path / "quest" / "bin" / "quest.exe")


def test_games_are_reported_by_steam_appid(plugin, lutris, home, tmp_path):
    drive = tmp_path / "drive"
    here, _ = lutris.add("Here", write(home / "here.exe"))
    away, _ = lutris.add("Away", write(drive / "away.exe"))
    broken, yml = lutris.add("Broken", drive / "broken.exe")
    yml.write_text("game: [unclosed")
    lutris.add_to_steam(here, away, broken)

    check = lambda: asyncio.run(plugin.get_unavailable_games())
    assert check() == []
    shutil.rmtree(drive)
    assert check() == [str(3000000000 + away)]


@pytest.mark.parametrize("options, exe", [
    ("lutris:rungame/quest", '"lutris"'),
    ("LC_ALL=C.UTF-8 %command% run net.lutris.Lutris lutris:rungameid/{}", '"/usr/bin/flatpak"'),
])
def test_kinds_of_shortcuts(plugin, lutris, options, exe):
    game, _ = lutris.add("Quest", "/gone/quest.exe")
    lutris.add_to_steam(game, options=options, exe=exe)
    assert asyncio.run(plugin.get_unavailable_games()) == [str(3000000000 + game)]


def test_shared_slug_flags_nothing(plugin, lutris, home):
    lutris.add("Quest", "/gone/quest.exe", timestamp=1800000000)
    here, _ = lutris.add("Quest", write(home / "quest.exe"))
    lutris.add_to_steam(here, options="lutris:rungame/quest")
    assert asyncio.run(plugin.get_unavailable_games()) == []


def test_nothing_is_flagged_without_lutris_support(plugin, lutris, monkeypatch):
    game, _ = lutris.add("Quest", "/gone/quest.exe")
    lutris.add_to_steam(game)
    monkeypatch.setitem(main.settings.values, "lutris_support", "false")
    assert asyncio.run(plugin.get_unavailable_games()) == []


def test_watch_reports_waking_up(monkeypatch):
    stop, asleep = threading.Event(), iter([0, 0, 0, 60, 60, 60, 60])
    monkeypatch.setattr(drive_watch, "RESUME_CHECK_SECONDS", 0.01)
    monkeypatch.setattr(drive_watch, "_time_asleep", lambda: next(asleep, 60))
    calls = []

    def changed():
        calls.append(1)
        stop.set()

    thread = threading.Thread(target=drive_watch.watch, args=(changed, stop), daemon=True)
    thread.start()
    thread.join(5)
    assert calls == [1]
