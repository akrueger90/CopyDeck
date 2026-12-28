import asyncio
import sqlite3

import lutris_config
import pytest
from conftest import write

LONG = "A Game With A Name That Is Long Enough To Be Wrapped By Lutris"


def run(coro):
    return asyncio.run(coro)


def copy(plugin, game, src, dst, prefix="", prefix_dst="", copy_game=True):
    """Run one Lutris copy to its end and return its progress entry."""
    info = run(plugin.get_lutris_game_info(str(game)))
    job = {
        "job_id": "job", "op": "lutris", "src_dir": str(src), "dst_dir": str(dst), "name": "Game",
        "lutris_id": info["id"], "pga_db": info["pga_db"], "yml_path": info["yml_path"],
        "prefix_path": str(prefix), "dst_prefix_dir": str(prefix_dst),
        "copy_game": copy_game, "conflict_mode": "skip",
    }
    plugin._copy_progress["job"] = {"copied": 0, "total": 0, "done": False, "error": None}
    plugin._execute_lutris_copy_sync(job)
    return plugin._copy_progress["job"]


def test_copy_keeps_the_subfolder_of_the_exe(plugin, lutris, home, tmp_path):
    src, dst = home / "Games" / "Quest", tmp_path / "drive" / "Quest"
    exe = write(src / "Quest" / "bin" / "quest.exe")
    game, yml = lutris.add("Quest", exe, working_dir=str(exe.parent))

    assert copy(plugin, game, src, dst)["status"] == "done"
    values = lutris.values(yml)
    assert values["exe"] == str(dst / "Quest" / "bin" / "quest.exe")
    assert values["working_dir"] == str(dst / "Quest" / "bin")


def test_copying_only_the_prefix_leaves_the_exe_alone(plugin, lutris, home, tmp_path):
    src = home / "Games" / "Quest"
    exe, prefix = write(src / "quest.exe"), src / "_prefix"
    write(prefix / "user.reg")
    game, yml = lutris.add("Quest", exe, prefix)

    result = copy(plugin, game, src, tmp_path / "x", prefix, tmp_path / "prefixes", copy_game=False)
    assert result["status"] == "done"
    assert lutris.values(yml)["exe"] == str(exe)
    assert lutris.values(yml)["prefix"] == str(tmp_path / "prefixes" / "_prefix")


def test_failed_lutris_update_is_reported(plugin, lutris, home, tmp_path):
    src = home / "Games" / "Quest"
    game, yml = lutris.add("Quest", write(src / "quest.exe"))
    yml.write_text("game: [unclosed")

    result = copy(plugin, game, src, tmp_path / "drive" / "Quest")
    assert result["status"] == "error"
    assert "Lutris still uses the old location" in result["error"]
    assert yml.read_text() == "game: [unclosed"


def test_files_found_away_from_the_path_in_lutris(plugin, lutris, home, tmp_path):
    src, dst = home / "Games" / "Quest", tmp_path / "drive" / "Quest"
    write(src / "bin" / "quest.exe")
    game, yml = lutris.add("Quest", "/gone/Quest/bin/quest.exe")

    assert copy(plugin, game, src, dst)["status"] == "done"
    assert lutris.values(yml)["exe"] == str(dst / "bin" / "quest.exe")


def test_long_and_special_names_survive(plugin, lutris, home, tmp_path):
    name = f"{LONG}: Übergröße™ #1 'x'"
    src, dst = home / "Games" / name, tmp_path / "drive" / name
    exe = write(src / name / "start game.exe")
    game, yml = lutris.add("Quest", exe)
    assert "\n " in yml.read_text().split("exe:")[1], "the path should be wrapped, or this tests nothing"

    assert run(plugin.get_lutris_game_info(str(game)))["exe"] == str(exe)
    assert copy(plugin, game, src, dst)["status"] == "done"
    assert lutris.values(yml)["exe"] == str(dst / name / "start game.exe")


def test_each_game_gets_its_own_config(plugin, lutris, home):
    lutris.add("Quest 4", home / "four.exe", timestamp=1)
    game, yml = lutris.add("Quest", home / "one.exe", timestamp=2)

    info = run(plugin.get_lutris_game_info(str(game)))
    assert info["yml_path"] == str(yml)
    assert info["exe"] == str(home / "one.exe")
    assert run(plugin.get_lutris_game_info("slug:quest"))["id"] == game


@pytest.mark.parametrize("others, found", [(0, True), (1, False)])
def test_config_without_a_recorded_name(plugin, lutris, home, others, found):
    lutris.add("Quest 4", home / "four.exe")
    game, yml = lutris.add("Quest", home / "one.exe")
    for i in range(others):
        write(lutris.games_dir / f"quest-{i}.yml")
    with sqlite3.connect(lutris.pga_db) as con:
        con.execute("UPDATE games SET configpath = NULL")

    assert run(plugin.get_lutris_game_info(str(game)))["yml_path"] == (str(yml) if found else "")


def test_older_config_folder_wins_if_it_exists(home):
    native = lambda: next(loc for loc in lutris_config.locations(home) if loc["kind"] == "native")
    assert native()["games_dir"] == home / ".local/share/lutris/games"
    (home / ".config" / "lutris").mkdir(parents=True)
    assert native()["games_dir"] == home / ".config/lutris/games"


def test_only_installed_games_are_listed(plugin, lutris, home):
    lutris.add("Here", home / "a.exe")
    lutris.add("Gone", home / "b.exe", installed=0)
    assert [g["name"] for g in run(plugin.get_lutris_installed_games())] == ["Here"]


def test_set_target_changes_only_what_is_given(plugin, lutris, home):
    game, yml = lutris.add("Quest", home / "old.exe", home / "_prefix", args="-windowed")
    result = run(plugin.update_lutris_paths("", game, str(yml), "/new", "", "/new/sub/quest.exe"))
    assert result == {"success": True}
    assert lutris.values(yml) == {
        "exe": "/new/sub/quest.exe", "prefix": str(home / "_prefix"), "args": "-windowed", "working_dir": "",
    }


def test_moved_path_matches_whole_folder_names():
    assert lutris_config.moved_path("/g/Quest/a", "/g/Quest", "/n/Q") == "/n/Q/a"
    assert lutris_config.moved_path("/g/Quest 2/a", "/g/Quest", "/n/Q") is None
