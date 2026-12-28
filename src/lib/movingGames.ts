import { addEventListener, removeEventListener } from "@decky/api";
import { getMovingGames } from "../utils/backendApi";

// Games whose folder is being moved. Kept here because a launch can only be
// stopped immediately, without asking the backend first.

let moving = new Set<number>();

export const isMoving = (appid: number): boolean => moving.has(appid);

export function startMovingGames(): () => void {
  const update = (appids: string[]) => {
    moving = new Set(appids.map(Number));
  };
  addEventListener("lutris_moving", update);
  getMovingGames().then(update).catch((e) => console.error("CopyDeck: could not ask for moving games", e));
  return () => removeEventListener("lutris_moving", update);
}
