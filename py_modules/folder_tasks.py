"""Work on the whole folders of Lutris games: planning where they go, copying,
moving and sorting them, and pointing Lutris at them."""
import json
import os
import shutil
import sqlite3
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List

import decky
import folder_moves
import game_folders
import lutris_config
from game_folders import FolderError
from lutris_config import LutrisConfigError

TARGET_HISTORY_MAX = 6  # the same as HISTORY_MAX in backendApi.ts


class FolderTasks:
    """
    library: reads all installed Lutris games, as records with the Steam appids of their shortcuts.
    settings: the plugin's settings.
    emit: sends an event to the frontend, from any thread.
    """

    def __init__(self, library: Callable[[], List[Dict[str, Any]]], settings: Any, emit: Callable[..., None]):
        self._library = library
        self._settings = settings
        self._emit = emit
        self.lock = threading.Lock()  # held while a game folder is copied, moved or cleaned up
        self.moving: List[str] = []  # Steam appids of the shortcuts whose game is being moved right now

    def _drive_settings(self) -> Dict[str, Dict[str, Any]]:
        """Where whole game folders go, by drive: { base, collections }."""
        try:
            stored = json.loads(self._settings.getSetting("lutris_drives", "{}"))
            return stored if isinstance(stored, dict) else {}
        except (TypeError, ValueError):
            return {}

    def base_folder(self, drive: str) -> str:
        """The folder on a drive that holds the game folders, or the collection folders."""
        home = str(Path.home())
        default = "Games" if drive == home else ""
        base = self._drive_settings().get(drive, {}).get("base", default)
        return os.path.join(drive, *(part for part in base.split("/") if part not in ("", ".", "..")))

    def _shared_folders(self) -> List[str]:
        """Folders that can't be the folder of a single game."""
        home = str(Path.home())
        return [home, *(self.base_folder(drive) for drive in {home, *self._drive_settings()})]

    def list_games(self) -> List[Dict[str, Any]]:
        """All installed Lutris games as { key, name, appids, folder, problem, place }.
        With a problem, folder is only a suggestion, or empty. place is a folder of
        the game in any case, to tell which drive it is on."""
        games, keep = self._library(), self._shared_folders()
        return [
            {
                "key": g["key"], "name": g["name"], "appids": g["appids"],
                **game_folders.find_folder(g, games, keep),
                "place": os.path.expanduser(g["install_dir"]),
            }
            for g in games
        ]

    def collection_folders(self, drive: str) -> List[str]:
        """Names of the folders in a drive's base folder that aren't game folders."""
        games, base = self._library(), self.base_folder(drive)
        keep = self._shared_folders()
        taken = {os.path.realpath(game_folders.find_folder(g, games, keep)["folder"]) for g in games}
        try:
            return sorted(
                e.name for e in os.scandir(base)
                if e.is_dir() and not e.name.startswith((".", "$"))
                and not e.name.endswith(game_folders.PARTIAL_SUFFIX)
                and os.path.realpath(e.path) not in taken
            )
        except OSError:
            return []

    def plan(
        self, drive: str, requests: List[Dict[str, Any]], action: str = "copy", with_sizes: bool = False
    ) -> Dict[str, Any]:
        """
        Work out where games would go on a drive, without changing anything.
        requests: { key, collection, folder }. collection is the name of the
          collection folder, "" for none. folder is only set if the user picked one.
          skip: the user doesn't want this game, so it doesn't take up its destination.
        Returns { games: [{ key, name, folder, destination, state, reason, size, needed }], free }.
        needed is the size without what is at the destination already.
        action: "copy", "move" or "sort". Sorting never replaces or continues anything.
        state: "ready", "resume" (continues an unfinished copy), "exists" (needs
          overwriting), "there" (nothing to do) or "blocked", with a reason for
          the last three.
        """
        games, keep = self._library(), self._shared_folders()
        base = self.base_folder(drive)
        planned = [self._plan_one(r, base, games, keep) for r in requests]
        seen: Dict[str, str] = {}
        folders = [(g, game_folders.find_folder(g, games, keep)["folder"]) for g in games]
        for skipped, entry in zip((r.get("skip") for r in requests), planned):
            place = entry["destination"].casefold()
            if entry["state"] in ("blocked", "there"):
                continue
            around = next((g["name"] for g, folder in folders if folder and g["key"] != entry["key"]
                           and game_folders.is_inside(entry["destination"], folder)), "")
            if around:
                entry.update(state="blocked", reason=f"The destination is inside the folder of {around}.")
            elif action == "sort" and entry["state"] != "ready":
                entry.update(state="blocked", reason="The destination folder already exists.")
            else:
                try:
                    if action != "copy":
                        folder_moves.check_removable(entry["folder"])
                    # A single copy may be tried anyway. It fails if files change meanwhile.
                    if action != "copy" or len(requests) > 1:
                        folder_moves.check_not_in_use(entry["folder"])
                except FolderError as e:
                    entry.update(state="blocked", reason=str(e))
            if entry["state"] == "blocked" or skipped:
                continue
            if place in seen:
                entry.update(state="blocked", reason=f"{seen[place]} goes to the same folder.")
            seen.setdefault(place, entry["name"])
        if with_sizes:
            for entry in planned:
                if not entry["folder"]:
                    continue
                entry["size"] = self._folder_size(entry["folder"])
                present = {game_folders.unfinished_copy(entry["folder"], entry["destination"])} - {""}
                if entry["state"] == "exists":
                    present.add(entry["destination"])
                entry["needed"] = max(0, entry["size"] - sum(map(self._folder_size, present)))
        try:
            free = shutil.disk_usage(drive).free
        except OSError:
            free = 0
        return {"games": planned, "free": free}

    @staticmethod
    def _folder_size(folder: str) -> int:
        try:
            return game_folders.total_size(game_folders.scan(folder))
        except OSError:
            return 0

    @staticmethod
    def _plan_one(
        request: Dict[str, Any], base: str, games: List[Dict[str, Any]], keep: List[str]
    ) -> Dict[str, Any]:
        game = next((g for g in games if g["key"] == request["key"]), None)
        entry = {
            "key": request["key"], "name": game["name"] if game else "", "folder": "",
            "destination": "", "state": "blocked", "reason": "",
            "size": 0, "needed": 0,
        }
        if not game:
            return {**entry, "reason": "Lutris doesn't have this game any more."}
        folder = os.path.normpath(request["folder"]) if request.get("folder") else ""
        if folder:
            problem = game_folders.check_folder(folder, game, games, keep)
        else:
            found = game_folders.find_folder(game, games, keep)
            folder, problem = found["folder"], found["problem"]
        entry["folder"] = folder
        if problem:
            return {**entry, "reason": problem}
        destination = game_folders.destination(base, request.get("collection") or "", folder)
        entry["destination"] = destination
        if os.path.lexists(destination) and os.path.realpath(destination) == os.path.realpath(folder):
            return {**entry, "state": "there", "reason": "The game is already there."}
        if game_folders.is_inside(destination, folder) or game_folders.is_inside(folder, destination):
            return {**entry, "reason": "The source and the destination are in each other."}
        unfinished = game_folders.unfinished_copy(folder, destination)
        if unfinished and (unfinished == destination or not os.path.lexists(destination)):
            return {**entry, "state": "resume"}
        if os.path.lexists(destination):
            problem = game_folders.check_replaceable(destination, games)
            if problem:
                return {**entry, "reason": problem}
            if os.path.islink(destination) or not os.path.isdir(destination):
                return {**entry, "reason": "The destination exists and isn't a folder."}
            return {**entry, "state": "exists", "reason": "The destination folder already exists."}
        return {**entry, "state": "ready"}

    def transfer(self, job: Dict[str, Any], progress: Dict[str, Any], checkpoint: Callable[[], None]) -> None:
        """Copy or move one game folder. progress is what the user sees of it.
        checkpoint pauses, or raises game_folders.Cancelled."""
        move = job["action"] == "move"

        def in_use() -> None:
            if move:
                folder_moves.check_not_in_use(job["folder"])

        copy = game_folders.FolderCopy(
            job["folder"], job["destination"],
            progress=lambda copied, total: progress.update(copied=copied, total=total),
            checkpoint=checkpoint,
        )
        stage = "Moving..." if move else "Copying..."
        switched = False
        with self.lock:
            try:
                progress.update(status="copying", stage=stage)
                game = self._check_job(job)
                if move:
                    folder_moves.check_removable(job["folder"])
                    # Launches have to be blocked before looking for a running game
                    self._set_moving(game["appids"])
                in_use()
                copy.run(overwrite=job["overwrite"])
                in_use()
                # From here on it is too late to cancel
                progress.update(status="copying", stage="Updating Lutris...", done=False)
                record = self._record("move", game, job["folder"], job["destination"])
                if move:
                    self.journal().add(record)
                try:
                    self._point_lutris_at(game, job["folder"], job["destination"])
                except Exception:
                    if move:
                        self.journal().remove(record)
                    raise
                switched = True
                copy.finish()
                if move:
                    self._forget_old_targets(game, job["folder"])
                    progress.update(stage="Removing the original...")
                    if self._remove_original(record):
                        self.journal().remove(record)
                    else:
                        progress["warning"] = f"Some old files couldn't be removed: {job['folder']}"
                else:
                    self._remember_old_target(game, job["folder"])
                progress.update(status="done", stage="Done", done=True)
                decky.logger.info(f"CopyDeck game folder: {job['folder']} -> {job['destination']} OK")
            except game_folders.Cancelled:
                progress.update(status="cancelled", stage="Cancelled", done=True)
            except Exception as e:
                decky.logger.warning(f"CopyDeck game folder {job['folder']} -> {job['destination']}: {e!r}")
                # An unfinished move stays in the journal and is completed later
                where = "Lutris uses the new folder now, but not everything could be finished." if switched \
                    else "The game stays where it is."
                progress.update(status="error", stage="Error", done=True, error=f"{where} {e}")
            finally:
                self._set_moving([])
                if switched:
                    self._emit("lutris_paths_changed", game["appids"])

    def sort(self, drive: str, requests: List[Dict[str, Any]]) -> List[Dict[str, str]]:
        """
        Rename game folders within a drive, for example into collection folders,
        and point Lutris at them. Returns the games that stay where they are, as
        [{ name, reason }].
        """
        plan = self.plan(drive, requests, "sort")
        failed: List[Dict[str, str]] = []
        changed: List[str] = []
        with self.lock:
            for request, entry in zip(requests, plan["games"]):
                if entry["state"] != "ready":
                    failed.append({"name": entry["name"], "reason": entry["reason"]})
                    continue
                try:
                    changed += self._sort_one(entry, self.base_folder(drive))
                except Exception as e:
                    decky.logger.warning(f"CopyDeck: could not sort {entry}: {e!r}")
                    failed.append({"name": entry["name"], "reason": str(e)})
                finally:
                    self._set_moving([])
        self._emit("lutris_paths_changed", changed)
        return failed

    def _sort_one(self, entry: Dict[str, Any], base: str) -> List[str]:
        """Rename one game folder. Returns the appids of its shortcuts."""
        folder, destination = entry["folder"], entry["destination"]
        game = next(g for g in self._library() if g["key"] == entry["key"])
        self._set_moving(game["appids"])
        folder_moves.check_not_in_use(folder)
        record = {**self._record("sort", game, folder, destination), "base": base}
        self.journal().add(record)
        try:
            folder_moves.keep_outside_links(folder)
            folder_moves.rename_folder(folder, destination)
            try:
                folder_moves.retarget_links(destination, folder, destination)
                self._point_lutris_at(game, folder, destination)
            except Exception:
                folder_moves.rename_folder(destination, folder)
                folder_moves.retarget_links(folder, destination, folder)
                raise
        except Exception:
            folder_moves.remove_empty_parents(destination, base)
            if os.path.isdir(folder):
                self.journal().remove(record)
            raise
        self._finish_sorting(record)
        return game["appids"]

    def _finish_sorting(self, record: Dict[str, Any]) -> None:
        self._forget_old_targets(record["game"], record["folder"])
        folder_moves.remove_empty_parents(record["folder"], record["base"])
        self.journal().remove(record)

    def _finish_interrupted_sorting(self, record: Dict[str, Any]) -> None:
        folder, destination, game = record["folder"], record["destination"], record["game"]
        if not os.path.ismount(record["mount"]):
            return  # the drive isn't connected
        values = lutris_config.game_values(lutris_config.read_config(game["yml_path"]))
        uses_old, uses_new = (folder_moves.points_into(values, f) for f in (folder, destination))
        if uses_new and os.path.isdir(folder) and not os.path.lexists(destination):
            folder_moves.rename_folder(folder, destination)
        if (uses_old or uses_new) and os.path.isdir(destination) and not os.path.lexists(folder):
            folder_moves.retarget_links(destination, folder, destination)
            if uses_old:
                self._point_lutris_at(game, folder, destination)
            self._finish_sorting(record)
            decky.logger.info(f"CopyDeck: finished the interrupted sorting {folder} -> {destination}")
        else:
            if uses_old and os.path.isdir(folder):
                folder_moves.retarget_links(folder, destination, folder)
            self.journal().remove(record)

    def _set_moving(self, appids: List[str]) -> None:
        if appids != self.moving:
            self.moving = appids
            self._emit("lutris_moving", appids)

    @staticmethod
    def journal() -> folder_moves.Journal:
        return folder_moves.Journal(Path(decky.DECKY_PLUGIN_SETTINGS_DIR) / "game_folder_moves.json")

    @staticmethod
    def _record(action: str, game: Dict[str, Any], folder: str, destination: str) -> Dict[str, Any]:
        """What the journal keeps to complete a move after an interruption."""
        return {
            "action": action, "game": game, "folder": folder, "destination": destination,
            "mount": folder_moves.mount_point(folder),
        }

    @staticmethod
    def _remove_original(record: Dict[str, Any]) -> bool:
        """Remove the original after a move. Returns whether nothing is left of it."""
        try:
            game_folders.delete_tree(record["folder"])
            return True
        except (OSError, FolderError) as e:
            decky.logger.warning(f"CopyDeck: could not remove {record['folder']}: {e}")
            return False

    def finish_interrupted(self) -> None:
        """Complete what was interrupted after it began to change things."""
        with self.lock:
            for record in self.journal().entries():
                try:
                    if record["action"] == "sort":
                        self._finish_interrupted_sorting(record)
                    elif self._finish_interrupted_move(record):
                        self.journal().remove(record)
                except Exception as e:
                    decky.logger.warning(f"CopyDeck: could not sort out the move of {record}: {e!r}")

    def _finish_interrupted_move(self, record: Dict[str, Any]) -> bool:
        """Returns whether nothing more has to be done, now or later."""
        folder, destination = record["folder"], record["destination"]
        values = lutris_config.game_values(lutris_config.read_config(record["game"]["yml_path"]))
        if not folder_moves.points_into(values, destination):
            return True  # Lutris uses the original or something else, so nothing may be removed
        if not os.path.isdir(destination) or not os.path.ismount(record["mount"]):
            return False  # a drive isn't connected
        copy = game_folders.FolderCopy(folder, destination)
        if os.path.isdir(folder):
            try:
                if game_folders.leads_into(values, folder):
                    raise FolderError("the settings in Lutris still lead into it")
                copy.verify(destination)
            except FolderError as e:
                decky.logger.warning(f"CopyDeck: leaving {folder} as it is after an interrupted move: {e}")
                copy.finish()
                return True
            if folder_moves.is_in_use(folder) or not self._remove_original(record):
                return False
        self._forget_old_targets(record["game"], folder)
        copy.finish()
        decky.logger.info(f"CopyDeck: finished the interrupted move {folder} -> {destination}")
        return True

    def _target_history(self, appid: str) -> List[Dict[str, Any]]:
        try:
            history = json.loads(self._settings.getSetting(f"target_history_{appid}", "[]"))
            return [h for h in history if isinstance(h, dict)]
        except (TypeError, ValueError):
            return []

    def _remember_old_target(self, game: Dict[str, Any], old: str) -> None:
        """Add the paths a game had before to its target history (see TargetSnapshot
        in backendApi.ts), so that the user can switch back to them."""
        snapshot = {
            "exe": game["exe"], "startDir": "", "launchOptions": "",
            "isLutris": True, "lutrisId": game["id"], "lutrisPgaDb": game["pga_db"],
            "lutrisYmlPath": game["yml_path"], "lutrisInstallDir": old,
            "lutrisPrefixPath": game["prefix_path"], "lutrisArgs": game["args"],
            "lutrisWorkingDir": game["working_dir"],
        }
        for appid in game["appids"]:
            history = [h for h in self._target_history(appid) if h.get("exe") != game["exe"]]
            self._settings.setSetting(f"target_history_{appid}", json.dumps([snapshot, *history][:TARGET_HISTORY_MAX]))

    def _forget_old_targets(self, game: Dict[str, Any], old: str) -> None:
        """Remove the entries of the target history that lead into a folder that is gone."""
        names = game_folders.spellings(old)
        for appid in game["appids"]:
            history = self._target_history(appid)
            kept = [
                h for h in history
                if not any(
                    lutris_config.moved_path(str(h.get(key, "")).strip('"'), name, name)
                    for key in ("exe", "lutrisInstallDir", "lutrisPrefixPath") for name in names
                )
            ]
            if kept != history:
                self._settings.setSetting(f"target_history_{appid}", json.dumps(kept))

    def _check_job(self, job: Dict[str, Any]) -> Dict[str, Any]:
        """The game of a job. Things may have changed while it was in the queue."""
        if not os.path.isdir(job["drive"]) or not (
            os.path.ismount(job["drive"]) or job["drive"] == str(Path.home())
        ):
            raise FolderError("The drive isn't connected.")
        games = self._library()
        base = self.base_folder(job["drive"])
        # Only the source is taken from this plan; the destination was agreed on
        entry = self._plan_one(
            {"key": job["key"], "folder": job["folder"]}, base, games, self._shared_folders())
        game = next((g for g in games if g["key"] == job["key"]), None)
        if not game or not entry["destination"]:
            raise FolderError(entry["reason"])
        problem = game_folders.check_replaceable(job["destination"], games)
        if problem:
            raise FolderError(problem)
        return game

    @staticmethod
    def _point_lutris_at(game: Dict[str, Any], old: str, new: str) -> None:
        """Change every path into the old game folder. On failure nothing is changed."""
        before = lutris_config.read_config(game["yml_path"])
        after = lutris_config.relocate_config(before, game_folders.spellings(old), new)
        if game_folders.leads_into(lutris_config.game_values(after), old):
            raise FolderError("Lutris couldn't be pointed at the new folder.")
        try:
            lutris_config.write_config(game["yml_path"], after)
            values = lutris_config.game_values(lutris_config.read_config(game["yml_path"]))
            exe = os.path.expanduser(values["exe"])
            if not game_folders.is_inside(exe, new) or lutris_config.is_unavailable(values):
                raise FolderError("Lutris couldn't be pointed at the new folder.")
        except (FolderError, LutrisConfigError):
            lutris_config.write_config(game["yml_path"], before)
            raise
        # Only used by Lutris to remove a game's files, so not worth failing for
        try:
            lutris_config.move_directory(Path(game["pga_db"]), game["id"], game_folders.spellings(old), new)
        except sqlite3.Error as e:
            decky.logger.warning(f"CopyDeck: could not update the folder of {game['name']} in Lutris: {e}")
