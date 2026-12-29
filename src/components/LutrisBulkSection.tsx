import { DialogButton, Focusable, Menu, MenuItem, showContextMenu } from "@decky/ui";
import { addEventListener, removeEventListener, toaster } from "@decky/api";
import { useEffect, useState } from "react";
import { driveOf, getConnectedDrives, getLutrisGames, useGameFolderSettings } from "../lib/gameFolders";
import { type Drive, type LutrisLibraryGame } from "../utils/backendApi";
import { t } from "../lib/i18n";
import { formatStorageGb } from "../utils/formatStorage";
import { showGameFolderDialog } from "./GameFolderDialog";

/** Lutris games in the list of all games, by drive, to copy or move several at once. */
export const LutrisBulkSection = ({ search, onCancel }: { search: string; onCancel: () => void }) => {
  const { enabled, offerMove } = useGameFolderSettings();
  const [games, setGames] = useState<LutrisLibraryGame[]>([]);
  const [drives, setDrives] = useState<Drive[]>([]);
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [expanded, setExpanded] = useState<Set<string>>(new Set());

  useEffect(() => {
    if (!enabled) return;
    const load = async () => {
      const [library, connected] = await Promise.all([getLutrisGames(), getConnectedDrives()]);
      setGames(library.sort((a, b) => a.name.localeCompare(b.name)));
      setDrives(connected);
    };
    const reload = () => {
      load().catch((e) => toaster.toast({ title: "CopyDeck", body: t("Could not read the Lutris games: {error}", { error: String(e) }) }));
    };
    reload();
    addEventListener("lutris_paths_changed", reload);
    return () => removeEventListener("lutris_paths_changed", reload);
  }, [enabled]);

  if (!enabled || games.length === 0) return null;

  const placeOf = (game: LutrisLibraryGame) => driveOf(game.folder, drives);
  const chosen = games.filter((g) => selected.has(g.key));
  const targets = drives.filter((drive) => chosen.some((g) => placeOf(g) !== drive));

  const toggle = (set: Set<string>, key: string) => {
    const next = new Set(set);
    if (!next.delete(key)) next.add(key);
    return next;
  };

  const pickDrive = (action: "copy" | "move") => {
    const start = (drive: Drive) => {
      setSelected(new Set());
      showGameFolderDialog({ drive, games: chosen.filter((g) => placeOf(g) !== drive), action });
    };
    showContextMenu(
      <Menu label={action === "move" ? t("Move to drive...") : t("Copy to drive...")} cancelText={t("Back")}>
        {targets.map((drive) => (
          <MenuItem key={drive.path} onSelected={() => start(drive)}>
            {drive.label}
            <span style={{ color: "#888", marginLeft: 16 }}>{t("{size} free", { size: formatStorageGb(drive.free_gb) })}</span>
          </MenuItem>
        ))}
      </Menu>,
      window,
    );
  };

  const groups = [...drives, undefined]
    .map((drive) => ({
      key: drive?.path ?? "",
      label: drive?.label ?? t("Drive not connected, or folder unknown"),
      reachable: !!drive,
      games: games.filter((g) => placeOf(g) === drive),
    }))
    .filter((group) => group.games.length > 0);

  const row = {
    display: "flex", alignItems: "center", gap: 10, padding: "7px 12px", width: "100%",
    boxSizing: "border-box" as const, borderRadius: 4, marginBottom: 2,
  };
  const count = chosen.length > 0 ? ` (${chosen.length})` : "";

  return (
    <div style={{ marginTop: 12 }}>
      <div style={{ fontSize: 11, fontWeight: 600, color: "#888", marginBottom: 6, textTransform: "uppercase", letterSpacing: "0.05em" }}>
        {t("Lutris games")}
      </div>
      <Focusable flow-children="right" style={{ display: "flex", gap: 8, marginBottom: 8 }}>
        <DialogButton className="cdeck-btn-copy" style={{ flex: 1 }} disabled={targets.length === 0} onClick={() => pickDrive("copy")}>
          {t("Copy to Drive")}{count}
        </DialogButton>
        {offerMove && (
          <DialogButton className="cdeck-btn-copy" style={{ flex: 1 }} disabled={targets.length === 0} onClick={() => pickDrive("move")}>
            {t("Move to Drive")}{count}
          </DialogButton>
        )}
      </Focusable>
      {groups.map((group) => {
        const shown = group.games.filter((g) => g.name.toLowerCase().includes(search));
        const isExpanded = expanded.has(group.key);
        const allSelected = shown.length > 0 && shown.every((g) => selected.has(g.key));
        const selectAll = () => {
          const next = new Set(selected);
          shown.forEach((g) => (allSelected ? next.delete(g.key) : next.add(g.key)));
          setSelected(next);
        };
        return (
          <div key={group.key} style={{ marginBottom: 4 }}>
            <Focusable
              className="cdeck-row"
              style={{ ...row, backgroundColor: "rgba(255,255,255,0.08)" }}
              onActivate={() => setExpanded(toggle(expanded, group.key))}
              onCancel={onCancel}
              noFocusRing={false}
            >
              <span style={{ width: 16, fontSize: 10, color: "#aaa" }}>{isExpanded ? "▼" : "▶"}</span>
              <span style={{ flex: 1, fontWeight: 500 }}>{group.label}</span>
              <span style={{ fontSize: 11, color: "#666" }}>
                {t("{count} games", { count: `${search ? `${shown.length}/` : ""}${group.games.length}` })}
              </span>
            </Focusable>
            {isExpanded && group.reachable && shown.length > 1 && (
              <Focusable className="cdeck-row" style={{ ...row, fontSize: 12, color: "#aaa" }} onActivate={selectAll} onCancel={onCancel} noFocusRing={false}>
                {allSelected ? t("Select none") : t("Select all")}
              </Focusable>
            )}
            {isExpanded && shown.map((game) => {
              const isSelected = selected.has(game.key);
              return (
                <Focusable
                  key={game.key}
                  className={`cdeck-row${isSelected ? " cdeck-game-sel" : ""}`}
                  style={{ ...row, opacity: group.reachable ? 1 : 0.5 }}
                  onActivate={group.reachable ? () => setSelected(toggle(selected, game.key)) : undefined}
                  onCancel={onCancel}
                  noFocusRing={false}
                >
                  <span style={{ width: 16, fontSize: 13, color: isSelected ? "#4c6ef5" : "#555" }}>
                    {isSelected ? "☑" : "☐"}
                  </span>
                  <span style={{ flex: 1, minWidth: 0, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", fontSize: 13 }}>
                    {game.name}
                  </span>
                </Focusable>
              );
            })}
          </div>
        );
      })}
    </div>
  );
};
