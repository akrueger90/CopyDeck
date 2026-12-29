import { addEventListener, removeEventListener } from "@decky/api";
import { useEffect, useState } from "react";
import {
  getAllDrives,
  getLutrisLibrary,
  getSetting,
  reloadTargetHistory,
  setSetting,
  type Drive,
  type LutrisLibraryGame,
} from "../utils/backendApi";
import { getCollectionNames } from "./collections";
import { cleanFolderName } from "./folderNames";
import { t } from "./i18n";
import { refreshUnavailable } from "./unavailableGames";

// Copying whole folders of Lutris games: the settings, and what follows from them.

const ENABLED_SETTING = "whole_lutris_folders";
const MOVE_SETTING = "offer_lutris_move";
const DRIVES_SETTING = "lutris_drives"; // also read by the backend

export interface DriveFolders {
  /** Folder on the drive that holds the games, "" for the drive itself */
  base: string;
  /** Whether games go into folders named after their Steam collection */
  collections: boolean;
}

export interface GameFolderSettings {
  enabled: boolean;
  offerMove: boolean;
  drives: Record<string, DriveFolders>;
}

let settings: GameFolderSettings = { enabled: false, offerMove: false, drives: {} };
const listeners = new Set<() => void>();

export const gameFolderSettings = (): GameFolderSettings => settings;

export async function changeGameFolderSettings(change: Partial<GameFolderSettings>): Promise<void> {
  settings = { ...settings, ...change };
  listeners.forEach((listener) => listener());
  if (settings.enabled) readLutrisAppids(); // so that the next game menu knows the games
  await Promise.all([
    setSetting(ENABLED_SETTING, String(settings.enabled)),
    setSetting(MOVE_SETTING, String(settings.offerMove)),
    setSetting(DRIVES_SETTING, JSON.stringify(settings.drives)),
  ]);
}

export function useGameFolderSettings(): GameFolderSettings {
  const [value, setValue] = useState(settings);
  useEffect(() => {
    const update = () => setValue(settings);
    update();
    listeners.add(update);
    return () => void listeners.delete(update);
  }, []);
  return value;
}

/** The settings of a drive. The defaults are the same as in the backend's _base_folder. */
export const driveFolders = (drive: Drive): DriveFolders =>
  settings.drives[drive.path] ?? { base: drive.is_internal ? "Games" : "", collections: false };

export const joinPath = (...parts: string[]): string => parts.filter(Boolean).join("/");

export const folderName = (path: string): string => path.replace(/\/+$/, "").split("/").pop() ?? "";

/** The name of the collection folder a game goes to ("" for none), or null if the user has to choose. */
export function collectionFolder(drive: Drive, game: LutrisLibraryGame): string | null {
  if (!driveFolders(drive).collections) return "";
  const names = getCollectionNames(game.appids);
  return names?.length === 1 ? names[0] : null;
}

/**
 * All installed Lutris games. A game folder named like the game's collection
 * is only a suggestion too: if the prefix lies beside other games, it is
 * really the folder of the whole collection.
 */
export async function getLutrisGames(): Promise<LutrisLibraryGame[]> {
  return (await getLutrisLibrary()).map((game) => {
    const name = folderName(game.folder).toLowerCase();
    const isCollection = getCollectionNames(game.appids)?.some((c) => cleanFolderName(c).toLowerCase() === name);
    return isCollection && !game.problem
      ? { ...game, problem: "This folder is named like the game's collection, so it may hold more than this game." }
      : game;
  });
}

/** All connected drives. The backend's get_drives only knows the ones with a Steam library. */
export async function getConnectedDrives(): Promise<Drive[]> {
  return (await getAllDrives())
    .filter((drive) => drive.path)
    .map((drive) => ({ ...drive, label: drive.is_internal ? t(drive.label) : drive.label }));
}

let lutrisAppids = new Set<string>();
let lutrisAppidsRead = 0;

/** Read again which shortcuts belong to Lutris games, unless that was done just now. */
function readLutrisAppids(): void {
  if (Date.now() - lutrisAppidsRead <= 30_000) return;
  lutrisAppidsRead = Date.now();
  getLutrisLibrary()
    .then((games) => (lutrisAppids = new Set(games.flatMap((g) => g.appids))))
    .catch((e) => console.error("CopyDeck: could not read the Lutris games", e));
}

/**
 * Whether a shortcut belongs to a Lutris game, as far as known already. The
 * game menu can't wait for an answer, so a game added just now may be missed once.
 */
export function isKnownLutrisGame(appid: number): boolean {
  readLutrisAppids();
  return lutrisAppids.has(String(appid));
}

/** On some systems /home is a link to /var/home, and paths can hold either. */
const withoutVar = (path: string): string => path.replace(/^\/var\/home\//, "/home/");

/** The drive that a path is on. */
export function driveOf(path: string, drives: Drive[]): Drive | undefined {
  return drives
    .filter((drive) => `${withoutVar(path)}/`.startsWith(`${withoutVar(drive.path)}/`))
    .sort((a, b) => b.path.length - a.path.length)[0];
}

/** The Lutris games that are in a drive's folder for games. */
export function gamesInBase(drive: Drive, games: LutrisLibraryGame[]): LutrisLibraryGame[] {
  const base = `${withoutVar(joinPath(drive.path, driveFolders(drive).base))}/`;
  return games.filter((game) => withoutVar(game.folder).startsWith(base));
}

export function startGameFolders(): () => void {
  (async () => {
    const [enabled, offerMove, drives] = await Promise.all([
      getSetting(ENABLED_SETTING, "false"),
      getSetting(MOVE_SETTING, "false"),
      getSetting(DRIVES_SETTING, "{}"),
    ]);
    settings = { enabled: enabled === "true", offerMove: offerMove === "true", drives: JSON.parse(drives) };
    listeners.forEach((listener) => listener());
    if (settings.enabled) readLutrisAppids();
  })().catch((e) => console.error("CopyDeck: could not load the settings for whole game folders", e));

  const pathsChanged = (appids: string[]) => {
    appids.forEach((appid) => reloadTargetHistory(appid).catch(() => {}));
    refreshUnavailable();
  };
  addEventListener("lutris_paths_changed", pathsChanged);
  return () => {
    removeEventListener("lutris_paths_changed", pathsChanged);
    listeners.clear();
  };
}
