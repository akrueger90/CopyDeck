import asyncio
import json
import os
import subprocess
import threading

import drive_watch
import folder_moves
import game_folders
import lutris_config
import main
import pytest
from conftest import Crash, crash, crash_after, run, transfer, tree, write
from game_folders import INFO_FILE, FolderCopy


def history():
    return [json.loads(v) for k, v in main.settings.values.items() if k.startswith("target_history_")]


def test_move(plugin, lutris, quest, drive, home):
    key, folder, yml = quest
    before = tree(folder)
    main.settings.values["target_history_3000000001"] = json.dumps(
        [{"exe": f"{folder}/old.exe"}, {"exe": "/elsewhere/game.exe"}])
    assert transfer(plugin, drive, key, "COUCH", move=True)["status"] == "done"
    new = drive / "COUCH" / "Quest"
    assert tree(new) == before
    assert not folder.exists() and folder.parent.exists()
    assert lutris.values(yml)["exe"] == f"{new}/Quest/game.exe"
    assert not (new / INFO_FILE).exists()
    assert history() == [[{"exe": "/elsewhere/game.exe"}]]
    assert plugin._folders.journal().entries() == []
    # And back again
    assert transfer(plugin, home, key, move=True)["status"] == "done"
    assert tree(folder) == before and not new.exists()
    assert lutris.values(yml)["exe"] == f"{folder}/Quest/game.exe"


def test_overwriting_move(plugin, quest, drive):
    key, folder, _ = quest
    before = tree(folder)
    write(drive / "Quest" / "old file")
    assert transfer(plugin, drive, key, move=True, overwrite=True)["status"] == "done"
    assert tree(drive / "Quest") == before


def crash_during_removal(folder):
    names = sorted(os.listdir(folder))
    game_folders.shutil.rmtree(os.path.join(folder, names[0]))
    raise Crash


CRASHES = {
    "while copying": (FolderCopy, "_copy_file", crash_after(FolderCopy._copy_file), False),
    "before the check": (FolderCopy, "verify", crash, False),
    "after copying": (FolderCopy, "run", crash_after(FolderCopy.run), False),
    "after noting the move": (folder_moves.Journal, "add", crash_after(folder_moves.Journal.add), False),
    "after updating Lutris": (lutris_config, "write_config", crash_after(lutris_config.write_config), True),
    "before removing": (game_folders, "delete_tree", crash, True),
    "while removing": (game_folders, "delete_tree", crash_during_removal, True),
    "before clearing the note": (folder_moves.Journal, "remove", crash, True),
}


@pytest.mark.parametrize("point", CRASHES)
def test_power_loss(plugin, lutris, quest, drive, monkeypatch, point):
    key, folder, yml = quest
    before = tree(folder)
    owner, name, replacement, moved = CRASHES[point]
    with monkeypatch.context() as m:
        m.setattr(owner, name, replacement)
        with pytest.raises(Crash):
            transfer(plugin, drive, key, move=True)

    plugin._folders.finish_interrupted()
    where = drive / "Quest" if moved else folder
    assert tree(where) == before
    assert lutris.values(yml)["exe"] == f"{where}/Quest/game.exe"
    assert folder.exists() != moved
    assert plugin._folders.journal().entries() == []
    assert not (where / INFO_FILE).exists()
    if not moved:
        assert transfer(plugin, drive, key, move=True)["status"] == "done"
        assert tree(drive / "Quest") == before and not folder.exists()


def test_recovery_waits_for_the_drive(plugin, quest, drive, monkeypatch):
    key, folder, _ = quest
    with monkeypatch.context() as m:
        m.setattr(game_folders, "delete_tree", crash)
        with pytest.raises(Crash):
            transfer(plugin, drive, key, move=True)
    os.rename(drive / "Quest", drive / "gone")
    plugin._folders.finish_interrupted()
    assert folder.exists() and len(plugin._folders.journal().entries()) == 1
    os.rename(drive / "gone", drive / "Quest")
    plugin._folders.finish_interrupted()
    assert not folder.exists() and plugin._folders.journal().entries() == []


def test_recovery_keeps_files_the_copy_lacks(plugin, quest, drive, monkeypatch):
    key, folder, _ = quest
    with monkeypatch.context() as m:
        m.setattr(game_folders, "delete_tree", crash)
        with pytest.raises(Crash):
            transfer(plugin, drive, key, move=True)
    write(folder / "_prefix" / "new save")
    plugin._folders.finish_interrupted()
    assert (folder / "_prefix" / "new save").exists() and (folder / "Quest" / "game.exe").exists()


def test_failed_lutris_update_keeps_the_original(plugin, lutris, quest, drive, monkeypatch):
    key, folder, yml = quest
    files, values = tree(folder), lutris.values(yml)
    monkeypatch.setattr(lutris_config, "is_unavailable", lambda _: True)
    assert transfer(plugin, drive, key, move=True)["status"] == "error"
    assert (tree(folder), lutris.values(yml), plugin._folders.journal().entries()) == (files, values, [])


def test_drive_that_fails_keeps_the_original(plugin, lutris, quest, drive, monkeypatch):
    key, folder, yml = quest
    files, values = tree(folder), lutris.values(yml)
    monkeypatch.setattr(game_folders, "_sync", lambda _: (_ for _ in ()).throw(OSError(5, "Input/output error")))
    assert transfer(plugin, drive, key, move=True)["status"] == "error"
    assert (tree(folder), lutris.values(yml)) == (files, values)


def test_save_written_during_the_move_keeps_the_original(plugin, quest, drive, monkeypatch):
    key, folder, _ = quest
    save = folder / "_prefix/drive_c/saves/slot 1"
    # Same size, so only the time tells
    monkeypatch.setattr(game_folders, "_sync", lambda _: (write(save, "SAVED"), os.utime(save, (1, 1))))
    result = transfer(plugin, drive, key, move=True)
    assert "changed while" in result["error"]
    assert save.read_text() == "SAVED"


def test_original_that_cannot_be_removed(plugin, lutris, quest, drive, monkeypatch):
    key, folder, yml = quest
    with monkeypatch.context() as m:
        m.setattr(game_folders.shutil, "rmtree", lambda _: (_ for _ in ()).throw(OSError(16, "Busy")))
        result = transfer(plugin, drive, key, move=True)
    assert result["status"] == "done" and str(folder) in result["warning"]
    assert lutris.values(yml)["exe"] == f"{drive}/Quest/Quest/game.exe"
    plugin._folders.finish_interrupted()
    assert not folder.exists()


@pytest.mark.parametrize("how", ["cwd", "prefix", "argument"])
def test_running_game_is_not_moved(plugin, quest, drive, how):
    key, folder, _ = quest
    program = subprocess.Popen(
        ["sh", "-c", "read x", str(folder / "Quest" / "game.exe") if how == "argument" else ""],
        stdin=subprocess.PIPE, cwd=folder if how == "cwd" else "/",
        env={"WINEPREFIX": str(folder / "_prefix")} if how == "prefix" else {},
    )
    try:
        result = transfer(plugin, drive, key, move=True)
        assert result["status"] == "refused" and "running" in result["error"] and folder.exists()
        assert not (drive / "Quest.copydeck-partial").exists()
        assert transfer(plugin, drive, key)["status"] == "done"  # copying is fine
    finally:
        program.communicate(b"\n")


def test_game_is_blocked_only_while_it_moves(plugin, quest, drive, monkeypatch):
    seen = []
    monkeypatch.setattr(plugin._folders, "_emit", lambda *event: seen.append(event))
    transfer(plugin, drive, quest[0], move=True)
    assert seen == [("lutris_moving", ["3000000001"]), ("lutris_moving", []), ("lutris_paths_changed", ["3000000001"])]


def test_linked_folder_is_not_moved(plugin, lutris, home, drive):
    real = home / "Elsewhere" / "Quest"
    write(real / "game.exe")
    (real / "_prefix").mkdir()
    (home / "Games").mkdir()
    (home / "Games" / "Quest").symlink_to(real)
    game, _ = lutris.add("Quest", home / "Games/Quest/game.exe", home / "Games/Quest/_prefix")
    assert "is a link" in transfer(plugin, drive, f"native:{game}", move=True)["error"]
    assert (real / "game.exe").exists()


def test_several_games_go_one_after_another(plugin, lutris, quest, add_game, drive):
    key, folder, yml = quest
    other, other_folder, _ = add_game("Other")
    main.Plugin._is_copying = True
    run(plugin.queue_game_folders(str(drive), [{"key": key, "collection": "A"}, {"key": other, "collection": "B"}], "move"))
    main.Plugin._is_copying = False
    (folder / "_prefix").rename(folder / "gone")  # the first one fails, the second goes on
    plugin._run_queue_sync()
    assert [p["status"] for p in plugin._copy_progress.values()] == ["error", "done"]
    assert folder.exists() and not other_folder.exists() and (drive / "B" / "Other").exists()


def test_running_game_that_started_while_queued(plugin, quest, drive, monkeypatch):
    monkeypatch.setattr(folder_moves, "is_in_use", lambda _, answers=iter([False, False, True]): next(answers))
    result = transfer(plugin, drive, quest[0], move=True)
    assert "running" in result["error"] and quest[1].exists()


def test_interrupted_move_forgets_the_old_place(plugin, quest, drive, monkeypatch):
    key, folder, _ = quest
    main.settings.values["target_history_3000000001"] = json.dumps(
        [{"exe": f"{folder}/old.exe"}, {"exe": "/elsewhere/game.exe"}])
    with monkeypatch.context() as m:
        m.setattr(lutris_config, "write_config", crash_after(lutris_config.write_config))
        with pytest.raises(Crash):
            transfer(plugin, drive, key, move=True)
    plugin._folders.finish_interrupted()
    assert not folder.exists() and history() == [[{"exe": "/elsewhere/game.exe"}]]


def test_original_stays_while_anything_in_lutris_leads_there(plugin, lutris, quest, drive, monkeypatch):
    key, folder, yml = quest
    with monkeypatch.context() as m:
        m.setattr(game_folders, "delete_tree", crash)
        with pytest.raises(Crash):
            transfer(plugin, drive, key, move=True)
    data = lutris_config.read_config(str(yml))
    data["game"]["prefix"] = f"{folder}/_prefix"
    lutris_config.write_config(str(yml), data)
    plugin._folders.finish_interrupted()
    assert (folder / "_prefix").exists()


def test_move_with_a_prefix_written_differently(plugin, lutris, quest, drive, home):
    key, folder, yml = quest
    data = lutris_config.read_config(str(yml))
    data["game"]["prefix"] = "~/Games//Quest/_prefix"
    lutris_config.write_config(str(yml), data)
    assert transfer(plugin, drive, key, move=True)["status"] == "done"
    assert lutris.values(yml)["prefix"] == f"{drive}/Quest/_prefix"


def test_drive_changes_are_passed_on_while_a_game_is_moved(plugin, monkeypatch):
    events, passed_on, recovered = [], threading.Event(), threading.Event()
    monkeypatch.setattr(main.Plugin, "_emit", lambda self, *event: events.append(event))
    monkeypatch.setattr(main.Plugin, "_watch_drives", lambda self: asyncio.sleep(0))
    monkeypatch.setattr(plugin._folders.journal().__class__, "entries", lambda self: recovered.set() or [])

    def watch(on_change, stop):
        for _ in range(3):
            on_change()
        passed_on.set()
    monkeypatch.setattr(drive_watch, "watch", watch)

    with plugin._folders.lock:
        asyncio.run(plugin._main())
        assert passed_on.wait(5) and len(events) == 3 and not recovered.is_set()
    assert recovered.wait(5)
    asyncio.run(plugin._unload())


def test_resumed_move_of_a_changed_large_file(plugin, quest, drive, monkeypatch):
    monkeypatch.setattr(game_folders, "RESUME_OVERLAP", 64)
    key, folder, _ = quest
    big = write(folder / "big.pak", "A" * 1000)
    os.utime(big, (1.7e9, 1.7e9))
    with monkeypatch.context() as m:
        m.setattr(FolderCopy, "verify", crash)
        with pytest.raises(Crash):
            transfer(plugin, drive, key, move=True)
    big.write_text("B" * 1000)
    assert transfer(plugin, drive, key, move=True)["status"] == "done"
    assert (drive / "Quest" / "big.pak").read_text() == "B" * 1000 and not folder.exists()


def test_every_target_in_the_old_folder_is_forgotten(plugin, quest, drive):
    key, folder, _ = quest
    kept = {"exe": "/usr/bin/lutris", "lutrisInstallDir": "/elsewhere"}
    main.settings.values["target_history_3000000001"] = json.dumps([
        {"exe": "/usr/bin/lutris", "lutrisInstallDir": f"{folder}/Quest"}, kept,
        {"exe": "/elsewhere/game.exe", "lutrisPrefixPath": f"{folder}/_prefix"},
    ])
    assert transfer(plugin, drive, key, move=True)["status"] == "done"
    assert history() == [[kept]]


def test_move_that_fails_after_changing_lutris_is_completed_later(plugin, quest, drive, monkeypatch):
    def fail(_):
        raise OSError("broken")
    key, folder, _ = quest
    before = tree(folder)
    with monkeypatch.context() as m:
        m.setattr(FolderCopy, "finish", fail)
        progress = transfer(plugin, drive, key, move=True)
    assert progress["status"] == "error" and progress["error"].startswith("Lutris uses the new folder now")
    assert tree(folder) == before
    plugin._folders.finish_interrupted()
    assert tree(drive / "Quest") == before and not folder.exists()
