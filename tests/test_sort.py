import json
import os
import subprocess

import folder_moves
import lutris_config
import main
import pytest
from conftest import Crash, crash, crash_after, run, tree, write


def sort(plugin, drive, *games):
    return run(plugin.sort_game_folders(str(drive), [{"key": k, "collection": c} for k, c in games]))


def reasons(plugin, drive, *games):
    plan = run(plugin.plan_game_folders(str(drive), [{"key": k, "collection": c} for k, c in games], False, True))
    return [(g["state"], g["reason"]) for g in plan["games"]]


def test_sort(plugin, lutris, quest, add_game, home):
    key, folder, yml = quest
    before = tree(folder)
    main.settings.values["target_history_3000000001"] = json.dumps([{"exe": f"{folder}/old.exe"}])
    other, _, _ = add_game("Other")
    assert sort(plugin, home, (key, "Couch"), (other, "Couch")) == {"success": True, "failed": []}
    new = home / "Games" / "Couch" / "Quest"
    assert tree(new) == before and not folder.exists()
    assert (home / "Games" / "Couch" / "Other").exists()
    assert os.readlink(new / "_prefix/dosdevices/g:") == str(new)
    assert os.readlink(new / "_prefix/dosdevices/c:") == "../drive_c"
    assert lutris.values(yml)["exe"] == f"{new}/Quest/game.exe"
    assert main.settings.values["target_history_3000000001"] == "[]"
    assert reasons(plugin, home, (key, "Couch"))[0][0] == "there"


def test_old_collection_folder_goes_only_when_empty(plugin, add_game, home):
    one, _, _ = add_game("One", parent=home / "Games" / "Old")
    two, _, _ = add_game("Two", parent=home / "Games" / "Old")
    sort(plugin, home, (one, "New"))
    assert (home / "Games" / "Old" / "Two").exists()
    sort(plugin, home, (two, ""))
    assert sorted(os.listdir(home / "Games")) == ["New", "Two"]


def test_nothing_is_replaced(plugin, quest, home):
    key, folder, _ = quest
    write(home / "Games" / "Couch" / "Quest" / "mine")
    assert reasons(plugin, home, (key, "Couch")) == [("blocked", "The destination folder already exists.")]
    result = sort(plugin, home, (key, "Couch"))
    assert result["failed"] == [{"name": "Quest", "reason": "The destination folder already exists."}]
    assert folder.exists() and (home / "Games/Couch/Quest/mine").exists()
    with pytest.raises(folder_moves.FolderError):
        folder_moves.rename_folder(str(folder), str(home / "Games/Couch/Quest"))


def test_collection_named_like_a_game(plugin, add_game, quest, home):
    add_game("Couch")
    assert reasons(plugin, home, (quest[0], "Couch")) == [
        ("blocked", "The destination is inside the folder of Couch.")]


def test_running_game_is_skipped_and_others_go_on(plugin, quest, add_game, home):
    key, folder, _ = quest
    other, _, _ = add_game("Other")
    program = subprocess.Popen(["sh", "-c", "read x"], stdin=subprocess.PIPE, cwd=folder)
    try:
        result = sort(plugin, home, (key, "Couch"), (other, "Couch"))
    finally:
        program.communicate(b"\n")
    assert [f["name"] for f in result["failed"]] == ["Quest"] and "running" in result["failed"][0]["reason"]
    assert folder.exists() and (home / "Games/Couch/Other").exists()


def test_other_drive_behind_a_link(plugin, quest, home, monkeypatch):
    key, folder, _ = quest

    def other_drive(*_):
        raise OSError(18, "Invalid cross-device link")
    monkeypatch.setattr(os, "rename", other_drive)
    assert "on another drive" in sort(plugin, home, (key, "Couch"))["failed"][0]["reason"]
    assert folder.exists() and not (home / "Games" / "Couch").exists()
    assert plugin._folders.journal().entries() == []


def test_failed_lutris_update_moves_the_folder_back(plugin, lutris, quest, home, monkeypatch):
    key, folder, yml = quest
    files, values = tree(folder), lutris.values(yml)
    monkeypatch.setattr(lutris_config, "is_unavailable", lambda _: True)
    assert len(sort(plugin, home, (key, "Couch"))["failed"]) == 1
    assert (tree(folder), lutris.values(yml)) == (files, values)
    assert os.readlink(folder / "_prefix/dosdevices/g:") == str(folder)
    assert not (home / "Games" / "Couch").exists()
    assert plugin._folders.journal().entries() == []


CRASHES = {
    "before renaming": (folder_moves, "rename_folder", crash, False),
    "after renaming": (folder_moves, "rename_folder", crash_after(folder_moves.rename_folder), True),
    "before updating Lutris": (lutris_config, "write_config", crash, True),
    "after updating Lutris": (lutris_config, "write_config", crash_after(lutris_config.write_config), True),
    "before clearing the note": (folder_moves.Journal, "remove", crash, True),
}


@pytest.mark.parametrize("point", CRASHES)
def test_power_loss(plugin, lutris, quest, home, monkeypatch, point):
    key, folder, yml = quest
    before = tree(folder)
    owner, name, replacement, sorted_ = CRASHES[point]
    with monkeypatch.context() as m:
        m.setattr(owner, name, replacement)
        # asyncio would pass it on to the thread that waits, so go around it
        entry = run(plugin.plan_game_folders(str(home), [{"key": key, "collection": "Couch"}], False, True))["games"][0]
        with pytest.raises(Crash):
            plugin._folders._sort_one(entry, str(home / "Games"))
    plugin._folders.finish_interrupted()
    where = home / "Games" / "Couch" / "Quest" if sorted_ else folder
    assert tree(where) == before and folder.exists() != sorted_
    assert os.readlink(where / "_prefix/dosdevices/g:") == str(where)
    assert lutris.values(yml)["exe"] == f"{where}/Quest/game.exe"
    assert plugin._folders.journal().entries() == []


def test_rename_lost_by_a_power_cut(plugin, lutris, quest, home, monkeypatch):
    """The config reached the disk, but the rename didn't."""
    key, folder, yml = quest
    with monkeypatch.context() as m:
        m.setattr(folder_moves.Journal, "remove", crash)
        entry = run(plugin.plan_game_folders(str(home), [{"key": key, "collection": "Couch"}], False, True))["games"][0]
        with pytest.raises(Crash):
            plugin._folders._sort_one(entry, str(home / "Games"))
    new = home / "Games" / "Couch" / "Quest"
    os.rename(new, folder)
    plugin._folders.finish_interrupted()
    assert (new / "Quest" / "game.exe").exists() and not folder.exists()


def test_not_while_copying(plugin, quest, home, monkeypatch):
    monkeypatch.setattr(main.Plugin, "_is_copying", True)
    assert not sort(plugin, home, (quest[0], "Couch"))["success"]


def test_relative_links_out_of_the_folder_still_work(plugin, quest, home):
    key, folder, _ = quest
    write(home / "Shared" / "mods" / "mod")
    (folder / "mods").symlink_to("../../Shared/mods")
    sort(plugin, home, (key, "Couch"))
    assert (home / "Games" / "Couch" / "Quest" / "mods" / "mod").exists()


def test_paths_written_differently_follow(plugin, lutris, quest, home):
    key, _, yml = quest
    data = lutris_config.read_config(str(yml))
    data["game"]["prefix"] = "~/Games//Quest/_prefix"
    lutris_config.write_config(str(yml), data)
    assert sort(plugin, home, (key, "Couch"))["failed"] == []
    assert lutris.values(yml)["prefix"] == f"{home}/Games/Couch/Quest/_prefix"


def test_power_loss_while_changing_a_link(plugin, lutris, quest, home, monkeypatch):
    key, folder, yml = quest
    replace = os.replace
    with monkeypatch.context() as m:
        m.setattr(os, "replace", lambda a, b: crash() if str(a).endswith(".copydeck") else replace(a, b))
        with pytest.raises(Crash):
            sort(plugin, home, (key, "COUCH"))
    plugin._folders.finish_interrupted()
    new = home / "Games" / "COUCH" / "Quest"
    assert lutris.values(yml)["exe"] == f"{new}/Quest/game.exe"
    assert os.readlink(new / "_prefix" / "dosdevices" / "g:") == str(new)
    assert not [p for p in tree(new) if p.endswith(".copydeck")]


def test_games_that_share_a_folder_are_told_apart(plugin, lutris, quest, home):
    key, folder, _ = quest
    game, _ = lutris.add("Launcher", write(folder / "Quest" / "launcher.exe"), folder / "_prefix")
    assert reasons(plugin, home, (key, "A"), (f"native:{game}", "A")) == [
        ("blocked", "Launcher is inside this folder too."), ("blocked", "Quest is inside this folder too.")]
