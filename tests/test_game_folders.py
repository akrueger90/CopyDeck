import asyncio
import json
import os
import shutil

import game_folders
import lutris_config
import main
import pytest
from conftest import write
from folder_tasks import FolderTasks
from game_folders import FolderCopy, FolderError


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


def transfer(plugin, drive, key, collection="", **request):
    """Queue one game, run it to its end and return its progress entry."""
    main.Plugin._is_copying = True  # so that queueing doesn't start a thread
    result = run(plugin.queue_game_folders(str(drive), [{"key": key, "collection": collection, **request}]))
    main.Plugin._is_copying = False
    if not result["success"]:
        return {"status": "refused", "error": result["error"]}
    plugin._run_queue_sync()
    return list(plugin._copy_progress.values())[-1]


def tree(folder):
    return {p: (e.kind, e.size) for p, e in game_folders.scan(str(folder)).items()}


# ── Finding the folder ────────────────────────────────────────────────────────

@pytest.mark.parametrize("subfolder", [True, False])
def test_both_layouts_are_found(plugin, add_game, subfolder):
    _, folder, _ = add_game(subfolder=subfolder)
    game = run(plugin.get_lutris_library())[0]
    assert (game["folder"], game["problem"]) == (str(folder), "")


def test_unclear_folders_are_not_accepted(plugin, lutris, home):
    games = home / "Games"
    write(games / "a" / "a.exe")
    write(games / "b" / "b.exe")
    write(games / "c" / "drive_c" / "c.exe")
    (games / "_prefix").mkdir()
    lutris.add("Shared prefix", games / "a" / "a.exe", games / "_prefix")
    lutris.add("No prefix", games / "b" / "b.exe")
    lutris.add("Inside its prefix", games / "c" / "drive_c" / "c.exe", games / "c")
    lutris.add("Relative", "game.exe", games / "d")
    found = {g["name"]: g for g in run(plugin.get_lutris_library())}
    assert all(g["problem"] for g in found.values())
    assert found["Shared prefix"]["folder"] == str(games / "a")
    assert found["No prefix"]["folder"] == str(games / "b")
    assert found["Inside its prefix"]["folder"] == str(games / "c")
    assert found["Relative"]["folder"] == ""


def test_folder_with_two_games_is_refused(plugin, lutris, home, drive):
    folder = home / "Games" / "Bundle"
    (folder / "_prefix").mkdir(parents=True)
    one, _ = lutris.add("One", write(folder / "one.exe"), folder / "_prefix")
    lutris.add("Two", write(folder / "two.exe"), folder / "_prefix")
    entry = plan(plugin, drive, f"native:{one}", folder=str(folder))
    assert (entry["state"], entry["reason"]) == ("blocked", "Two is inside this folder too.")


def test_confirmed_folder_is_used(plugin, lutris, home, drive):
    folder = home / "Games" / "Native"
    game, yml = lutris.add("Native", write(folder / "bin" / "game"))
    assert plan(plugin, drive, f"native:{game}")["state"] == "blocked"
    assert transfer(plugin, drive, f"native:{game}", folder=str(folder))["status"] == "done"
    assert lutris.values(yml)["exe"] == str(drive / "Native" / "bin" / "game")


# ── Destination ───────────────────────────────────────────────────────────────

@pytest.mark.parametrize("name, folder", [
    ("Couch", "Couch"), ("a/b:c", "a_b_c"), ("..", "_"), ("Dots. ", "Dots"), ("\x07?", "__"), ("  ", "_"),
])
def test_collection_names(name, folder):
    assert game_folders.clean_name(name) == folder


def test_existing_collection_folder_is_reused(plugin, add_game, drive):
    (drive / "COUCH").mkdir()
    key, _, _ = add_game()
    assert plan(plugin, drive, key, "Couch")["destination"] == str(drive / "COUCH" / "Quest")
    assert plan(plugin, drive, key)["destination"] == str(drive / "Quest")


def test_collection_folder_made_by_hand_is_reused(plugin, add_game, drive):
    (drive / "RPG: Old").mkdir()
    key, _, _ = add_game()
    assert plan(plugin, drive, key, "RPG: Old")["destination"] == str(drive / "RPG: Old" / "Quest")
    assert plan(plugin, drive, key, "..")["destination"] == str(drive / "_" / "Quest")


def test_place_of_a_game_without_a_clear_folder(plugin, lutris, add_game):
    _, folder, _ = add_game()
    lutris.add("Launcher", write(folder / "Quest" / "launcher.exe"), folder / "_prefix")
    games = run(plugin.get_lutris_library())
    assert [(g["folder"], g["place"]) for g in games] == [("", str(folder / "Quest"))] * 2


def test_base_folder_stays_on_the_drive(plugin, home):
    main.settings.values["lutris_drives"] = json.dumps({"/d": {"base": "/../x/./y/"}})
    assert plugin._folders.base_folder("/d") == "/d/x/y"
    assert plugin._folders.base_folder(str(home)) == str(home / "Games")
    main.settings.values.clear()


def test_collection_folders_exclude_games(plugin, add_game, drive):
    add_game("Loose", parent=drive)
    add_game("Quest", parent=drive / "COUCH")
    assert run(plugin.get_collection_folders(str(drive))) == ["COUCH"]


def test_two_games_for_one_place(plugin, add_game, drive, home):
    one, _, _ = add_game("Quest")
    two, _, _ = add_game("Quest", parent=home / "Old")
    result = run(plugin.plan_game_folders(str(drive), [{"key": one}, {"key": two}], True))
    assert [g["state"] for g in result["games"]] == ["ready", "blocked"]
    assert result["games"][0]["size"] == 1005


# ── Copying ───────────────────────────────────────────────────────────────────

def test_copy(plugin, lutris, add_game, drive):
    key, folder, yml = add_game()
    before = tree(folder)
    result = transfer(plugin, drive, key, "COUCH")
    new = drive / "COUCH" / "Quest"

    assert (result["status"], result["copied"], result["total"]) == ("done", 1005, 1005)
    assert tree(folder) == before == tree(new)
    assert os.readlink(new / "_prefix/dosdevices/c:") == "../drive_c"
    assert os.readlink(new / "_prefix/dosdevices/z:") == "/"
    assert os.readlink(new / "_prefix/dosdevices/g:") == str(new)
    assert sorted(os.listdir(new)) == ["Quest", "_prefix"]
    assert os.listdir(drive / "COUCH") == ["Quest"]
    assert lutris.values(yml) == {
        "exe": f"{new}/Quest/game.exe", "prefix": f"{new}/_prefix",
        "args": f'-data "{new}/data"', "working_dir": f"{new}/Quest",
    }


def test_install_folder_in_lutris_follows(plugin, lutris, home, drive):
    folder = home / "Games" / "Quest"
    game, _ = lutris.add("Quest", write(folder / "game.exe"), folder / "_prefix", directory=folder)
    (folder / "_prefix").mkdir()
    transfer(plugin, drive, f"native:{game}")
    assert lutris_config.read_games(lutris.pga_db)[0]["directory"] == str(drive / "Quest")


def test_copy_can_be_switched_back(plugin, lutris, add_game, drive):
    key, folder, _ = add_game()
    lutris.add_to_steam(int(key.split(":")[1]))
    transfer(plugin, drive, key)
    (_, history), = [(k, json.loads(v)) for k, v in main.settings.values.items() if k.startswith("target_history_")]
    assert [(h["exe"], h["lutrisPrefixPath"]) for h in history] == [(f"{folder}/Quest/game.exe", f"{folder}/_prefix")]


def test_existing_folder_needs_overwrite(plugin, add_game, drive):
    key, _, _ = add_game()
    write(drive / "Quest" / "old file")
    assert plan(plugin, drive, key)["state"] == "exists"
    assert transfer(plugin, drive, key)["status"] == "refused"
    assert (drive / "Quest" / "old file").exists()
    assert transfer(plugin, drive, key, overwrite=True)["status"] == "done"
    assert not (drive / "Quest" / "old file").exists()


def test_folder_of_another_game_is_never_overwritten(plugin, add_game, drive):
    key, _, _ = add_game()
    add_game(parent=drive)
    assert "uses the destination" in plan(plugin, drive, key)["reason"]
    assert transfer(plugin, drive, key, overwrite=True)["status"] == "refused"


def interrupt(monkeypatch, name):
    """Make the drive disappear while a file is being copied."""
    original = FolderCopy._copy_file

    def fail(self, path, entry, copied, total):
        if path.endswith(name):
            write(game_folders.Path(self.partial, path), "x" * 10)
            raise OSError(5, "Input/output error")
        return original(self, path, entry, copied, total)
    monkeypatch.setattr(FolderCopy, "_copy_file", fail)


def test_interrupted_copy_is_continued(plugin, lutris, add_game, drive, monkeypatch):
    key, folder, yml = add_game()
    config = yml.read_text()
    with monkeypatch.context() as m:
        interrupt(m, "slot 1")
        result = transfer(plugin, drive, key)
    assert result["status"] == "error" and "The game stays where it is" in result["error"]
    assert yml.read_text() == config
    assert not (drive / "Quest").exists()

    copied = []
    original = FolderCopy._copy_file
    monkeypatch.setattr(FolderCopy, "_copy_file", lambda s, p, *a: (copied.append(p), original(s, p, *a))[1])
    assert plan(plugin, drive, key)["state"] == "resume"
    sizes = run(plugin.plan_game_folders(str(drive), [{"key": key}], True))["games"][0]
    assert (sizes["size"], sizes["needed"]) == (1005, 0)
    assert transfer(plugin, drive, key)["status"] == "done"
    assert copied == ["_prefix/drive_c/saves/slot 1"]
    assert tree(drive / "Quest") == tree(folder)
    assert (drive / "Quest/_prefix/drive_c/saves/slot 1").read_text() == "saved"


def test_large_file_is_continued_near_its_end(tmp_path, monkeypatch):
    monkeypatch.setattr(game_folders, "RESUME_OVERLAP", 100)
    write(tmp_path / "a" / "big", "0123456789" * 100)
    copy = FolderCopy(str(tmp_path / "a"), str(tmp_path / "b"))
    copy._prepare(False)
    copy._write_info(copy._identity("big"))
    # The last bytes never reached the drive before the interruption. The first
    # ones are only different here to show that they aren't copied again.
    write(tmp_path / "b.copydeck-partial" / "big", "ABCDEFGHIJ" + "0123456789" * 44 + "\0" * 50)
    progress = []
    copy._progress = lambda copied, total: progress.append(copied)
    copy.run()
    assert (tmp_path / "b" / "big").read_text() == "ABCDEFGHIJ" + "0123456789" * 99
    assert progress == [0, 1000]


def test_interruption_after_the_last_step(plugin, add_game, drive, monkeypatch):
    key, folder, _ = add_game()
    with monkeypatch.context() as m:
        m.setattr(FolderTasks, "_point_lutris_at", lambda *a: (_ for _ in ()).throw(OSError("power loss")))
        assert transfer(plugin, drive, key)["status"] == "error"
    assert (drive / "Quest").exists()
    assert plan(plugin, drive, key)["state"] == "resume"
    assert transfer(plugin, drive, key)["status"] == "done"
    assert tree(drive / "Quest") == tree(folder)


def test_unfinished_copy_of_something_else_is_replaced(tmp_path):
    for name in ("a", "c"):
        write(tmp_path / name / name)
    FolderCopy(str(tmp_path / "a"), str(tmp_path / "b"))._prepare(False)
    write(tmp_path / "b.copydeck-partial" / "a")
    FolderCopy(str(tmp_path / "c"), str(tmp_path / "b")).run()
    assert [p for p in os.listdir(tmp_path / "b") if p != game_folders.INFO_FILE] == ["c"]


def test_file_that_changes_meanwhile_is_noticed(tmp_path):
    write(tmp_path / "a" / "save", "old")
    copy = FolderCopy(str(tmp_path / "a"), str(tmp_path / "b"))
    copy._sources = []  # any point after scanning will do
    original = copy._copy_file
    copy._copy_file = lambda *a: (original(*a), write(tmp_path / "a" / "save", "longer"))[0]
    with pytest.raises(FolderError, match="save"):
        copy.run()
    assert not (tmp_path / "b").exists()


def test_read_only_folders(tmp_path):
    write(tmp_path / "a" / "locked" / "file")
    os.chmod(tmp_path / "a" / "locked", 0o500)
    FolderCopy(str(tmp_path / "a"), str(tmp_path / "b")).run()
    assert os.stat(tmp_path / "b" / "locked").st_mode & 0o777 == 0o500
    game_folders.delete_tree(str(tmp_path / "b"))
    assert not (tmp_path / "b").exists()


def test_not_enough_space(plugin, add_game, drive, monkeypatch):
    key, _, _ = add_game()
    monkeypatch.setattr(game_folders.shutil, "disk_usage", lambda _: type("Usage", (), {"free": 10}))
    result = transfer(plugin, drive, key)
    assert result["status"] == "error" and "Not enough space" in result["error"]


def test_drive_removed_while_queued(plugin, add_game, drive, monkeypatch):
    key, _, _ = add_game()
    monkeypatch.setattr(os.path, "ismount", lambda p: False)
    assert "isn't connected" in transfer(plugin, drive, key)["error"]


@pytest.mark.parametrize("remove", [True, False])
def test_cancel(plugin, add_game, drive, monkeypatch, remove):
    key, _, yml = add_game()
    config = yml.read_text()
    original = FolderCopy._copy_file

    def cancel(self, *args):
        copied = original(self, *args)
        job = plugin._current_job
        run(plugin.cancel_job(job, remove_partial=remove))
        return copied
    monkeypatch.setattr(FolderCopy, "_copy_file", cancel)
    removed = []
    monkeypatch.setattr(main.Plugin, "_safe_remove_partial_path", staticmethod(removed.append))
    assert transfer(plugin, drive, key)["status"] == "cancelled"
    assert yml.read_text() == config
    assert removed == ([str(drive / "Quest") + ".copydeck-partial"] if remove else [])


def test_failed_lutris_update_changes_nothing(plugin, lutris, add_game, drive, monkeypatch):
    key, _, yml = add_game()
    before = lutris.values(yml)
    monkeypatch.setattr(main.lutris_config, "is_unavailable", lambda _: True)
    result = transfer(plugin, drive, key)
    assert result["status"] == "error"
    assert lutris.values(yml) == before


# ── Lutris paths ──────────────────────────────────────────────────────────────

def test_relocate():
    olds, new = ["/home/u/Games/Quest", "/var/home/u/Games/Quest"], "/media/D/Quest"
    config = {"game": {
        "exe": "/home/u/Games/Quest/a.exe",
        "prefix": "/var/home/u/Games/Quest",
        "args": r'-x "Z:\home\u\Games\Quest\data" --dir=/home/u/Games/Quest/d',
        "other": "/home/u/Games/Quest 2/a.exe",
        "nested": "/mnt/home/u/Games/Quest/a",
        "number": 3,
    }, "list": [{"exe": "/home/u/Games/Quest/b.exe"}]}
    assert main.lutris_config.relocate(config, olds, new) == {"game": {
        "exe": "/media/D/Quest/a.exe",
        "prefix": "/media/D/Quest",
        "args": r'-x "Z:\media\D\Quest\data" --dir=/media/D/Quest/d',
        "other": "/home/u/Games/Quest 2/a.exe",
        "nested": "/mnt/home/u/Games/Quest/a",
        "number": 3,
    }, "list": [{"exe": "/media/D/Quest/b.exe"}]}


def test_home_that_is_a_link(tmp_path, monkeypatch):
    # /home -> /var/home, as on Bazzite
    real = {"/home": "/var/home"}
    monkeypatch.setattr(os.path, "realpath", lambda p: str(p).replace("/home", real["/home"], 1)
                        if str(p).startswith("/home/") else str(p))
    assert sorted(game_folders.spellings("/home/u/G")) == ["/home/u/G", "/var/home/u/G"]
    assert sorted(game_folders.spellings("/var/home/u/G")) == ["/home/u/G", "/var/home/u/G"]


@pytest.mark.parametrize("text, moved", [
    ("-d /home/u/Games/Quest -x", "-d /media/D/Quest -x"),
    ('-d "/home/u/Games/Quest 2/x" /home/u/Games/Quest', '-d "/home/u/Games/Quest 2/x" /media/D/Quest'),
    ("--dir=/home/u//Games/Quest/d", "--dir=/media/D/Quest/d"),
    ("/home/u/Games/Quest\\ 2/x -y", "/home/u/Games/Quest\\ 2/x -y"),
    ("-d ~/Games/Quest -x", "-d /media/D/Quest -x"),
])
def test_relocate_arguments(monkeypatch, text, moved):
    monkeypatch.setenv("HOME", "/home/u")
    config = {"game": {"exe": "/home/u/Games/Quest/a.exe", "args": text}}
    after = lutris_config.relocate_config(config, ["/home/u/Games/Quest"], "/media/D/Quest")
    assert after["game"] == {"exe": "/media/D/Quest/a.exe", "args": moved}


def set_values(yml, **values):
    data = lutris_config.read_config(str(yml))
    data["game"].update(values)
    lutris_config.write_config(str(yml), data)


@pytest.mark.parametrize("written", ["~/Games/{}", "{home}//Games/{}", "{home}/Games/../Games/{}", "{home}/Link/{}"])
def test_paths_written_differently_follow(plugin, lutris, add_game, home, drive, written):
    key, folder, yml = add_game()
    (home / "Link").symlink_to(home / "Games")
    path = lambda inner: written.format(inner, home=home)
    set_values(yml, prefix=path("Quest/_prefix"), working_dir=path("Quest/Quest"))
    assert transfer(plugin, drive, key)["status"] == "done"
    values = lutris.values(yml)
    assert values["prefix"] == f"{drive}/Quest/_prefix"
    assert values["working_dir"] == f"{drive}/Quest/Quest"


def test_game_is_not_left_between_two_folders(plugin, lutris, add_game, drive, monkeypatch):
    key, folder, yml = add_game()
    config = yml.read_text()
    relocate = lutris_config.relocate_config

    def without_prefix(data, *args):
        after = relocate(data, *args)
        after["game"]["prefix"] = data["game"]["prefix"]
        return after
    monkeypatch.setattr(lutris_config, "relocate_config", without_prefix)
    assert "couldn't be pointed" in transfer(plugin, drive, key)["error"]
    assert yml.read_text() == config


def test_overwriting_checks_the_space_first(plugin, add_game, drive, monkeypatch):
    key, _, _ = add_game()
    write(drive / "Quest" / "old file", "x" * 500)
    free = lambda size: monkeypatch.setattr(
        game_folders.shutil, "disk_usage", lambda _: type("Usage", (), {"free": size}))
    free(400)
    assert "Not enough space" in transfer(plugin, drive, key, overwrite=True)["error"]
    assert (drive / "Quest" / "old file").exists()
    free(600)  # enough together with what the old folder takes up
    assert transfer(plugin, drive, key, overwrite=True)["status"] == "done"
    assert not (drive / "Quest" / "old file").exists()


def test_folder_of_a_game_with_a_broken_config_is_kept(plugin, lutris, add_game, drive):
    key, _, _ = add_game()
    exe = write(drive / "Quest" / "game.exe")
    _, broken = lutris.add("Quest", exe, directory=drive / "Quest")
    broken.write_text("{broken")
    assert plan(plugin, drive, key)["reason"] == "Quest uses the destination folder."
    assert transfer(plugin, drive, key, overwrite=True)["status"] == "refused" and exe.exists()


def test_nothing_is_replaced_while_a_game_cannot_be_located(plugin, lutris, add_game, drive):
    key, _, _ = add_game()
    write(drive / "Quest" / "game.exe", "of the other game")
    _, broken = lutris.add("Lost", drive / "Quest" / "game.exe")
    broken.write_text("{broken")
    assert "Lost can't be read" in plan(plugin, drive, key)["reason"]
    assert transfer(plugin, drive, key, overwrite=True)["status"] == "refused"
    assert transfer(plugin, drive, key, "Couch")["status"] == "done"


def test_unfinished_copy_beside_an_existing_folder(plugin, add_game, drive):
    key, folder, _ = add_game()
    copy = FolderCopy(str(folder), str(drive / "Quest"))
    copy._prepare(False)
    write(drive / "Quest" / "mine")
    assert plan(plugin, drive, key)["state"] == "exists"
    assert transfer(plugin, drive, key)["status"] == "refused" and (drive / "Quest" / "mine").exists()
    assert transfer(plugin, drive, key, overwrite=True)["status"] == "done"
    assert tree(drive / "Quest") == tree(folder)
    assert not os.path.lexists(copy.partial)


def test_relative_links_out_of_the_folder_still_work(plugin, add_game, home, drive):
    key, folder, _ = add_game()
    write(home / "Shared" / "mods" / "mod")
    (folder / "mods").symlink_to("../../Shared/mods")
    assert transfer(plugin, drive, key, "Couch")["status"] == "done"
    assert (drive / "Couch" / "Quest" / "mods" / "mod").exists()
    assert os.readlink(drive / "Couch/Quest/_prefix/dosdevices/c:") == "../drive_c"


def test_unwanted_game_leaves_its_place_to_another(plugin, add_game, home, drive):
    one, _, _ = add_game("Quest")
    two, _, _ = add_game("quest", parent=home / "Other")
    states = lambda skip: [g["state"] for g in run(plugin.plan_game_folders(
        str(drive), [{"key": one, "collection": "", "skip": skip}, {"key": two, "collection": ""}]))["games"]]
    assert states(False) == ["ready", "blocked"]
    assert states(True) == ["ready", "ready"]


def interrupt_at_the_end(plugin, drive, key, monkeypatch):
    def fail(*_):
        raise OSError("unplugged")
    with monkeypatch.context() as m:
        m.setattr(FolderCopy, "verify", fail)
        assert transfer(plugin, drive, key)["status"] == "error"


def test_large_file_that_changed_is_not_continued(plugin, add_game, drive, monkeypatch):
    monkeypatch.setattr(game_folders, "RESUME_OVERLAP", 64)
    key, folder, _ = add_game()
    big = write(folder / "big.pak", "A" * 1000)
    os.utime(big, (1.7e9, 1.7e9))
    interrupt_at_the_end(plugin, drive, key, monkeypatch)
    big.write_text("B" * 1000)
    assert transfer(plugin, drive, key)["status"] == "done"
    assert (drive / "Quest" / "big.pak").read_text() == "B" * 1000


def test_removed_files_do_not_come_back(plugin, add_game, drive, monkeypatch):
    key, folder, _ = add_game()
    write(folder / "mods" / "old.dll")
    write(folder / "Quest" / "patch.dll")
    interrupt_at_the_end(plugin, drive, key, monkeypatch)
    shutil.rmtree(folder / "mods")
    (folder / "Quest" / "patch.dll").unlink()
    (drive / "Quest.copydeck-partial" / "Quest").chmod(0o500)
    assert transfer(plugin, drive, key)["status"] == "done"
    assert tree(drive / "Quest") == tree(folder)


def test_games_without_an_exe_are_protected(plugin, lutris, add_game, drive):
    key, folder, _ = add_game()
    rom = write(drive / "Quest" / "other.rom")
    lutris.add("Rom", "", main_file=str(rom))
    entry = plan(plugin, drive, key)
    assert (entry["state"], entry["reason"]) == ("blocked", "Rom uses the destination folder.")
    lutris.add("Inside", "", args=f"--rom={folder}/x.rom")
    assert plan(plugin, drive, key, folder=str(folder))["reason"] == "Inside is inside this folder too."


def test_nothing_is_replaced_while_a_config_is_missing(plugin, add_game, drive):
    key, _, _ = add_game()
    _, _, yml = add_game("Other", parent=drive)
    yml.unlink()
    write(drive / "Quest" / "file")
    assert "The Lutris config of Other can't be read" in plan(plugin, drive, key)["reason"]


def test_failure_after_lutris_was_changed_is_told_apart(plugin, lutris, add_game, drive, monkeypatch):
    def fail(_):
        raise OSError("broken")
    monkeypatch.setattr(FolderCopy, "finish", fail)
    key, _, yml = add_game()
    progress = transfer(plugin, drive, key)
    assert progress["status"] == "error" and progress["error"].startswith("Lutris uses the new folder now")
    assert lutris.values(yml)["exe"].startswith(str(drive))
