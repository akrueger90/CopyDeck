import {
  ButtonItem,
  ConfirmModal,
  DialogButton,
  Field,
  Focusable,
  Menu,
  MenuItem,
  PanelSectionRow,
  showContextMenu,
  showModal,
  TextField,
  ToggleField,
} from "@decky/ui";
import { toaster } from "@decky/api";
import { useEffect, useState } from "react";
import {
  changeGameFolderSettings,
  driveFolders,
  driveOf,
  folderName,
  gamesInBase,
  gameFolderSettings,
  getConnectedDrives,
  getLutrisGames,
  isKnownLutrisGame,
  joinPath,
  useGameFolderSettings,
  type DriveFolders,
} from "../lib/gameFolders";
import { t } from "../lib/i18n";
import { getCollectionNames } from "../lib/collections";
import { type Drive, type LutrisLibraryGame } from "../utils/backendApi";
import { formatStorageGb } from "../utils/formatStorage";
import { browseForFolder, showGameFolderDialog } from "./GameFolderDialog";
import { SettingToggle } from "./SettingToggle";

// ── Copying from the game menu ────────────────────────────────────────────────

/**
 * Offer to copy or move the whole folder of a Lutris game.
 * Returns false if that doesn't apply, so that the usual copy menu is needed.
 */
export async function offerGameFolderCopy(appid: number, move = false): Promise<boolean> {
  if (!gameFolderSettings().enabled || (window as any).__copydeck_lutris_support === false) return false;
  const game = (await getLutrisGames()).find((g) => g.appids.includes(String(appid)));
  if (!game) return false;
  const drives = await getConnectedDrives();
  const current = driveOf(game.folder, drives);
  const targets = drives.filter((drive) => drive !== current);
  if (targets.length === 0) {
    toaster.toast({ title: "CopyDeck", body: t("No other drive is connected.") });
    return true;
  }
  showContextMenu(
    <Menu label={t(move ? "Move {name} to" : "Copy {name} to", { name: game.name })} cancelText={t("Back")}>
      {targets.map((drive) => (
        <MenuItem key={drive.path} onSelected={() => showGameFolderDialog({ drive, games: [game], action: move ? "move" : "copy" })}>
          {drive.label}
          <span style={{ color: "#888", marginLeft: 16 }}>{t("{size} free", { size: formatStorageGb(drive.free_gb) })}</span>
        </MenuItem>
      ))}
    </Menu>,
    window,
  );
  return true;
}

/** Whether the game menu gets a Move entry. */
export const canOfferMove = (appid: number): boolean => {
  const { enabled, offerMove } = gameFolderSettings();
  return enabled && offerMove && (window as any).__copydeck_lutris_support !== false && isKnownLutrisGame(appid);
};

// ── Sorting existing games ────────────────────────────────────────────────────

async function sortGamesOn(drive: Drive): Promise<void> {
  try {
    const games = gamesInBase(drive, await getLutrisGames());
    if (games.length > 0) {
      showGameFolderDialog({ drive, games, action: "sort" });
    } else {
      toaster.toast({ title: "CopyDeck", body: t("There are no Lutris games in this folder on {drive}.", { drive: drive.label }) });
    }
  } catch (e) {
    toaster.toast({ title: "CopyDeck", body: t("Could not read the Lutris games: {error}", { error: String(e) }) });
  }
}

/** In the panel's first section, once a drive has collection folders. */
export const SortGamesButton = () => {
  const { enabled, drives } = useGameFolderSettings();
  if (!enabled || !Object.values(drives).some((folders) => folders.collections)) return null;

  const pickDrive = async () => {
    const sortable = (await getConnectedDrives().catch(() => [])).filter((drive) => driveFolders(drive).collections);
    if (sortable.length === 0) {
      toaster.toast({ title: "CopyDeck", body: t("No drive with collection folders is connected.") });
    } else if (sortable.length === 1) {
      await sortGamesOn(sortable[0]);
    } else {
      showContextMenu(
        <Menu label={t("Sort games on")} cancelText={t("Back")}>
          {sortable.map((drive) => (
            <MenuItem key={drive.path} onSelected={() => sortGamesOn(drive)}>{drive.label}</MenuItem>
          ))}
        </Menu>,
        window,
      );
    }
  };

  return (
    <PanelSectionRow>
      <ButtonItem layout="below" onClick={pickDrive}>{t("Sort Lutris Games")}</ButtonItem>
    </PanelSectionRow>
  );
};

// ── Settings ──────────────────────────────────────────────────────────────────

const cleanBase = (base: string): string =>
  base.split("/").map((part) => part.trim()).filter((part) => part && part !== "." && part !== "..").join("/");

const DriveDialog = ({ drive, draft, closeModal }: { drive: Drive; draft?: DriveFolders; closeModal?: () => void }) => {
  const [value, setValue] = useState(draft ?? driveFolders(drive));
  const [example, setExample] = useState<LutrisLibraryGame | null>(null);

  useEffect(() => {
    getLutrisGames().then((games) => {
      const clear = games.filter((g) => !g.problem);
      setExample(clear.find((g) => getCollectionNames(g.appids)?.length === 1) ?? clear[0] ?? null);
    }).catch(() => {});
  }, []);

  const collection = value.collections
    ? (example && getCollectionNames(example.appids)?.[0]) || t("<collection>")
    : "";
  const target = joinPath(drive.path, cleanBase(value.base), collection, example ? folderName(example.folder) : t("<game>"));

  const browse = () => {
    closeModal?.();
    browseForFolder(joinPath(drive.path, cleanBase(value.base)), t("Choose the folder for games on {drive}", { drive: drive.label }), (path) => {
      const inside = driveOf(path, [drive]);
      if (!inside) toaster.toast({ title: "CopyDeck", body: t("That folder isn't on {drive}.", { drive: drive.label }) });
      const base = inside ? path.slice(path.indexOf(drive.path) + drive.path.length) : value.base;
      showModal(<DriveDialog drive={drive} draft={{ ...value, base: cleanBase(base) }} />, window);
    });
  };

  const save = async () => {
    const folders = { ...value, base: cleanBase(value.base) };
    closeModal?.();
    await changeGameFolderSettings({ drives: { ...gameFolderSettings().drives, [drive.path]: folders } });
  };

  const sort = async () => {
    await save();
    await sortGamesOn(drive);
  };

  return (
    <ConfirmModal
      strTitle={t("Lutris games on {drive}", { drive: drive.label })}
      strOKButtonText={t("Save")}
      strCancelButtonText={t("Cancel")}
      onOK={save}
      onCancel={closeModal}
    >
      <div style={{ fontSize: 13, marginBottom: 4 }}>{t("Folder for games (blank = the drive itself)")}</div>
      <Focusable style={{ display: "flex", gap: 8 }}>
        <div style={{ flex: 1 }}>
          <TextField value={value.base} onChange={(e: any) => setValue({ ...value, base: e.target.value })} />
        </div>
        <DialogButton style={{ width: "auto", minWidth: 0 }} onClick={browse}>{t("Browse…")}</DialogButton>
      </Focusable>
      <ToggleField
        label={t("Collection folders")}
        description={t("Puts each game in a folder named after its Steam collection.")}
        checked={value.collections}
        onChange={(collections) => setValue({ ...value, collections })}
      />
      <div style={{ fontSize: 13, wordBreak: "break-all" }}>
        {t("{name} goes to", { name: example ? example.name : t("A game") })} <span style={{ color: "#80cbc4" }}>{target}</span>
      </div>
      {value.collections && (
        <DialogButton style={{ marginTop: 12 }} onClick={sort}>{t("Save and sort existing games…")}</DialogButton>
      )}
    </ConfirmModal>
  );
};

export const GameFolderSettings = () => {
  const { enabled, offerMove } = useGameFolderSettings();
  const [drives, setDrives] = useState<Drive[]>([]);

  useEffect(() => {
    if (enabled) getConnectedDrives().then(setDrives).catch(() => {});
  }, [enabled]);

  return (
    <>
      <SettingToggle
        label={t("Whole Lutris Game Folders")}
        description={t("When on, a Lutris game is copied with its whole folder: the game, its prefix and everything else in it.")}
        value={enabled}
        onChange={(v) => changeGameFolderSettings({ enabled: v })}
      />
      {enabled && drives.map((drive) => {
        const folders = driveFolders(drive);
        return (
          <PanelSectionRow key={drive.path}>
            <Field
              label={<span style={{ fontSize: 13 }}>{drive.label}</span>}
              childrenLayout="below"
              bottomSeparator="none"
            >
              <Focusable>
                <DialogButton
                  style={{ width: "100%", padding: "6px 10px", fontFamily: "monospace", fontSize: 12, textAlign: "left", wordBreak: "break-all" }}
                  onClick={() => showModal(<DriveDialog drive={drive} />, window)}
                >
                  {joinPath(drive.path, folders.base, folders.collections ? t("<collection>") : "", t("<game>"))}
                </DialogButton>
              </Focusable>
            </Field>
          </PanelSectionRow>
        );
      })}
      {enabled && (
        <SettingToggle
          label={t("Offer Move")}
          description={t("Adds a Move entry to the menu of Lutris games. It removes the original once the copy is complete and Lutris uses it.")}
          value={offerMove}
          onChange={(v) => changeGameFolderSettings({ offerMove: v })}
        />
      )}
    </>
  );
};

/** The Offer Move setting again, among the settings for the other menu entries. */
export const MoveMenuToggle = () => {
  const { enabled, offerMove } = useGameFolderSettings();
  if (!enabled) return null;
  return (
    <SettingToggle
      label={t("Show Move")}
      description={t("Only for Lutris games. The same as Offer Move under Non-Steam.")}
      value={offerMove}
      onChange={(v) => changeGameFolderSettings({ offerMove: v })}
    />
  );
};

/** Shown at the older settings that whole game folders don't follow. */
export const NotForLutrisGames = () => {
  const { enabled } = useGameFolderSettings();
  if (!enabled) return null;
  return <div style={{ fontSize: 11, color: "#ffb74d", padding: "0 16px 4px" }}>{t("Not used for Lutris games")}</div>;
};
