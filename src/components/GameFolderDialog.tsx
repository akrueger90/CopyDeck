import {
  DialogBody,
  DialogButton,
  DialogFooter,
  Focusable,
  Menu,
  MenuItem,
  ModalRoot,
  Navigation,
  showContextMenu,
  showModal,
} from "@decky/ui";
import { toaster } from "@decky/api";
import { useEffect, useRef, useState } from "react";
import { COPYDECK_BROWSER_ROUTE } from "../constants";
import { getCollectionNames } from "../lib/collections";
import { collectionFolder, driveFolders } from "../lib/gameFolders";
import { forceRefresh } from "../lib/jobNotifier";
import {
  getCollectionFolders,
  planGameFolders,
  queueGameFolders,
  sortGameFolders,
  type Drive,
  type GameFolderAction,
  type GameFolderPlan,
  type LutrisLibraryGame,
  type PlannedGameFolder,
} from "../utils/backendApi";

/** What the user decided about a game. */
interface Choice {
  /** null until it is decided */
  collection: string | null;
  folder?: string;
  /** Undefined while the user leaves it to CopyDeck */
  ticked?: boolean;
}

type Choices = Record<string, Choice>;

interface DialogOptions {
  drive: Drive;
  games: LutrisLibraryGame[];
  choices?: Choices;
  action: GameFolderAction;
}

const formatSize = (bytes: number): string =>
  bytes >= 1e9 ? `${(bytes / 1e9).toFixed(1)} GB` : `${Math.ceil(bytes / 1e6)} MB`;

const smallButton = { width: "auto", minWidth: 0, padding: "4px 12px", fontSize: 12 };

/** Let the user pick a folder in CopyDeck's file browser. That is a page, so dialogs have to be closed. */
export function browseForFolder(initialPath: string, banner: string, onSelect: (path: string) => void): void {
  (window as any).__copydeck_dirpicker = {
    mode: "return",
    initialPath,
    banner,
    // The browser leaves its page right after this call
    onSelect: (path: string) => setTimeout(() => onSelect(path), 300),
  };
  Navigation.CloseSideMenus();
  Navigation.Navigate(COPYDECK_BROWSER_ROUTE);
}

/** Shows where games will go, lets the user settle what isn't clear, and starts copying. */
export const showGameFolderDialog = (options: DialogOptions) => showModal(<GameFolderDialog {...options} />, window);

const GameFolderDialog = ({ drive, games, choices: initial, action, closeModal }: DialogOptions & { closeModal?: () => void }) => {
  const [choices, setChoices] = useState<Choices>(
    () => initial ?? Object.fromEntries(games.map((g) => [g.key, { collection: collectionFolder(drive, g) }])),
  );
  const [plan, setPlan] = useState<GameFolderPlan | null>(null);
  // By source and destination, because measuring a folder takes a while
  const [sizes, setSizes] = useState<Record<string, PlannedGameFolder>>({});
  const [error, setError] = useState("");
  const [starting, setStarting] = useState(false);
  const single = games.length === 1 && action !== "sort";
  const verb = { copy: "Copy", move: "Move", sort: "Sort" }[action];

  const request = (key: string) => ({ key, collection: choices[key].collection ?? "", folder: choices[key].folder });
  /** Whether the user still has to say which folder is the game's. */
  const isUnclear = (game: LutrisLibraryGame) => !!game.problem && !choices[game.key].folder;
  const requests = games
    .filter((g) => choices[g.key].collection !== null)
    .map((g) => ({ ...request(g.key), skip: isUnclear(g) || choices[g.key].ticked === false }));
  const requestId = JSON.stringify(requests);
  const latest = useRef(requestId);
  latest.current = requestId;
  const placesId = JSON.stringify(requests.map(({ skip, ...rest }) => rest));
  const plannedPlaces = useRef("");

  const sizeKey = (entry: PlannedGameFolder) => `${entry.folder}\n${entry.destination}`;

  useEffect(() => {
    const isLatest = () => latest.current === requestId;
    // Ticking a game changes little, so the list stays usable meanwhile
    if (plannedPlaces.current !== placesId) setPlan(null);
    plannedPlaces.current = placesId;
    setError("");
    (async () => {
      const next = await planGameFolders(drive.path, requests, { sort: action === "sort" });
      if (!isLatest()) return;
      setPlan(next);
      if (action === "sort") return; // stays on the drive, so the size doesn't matter
      const unknown = next.games.filter((g) => g.state !== "blocked" && g.state !== "there" && !sizes[sizeKey(g)]).map((g) => g.key);
      if (unknown.length === 0) return;
      const measured = await planGameFolders(drive.path, requests.filter((r) => unknown.includes(r.key)), {
        withSizes: true,
      });
      setSizes((s) => ({ ...s, ...Object.fromEntries(measured.games.map((g) => [sizeKey(g), g])) }));
    })().catch((e) => isLatest() && setError(String(e?.message ?? e)));
  }, [requestId]);

  const planned = (key: string) => plan?.games.find((g) => g.key === key);
  const canStart = (entry?: PlannedGameFolder) =>
    entry?.state === "ready" || entry?.state === "resume" || (single && entry?.state === "exists");
  const isTicked = (key: string) =>
    canStart(planned(key)) && !games.some((g) => g.key === key && isUnclear(g)) && (single || choices[key].ticked !== false);

  const ticked = games.map((g) => planned(g.key)).filter((entry): entry is PlannedGameFolder => !!entry && isTicked(entry.key));
  const measured = action === "sort" || ticked.every((entry) => sizes[sizeKey(entry)]);
  const needed = ticked.reduce((sum, entry) => sum + (sizes[sizeKey(entry)]?.needed ?? 0), 0);
  const fits = !plan || needed <= plan.free;
  const overwrite = single && ticked[0]?.state === "exists";

  const change = (key: string, choice: Partial<Choice>) =>
    setChoices((all) => ({ ...all, [key]: { ...all[key], ...choice } }));

  const chooseCollection = async (game: LutrisLibraryGame) => {
    const own = getCollectionNames(game.appids) ?? [];
    const known = new Set(own.map((name) => name.toLowerCase()));
    const existing = await getCollectionFolders(drive.path).catch(() => [] as string[]);
    const item = (name: string) => (
      <MenuItem key={name} onSelected={() => change(game.key, { collection: name })}>
        {name}
      </MenuItem>
    );
    showContextMenu(
      <Menu label={`Collection folder for ${game.name}`} cancelText="Back">
        {own.map(item)}
        {existing.filter((name) => !known.has(name.toLowerCase())).map(item)}
        <MenuItem onSelected={() => change(game.key, { collection: "" })}>No collection folder</MenuItem>
      </Menu>,
      window,
    );
  };

  const chooseFolder = (game: LutrisLibraryGame) => {
    const browse = () => {
      closeModal?.();
      browseForFolder(game.folder || "/", `Choose the folder that holds all of ${game.name}`, (folder) =>
        showGameFolderDialog({
          drive, games, action, choices: { ...choices, [game.key]: { ...choices[game.key], folder } },
        }),
      );
    };
    if (!game.folder) return browse();
    showContextMenu(
      <Menu label={`Game folder of ${game.name}`} cancelText="Back">
        <MenuItem onSelected={() => change(game.key, { folder: game.folder })}>Use {game.folder}</MenuItem>
        <MenuItem onSelected={browse}>Choose another folder…</MenuItem>
      </Menu>,
      window,
    );
  };

  const start = async () => {
    setStarting(true);
    try {
      const chosen = ticked.map((entry) => ({ ...request(entry.key), overwrite }));
      if (action === "sort") {
        const result = await sortGameFolders(drive.path, chosen);
        if (!result.success) throw new Error(result.error);
        closeModal?.();
        showModal(<SortResult sorted={chosen.length - result.failed.length} failed={result.failed} />, window);
        return;
      }
      const result = await queueGameFolders(drive.path, chosen, action);
      if (!result.success) throw new Error(result.error);
      closeModal?.();
      toaster.toast({ title: "Queued", body: ticked.length === 1 ? ticked[0].name : `${ticked.length} games` });
      forceRefresh();
    } catch (e: any) {
      setError(String(e?.message ?? e));
      setStarting(false);
    }
  };

  const row = (game: LutrisLibraryGame) => {
    const choice = choices[game.key];
    const entry = planned(game.key);
    const folder = entry?.folder || choice.folder || game.folder;
    const undecided = choice.collection === null;
    const problem = undecided
      ? "It isn't clear which collection folder this game belongs in."
      : isUnclear(game) ? game.problem
      : entry?.state === "blocked" || entry?.state === "there" || (entry?.state === "exists" && !single) ? entry.reason : "";
    const size = entry && sizes[sizeKey(entry)]?.size;
    return (
      <div key={game.key} style={{ padding: "8px 4px", borderBottom: "1px solid rgba(255,255,255,0.08)" }}>
        <Focusable
          onActivate={single || isUnclear(game) || !canStart(entry) ? undefined : () => change(game.key, { ticked: !isTicked(game.key) })}
          style={{ display: "flex", gap: 10 }}
        >
          {!single && (
            <span style={{ width: 16, color: isTicked(game.key) ? "#69db7c" : "#555" }}>
              {isTicked(game.key) ? "☑" : "☐"}
            </span>
          )}
          <div style={{ flex: 1, minWidth: 0, fontSize: 12, wordBreak: "break-all" }}>
            <div style={{ fontSize: 14 }}>
              {!single && game.name}
              {size ? <span style={{ color: "#888", fontSize: 12 }}>{single ? "" : " · "}{formatSize(size)}</span> : null}
            </div>
            {folder && <div style={{ color: "#aaa" }}>From: {folder}</div>}
            {entry?.destination && !undecided && <div style={{ color: "#80cbc4" }}>To: {entry.destination}</div>}
            {entry?.state === "resume" && <div style={{ color: "#aaa" }}>Continues where it was interrupted.</div>}
            {overwrite && (
              <div style={{ color: "#ffb74d" }}>This folder already exists. Overwrite deletes it completely first.</div>
            )}
            {problem && <div style={{ color: "#ffb74d" }}>{problem}</div>}
          </div>
        </Focusable>
        <Focusable style={{ display: "flex", gap: 8, marginTop: 4, marginLeft: single ? 0 : 26 }}>
          {driveFolders(drive).collections && (undecided || collectionFolder(drive, game) === null) && (
            <DialogButton style={smallButton} onClick={() => chooseCollection(game)}>
              {undecided ? "Choose collection…" : `Collection: ${choice.collection || "none"}`}
            </DialogButton>
          )}
          {game.problem && (
            <DialogButton style={smallButton} onClick={() => chooseFolder(game)}>
              {choice.folder ? "Change folder…" : "Choose folder…"}
            </DialogButton>
          )}
        </Focusable>
      </div>
    );
  };

  // When sorting, games that are in the right place already would only be in the way
  const isDone = (game: LutrisLibraryGame) => action === "sort" && planned(game.key)?.state === "there";
  const done = games.filter(isDone).length;

  const summary = () => {
    if (error) return error;
    if (starting && action === "sort") return "Sorting…";
    if (requests.length > 0 && !plan) return "Checking…";
    if (action === "sort") {
      return done > 0 ? `${done} ${done === 1 ? "game is" : "games are"} in the right folder already.` : "";
    }
    if (ticked.length === 0) return "";
    if (!measured) return "Measuring the size…";
    const space = `${formatSize(needed)} needed, ${formatSize(plan?.free ?? 0)} free on ${drive.label}.`;
    return fits ? space : `Not enough space: ${space}`;
  };

  return (
    <ModalRoot onCancel={closeModal}>
      <DialogBody>
        <div style={{ fontSize: 18, fontWeight: 600, marginBottom: 8 }}>
          {action === "sort"
            ? `Sort games on ${drive.label} into collection folders`
            : `${verb} ${single ? games[0].name : "games"} to ${drive.label}`}
        </div>
        {action === "move" && (
          <div style={{ fontSize: 12, color: "#aaa", marginBottom: 4 }}>
            The original is removed once the copy is complete and Lutris uses it.
          </div>
        )}
        <div style={{ maxHeight: "50vh", overflowY: "auto" }}>{games.filter((g) => !isDone(g)).map(row)}</div>
        <div style={{ fontSize: 12, minHeight: 18, marginTop: 8, color: error || !fits ? "#e57373" : "#aaa" }}>{summary()}</div>
      </DialogBody>
      <DialogFooter>
        <Focusable flow-children="right" style={{ display: "flex", gap: 8 }}>
          <DialogButton onClick={start} disabled={starting || ticked.length === 0 || !measured || !fits}>
            {overwrite ? "Overwrite" : single ? verb : `${verb} ${ticked.length}`}
          </DialogButton>
          <DialogButton onClick={() => closeModal?.()}>Cancel</DialogButton>
        </Focusable>
      </DialogFooter>
    </ModalRoot>
  );
};

const SortResult = ({ sorted, failed, closeModal }: {
  sorted: number;
  failed: { name: string; reason: string }[];
  closeModal?: () => void;
}) => (
  <ModalRoot onCancel={closeModal}>
    <DialogBody>
      <div style={{ fontSize: 18, fontWeight: 600, marginBottom: 8 }}>
        {sorted} {sorted === 1 ? "game" : "games"} sorted
      </div>
      {failed.length > 0 && (
        <div style={{ fontSize: 13, maxHeight: "50vh", overflowY: "auto" }}>
          These stay where they are:
          {failed.map((f, i) => (
            <div key={i} style={{ marginTop: 6 }}>{f.name}: <span style={{ color: "#ffb74d" }}>{f.reason}</span></div>
          ))}
        </div>
      )}
    </DialogBody>
    <DialogFooter>
      <DialogButton onClick={() => closeModal?.()}>Close</DialogButton>
    </DialogFooter>
  </ModalRoot>
);
