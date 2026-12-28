import { addEventListener, removeEventListener } from "@decky/api";
import { useEffect, useState } from "react";
import { getSetting, getUnavailableGames, setSetting } from "../utils/backendApi";

// Games that can't start because their files can't be reached, for example
// because their drive isn't connected. The list is kept here because a launch
// can only be stopped immediately, without asking the backend first.

const CHECK_SETTING = "check_unavailable";
const MARK_SETTING = "mark_unavailable_covers";

export interface UnavailableSettings {
  check: boolean;
  markCovers: boolean;
}

let settings: UnavailableSettings = { check: false, markCovers: false };
let unavailable = new Set<number>();
let latestRequest = 0;
const listeners = new Set<() => void>();

const notify = () => listeners.forEach((listener) => listener());

export const isUnavailable = (appid: number): boolean => settings.check && unavailable.has(appid);

/** Whether covers should be looked at at all right now. */
export const hasMarkedCovers = (): boolean => settings.check && settings.markCovers && unavailable.size > 0;

export function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

export async function refreshUnavailable(): Promise<void> {
  const request = ++latestRequest;
  let next = new Set<number>();
  if (settings.check) {
    try {
      next = new Set((await getUnavailableGames()).map(Number));
    } catch (e) {
      // Without an answer no game is blocked
      console.error("CopyDeck: could not check for unavailable games", e);
    }
  }
  if (request !== latestRequest) return;
  unavailable = next;
  notify();
}

export async function changeUnavailableSettings(change: Partial<UnavailableSettings>): Promise<void> {
  settings = { ...settings, ...change };
  notify();
  await Promise.all([
    setSetting(CHECK_SETTING, String(settings.check)),
    setSetting(MARK_SETTING, String(settings.markCovers)),
    refreshUnavailable(),
  ]);
}

export function useUnavailableSettings(): UnavailableSettings {
  const [value, setValue] = useState(settings);
  useEffect(() => subscribe(() => setValue(settings)), []);
  return value;
}

export function useIsUnavailable(appid: number): boolean {
  const [value, setValue] = useState(() => isUnavailable(appid));
  useEffect(() => {
    const update = () => setValue(isUnavailable(appid));
    update();
    return subscribe(update);
  }, [appid]);
  return value;
}

export function startUnavailableGames(): () => void {
  (async () => {
    const [check, markCovers] = await Promise.all([
      getSetting(CHECK_SETTING, "false"),
      getSetting(MARK_SETTING, "false"),
    ]);
    settings = { check: check === "true", markCovers: markCovers === "true" };
    await refreshUnavailable();
  })().catch((e) => console.error("CopyDeck: could not load the settings for unavailable games", e));

  addEventListener("mounts_changed", refreshUnavailable);
  return () => {
    removeEventListener("mounts_changed", refreshUnavailable);
    listeners.clear();
  };
}
