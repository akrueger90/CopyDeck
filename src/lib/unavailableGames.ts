import { addEventListener, removeEventListener } from "@decky/api";
import { useEffect, useState } from "react";
import { getUnavailableGames } from "../utils/backendApi";
import { createSettings } from "./settingsStore";

// Games that can't start because their files can't be reached, for example
// because their drive isn't connected. The list is kept here because a launch
// can only be stopped immediately, without asking the backend first.

export interface UnavailableSettings {
  check: boolean;
  markCovers: boolean;
}

const settings = createSettings<UnavailableSettings>(
  { check: "check_unavailable", markCovers: "mark_unavailable_covers" },
  { check: false, markCovers: false },
);
let unavailable = new Set<number>();
let latestRequest = 0;

export const isUnavailable = (appid: number): boolean => settings.get().check && unavailable.has(appid);

/** Whether covers should be looked at at all right now. */
export const hasMarkedCovers = (): boolean => settings.get().check && settings.get().markCovers && unavailable.size > 0;

export const subscribe = settings.subscribe;

export async function refreshUnavailable(): Promise<void> {
  const request = ++latestRequest;
  let next = new Set<number>();
  if (settings.get().check) {
    try {
      next = new Set((await getUnavailableGames()).map(Number));
    } catch (e) {
      // Without an answer no game is blocked
      console.error("CopyDeck: could not check for unavailable games", e);
    }
  }
  if (request !== latestRequest) return;
  unavailable = next;
  settings.notify();
}

export async function changeUnavailableSettings(change: Partial<UnavailableSettings>): Promise<void> {
  await Promise.all([settings.change(change), refreshUnavailable()]);
}

export const useUnavailableSettings = settings.use;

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
  settings
    .load()
    .then(refreshUnavailable)
    .catch((e) => console.error("CopyDeck: could not load the settings for unavailable games", e));

  addEventListener("mounts_changed", refreshUnavailable);
  return () => {
    removeEventListener("mounts_changed", refreshUnavailable);
    settings.clear();
  };
}
