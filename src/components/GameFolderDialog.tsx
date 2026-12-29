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
import { t, tm } from "../lib/i18n";
import { forceRefresh } from "../lib/jobNotifier";
import {
  getCollectionFolders,
  planGameFolders,
  queueGameFolders,
  sortGameFolders,
  type Drive,
  type GameFolderPlan,
  type LutrisLibraryGame,
  type PlannedGameFolder,
} from "../utils/backendApi";
import { formatSize } from "../utils/formatStorage";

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
  action: "copy" | "move" | "sort";
}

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
      const next = await planGameFolders(drive.path, requests, action);
      if (!isLatest()) return;
      setPlan(next);
      if (action === "sort") return; // stays on the drive, so the size doesn't matter
      const unknown = next.games.filter((g) => g.state !== "blocked" && g.state !== "there" && !sizes[sizeKey(g)]).map((g) => g.key);
      if (unknown.length === 0) return;
      const measured = await planGameFolders(drive.path, requests.filter((r) => unknown.includes(r.key)), action, true);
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
      <Menu label={t("Collection folder for {name}", { name: game.name })} cancelText={t("Back")}>
        {own.map(item)}
        {existing.filter((name) => !known.has(name.toLowerCase())).map(item)}
        <MenuItem onSelected={() => change(game.key, { collection: "" })}>{t("No collection folder")}</MenuItem>
      </Menu>,
      window,
    );
  };

  const chooseFolder = (game: LutrisLibraryGame) => {
    const browse = () => {
      closeModal?.();
      browseForFolder(game.folder || "/", t("Choose the folder that holds all of {name}", { name: game.name }), (folder) =>
        showGameFolderDialog({
          drive, games, action, choices: { ...choices, [game.key]: { ...choices[game.key], folder } },
        }),
      );
    };
    if (!game.folder) return browse();
    showContextMenu(
      <Menu label={t("Game folder of {name}", { name: game.name })} cancelText={t("Back")}>
        <MenuItem onSelected={() => change(game.key, { folder: game.folder })}>{t("Use {folder}", { folder: game.folder })}</MenuItem>
        <MenuItem onSelected={browse}>{t("Choose another folder…")}</MenuItem>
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
      const result = await queueGameFolders(drive.path, chosen, action === "move");
      if (!result.success) throw new Error(result.error);
      closeModal?.();
      toaster.toast({ title: t("Queued"), body: ticked.length === 1 ? ticked[0].name : t("{count} games", { count: ticked.length }) });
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
      ? t("It isn't clear which collection folder this game belongs in.")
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
            {folder && <div style={{ color: "#aaa" }}>{t("From: {path}", { path: folder })}</div>}
            {entry?.destination && !undecided && <div style={{ color: "#80cbc4" }}>{t("To: {path}", { path: entry.destination })}</div>}
            {entry?.state === "resume" && <div style={{ color: "#aaa" }}>{t("Continues where it was interrupted.")}</div>}
            {overwrite && (
              <div style={{ color: "#ffb74d" }}>{t("This folder already exists. Overwrite deletes it completely first.")}</div>
            )}
            {problem && <div style={{ color: "#ffb74d" }}>{tm(problem)}</div>}
          </div>
        </Focusable>
        <Focusable style={{ display: "flex", gap: 8, marginTop: 4, marginLeft: single ? 0 : 26 }}>
          {driveFolders(drive).collections && (undecided || collectionFolder(drive, game) === null) && (
            <DialogButton style={smallButton} onClick={() => chooseCollection(game)}>
              {undecided ? t("Choose collection…") : choice.collection ? t("Collection: {name}", { name: choice.collection }) : t("Collection: none")}
            </DialogButton>
          )}
          {game.problem && (
            <DialogButton style={smallButton} onClick={() => chooseFolder(game)}>
              {choice.folder ? t("Change folder…") : t("Choose folder…")}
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
    if (error) return tm(error);
    if (starting && action === "sort") return t("Sorting…");
    if (requests.length > 0 && !plan) return t("Checking…");
    if (action === "sort") {
      if (done === 0) return "";
      return done === 1
        ? t("1 game is in the right folder already.")
        : t("{count} games are in the right folder already.", { count: done });
    }
    if (ticked.length === 0) return "";
    if (!measured) return t("Measuring the size…");
    const space = { needed: formatSize(needed), free: formatSize(plan?.free ?? 0), drive: drive.label };
    return fits
      ? t("{needed} needed, {free} free on {drive}.", space)
      : t("Not enough space: {needed} needed, {free} free on {drive}.", space);
  };

  const title = () => {
    const values = { name: games[0].name, drive: drive.label };
    if (action === "sort") return t("Sort games on {drive} into collection folders", values);
    if (action === "move") return t(single ? "Move {name} to {drive}" : "Move games to {drive}", values);
    return t(single ? "Copy {name} to {drive}" : "Copy games to {drive}", values);
  };

  const startLabel = () => {
    if (overwrite) return t("Overwrite");
    if (single) return t(action === "move" ? "Move" : "Copy");
    return t({ copy: "Copy {count}", move: "Move {count}", sort: "Sort {count}" }[action], { count: ticked.length });
  };

  return (
    <ModalRoot onCancel={closeModal}>
      <DialogBody>
        <div style={{ fontSize: 18, fontWeight: 600, marginBottom: 8 }}>
          {title()}
        </div>
        {action === "move" && (
          <div style={{ fontSize: 12, color: "#aaa", marginBottom: 4 }}>
            {t("The original is removed once the copy is complete and Lutris uses it.")}
          </div>
        )}
        <div style={{ maxHeight: "50vh", overflowY: "auto" }}>{games.filter((g) => !isDone(g)).map(row)}</div>
        <div style={{ fontSize: 12, minHeight: 18, marginTop: 8, color: error || !fits ? "#e57373" : "#aaa" }}>{summary()}</div>
      </DialogBody>
      <DialogFooter>
        <Focusable flow-children="right" style={{ display: "flex", gap: 8 }}>
          <DialogButton onClick={start} disabled={starting || ticked.length === 0 || !measured || !fits}>
            {startLabel()}
          </DialogButton>
          <DialogButton onClick={() => closeModal?.()}>{t("Cancel")}</DialogButton>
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
        {sorted === 1 ? t("1 game sorted") : t("{count} games sorted", { count: sorted })}
      </div>
      {failed.length > 0 && (
        <div style={{ fontSize: 13, maxHeight: "50vh", overflowY: "auto" }}>
          {t("These stay where they are:")}
          {failed.map((f, i) => (
            <div key={i} style={{ marginTop: 6 }}>{f.name}: <span style={{ color: "#ffb74d" }}>{tm(f.reason)}</span></div>
          ))}
        </div>
      )}
    </DialogBody>
    <DialogFooter>
      <DialogButton onClick={() => closeModal?.()}>{t("Close")}</DialogButton>
    </DialogFooter>
  </ModalRoot>
);
