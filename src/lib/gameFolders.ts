import { addEventListener, removeEventListener } from "@decky/api";
import {
  getAllDrives,
  getLutrisLibrary,
  reloadTargetHistory,
  type Drive,
  type LutrisLibraryGame,
} from "../utils/backendApi";
import { getCollectionNames } from "./collections";
import { cleanFolderName } from "./folderNames";
import { createSettings } from "./settingsStore";
import { refreshUnavailable } from "./unavailableGames";
import { t } from "./i18n";
import { driveName } from "./driveName";

// Copying whole folders of Lutris games: the settings, and what follows from them.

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

const settings = createSettings<GameFolderSettings>(
  {
    enabled: "whole_lutris_folders",
    offerMove: "offer_lutris_move",
    drives: "lutris_drives", // also read by the backend
  },
  { enabled: false, offerMove: false, drives: {} },
);

export const gameFolderSettings = settings.get;
export const useGameFolderSettings = settings.use;

export async function changeGameFolderSettings(change: Partial<GameFolderSettings>): Promise<void> {
  const changed = settings.change(change);
  if (settings.get().enabled) readLutrisAppids(); // so that the next game menu knows the games
  await changed;
}

/**
 * Whether Lutris games are copied as whole folders right now. Lutris support is
 * a setting of its own, which other parts of CopyDeck keep on window.
 */
export const gameFoldersActive = (): boolean => settings.get().enabled && (window as any).__copydeck_lutris_support !== false;

/** The same in a component. It has to be rendered again when Lutris support is switched. */
export function useGameFoldersActive(): boolean {
  settings.use();
  return gameFoldersActive();
}

/** The settings of a drive. The defaults are the same as in the backend's base_folder. */
export const driveFolders = (drive: Drive): DriveFolders =>
  settings.get().drives[drive.path] ?? { base: drive.is_internal ? "Games" : "", collections: false };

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
    const isCollection = getCollectionNames(game.appids)?.some((c) =>
      [c, cleanFolderName(c)].some((n) => n.toLowerCase() === name),
    );
    return isCollection && !game.problem
      ? { ...game, problem: t("This folder is named like the game's collection, so it may hold more than this game.") }
      : game;
  });
}

/** All connected drives. The backend's get_drives only knows the ones with a Steam library. */
export async function getConnectedDrives(): Promise<Drive[]> {
  return (await getAllDrives())
    .filter((drive) => drive.path)
    .map((drive) => ({ ...drive, label: driveName(drive) }));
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

/** Where a game is, also if it isn't clear which folder is the game folder. */
const placeOf = (game: LutrisLibraryGame): string => game.folder || game.place;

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
  return games.filter((game) => `${withoutVar(placeOf(game))}/`.startsWith(base));
}

export const driveOfGame = (game: LutrisLibraryGame, drives: Drive[]): Drive | undefined => driveOf(placeOf(game), drives);

export function startGameFolders(): () => void {
  settings
    .load()
    .then(() => {
      if (settings.get().enabled) readLutrisAppids();
    })
    .catch((e) => console.error("CopyDeck: could not load the settings for whole game folders", e));

  const pathsChanged = (appids: string[]) => {
    appids.forEach((appid) => reloadTargetHistory(appid).catch(() => {}));
    refreshUnavailable();
  };
  addEventListener("lutris_paths_changed", pathsChanged);
  return () => {
    removeEventListener("lutris_paths_changed", pathsChanged);
    settings.clear();
  };
}
