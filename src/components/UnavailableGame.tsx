import {
  afterPatch,
  appDetailsClasses,
  createReactTreePatcher,
  DialogBody,
  DialogButton,
  DialogFooter,
  findInReactTree,
  Focusable,
  ModalRoot,
  showModal,
} from "@decky/ui";
import { routerHook } from "@decky/api";
import { useEffect } from "react";
import { appidFromGameId } from "../lib/gameId";
import { t } from "../lib/i18n";
import { isMoving } from "../lib/movingGames";
import {
  changeUnavailableSettings,
  isUnavailable,
  refreshUnavailable,
  useIsUnavailable,
  useUnavailableSettings,
} from "../lib/unavailableGames";
import { SettingToggle } from "./SettingToggle";

const GAME_PAGE_ROUTE = "/library/app/:appid";
const NOTICE_KEY = "copydeck-unavailable";

// ── Blocking the launch ───────────────────────────────────────────────────────

const LaunchBlockedModal = ({ appid, gameId, closeModal }: { appid: number; gameId: string; closeModal?: () => void }) => {
  const blocked = useIsUnavailable(appid);
  const name = (window as any).appStore?.GetAppOverviewByAppID?.(appid)?.display_name ?? t("This game");
  const play = () => {
    closeModal?.();
    (window as any).SteamClient?.Apps?.RunGame?.(gameId, "", -1, 100);
  };
  return (
    <ModalRoot onCancel={closeModal}>
      <DialogBody>
        <div style={{ fontSize: 18, fontWeight: 600, marginBottom: 12 }}>
          {blocked ? t("{name} can't be started right now", { name }) : t("{name} is ready", { name })}
        </div>
        <div style={{ fontSize: 14 }}>
          {blocked
            ? t("The game's files can't be reached. Connect the drive they are on and try again.")
            : t("The game's files can be reached again.")}
        </div>
      </DialogBody>
      <DialogFooter>
        <Focusable style={{ display: "flex", gap: 8 }}>
          {!blocked && <DialogButton onClick={play}>{t("Play")}</DialogButton>}
          <DialogButton onClick={() => closeModal?.()}>{t("Close")}</DialogButton>
        </Focusable>
      </DialogFooter>
    </ModalRoot>
  );
};

const MovingModal = ({ closeModal }: { closeModal?: () => void }) => (
  <ModalRoot onCancel={closeModal}>
    <DialogBody>
      <div style={{ fontSize: 18, fontWeight: 600, marginBottom: 12 }}>{t("This game is being moved")}</div>
      <div style={{ fontSize: 14 }}>{t("It can be started once CopyDeck is done. The CopyDeck panel shows how far it is.")}</div>
    </DialogBody>
    <DialogFooter>
      <DialogButton onClick={() => closeModal?.()}>{t("Close")}</DialogButton>
    </DialogFooter>
  </ModalRoot>
);

export function blockUnavailableLaunches(): () => void {
  const apps = (window as any).SteamClient?.Apps;
  const registration = apps?.RegisterForGameActionStart?.((actionId: number, gameId: string, action: string) => {
    if (action !== "LaunchApp") return;
    const appid = appidFromGameId(gameId);
    if (isMoving(appid)) {
      apps.CancelGameAction(actionId);
      showModal(<MovingModal />, window);
      return;
    }
    if (!isUnavailable(appid)) return;
    apps.CancelGameAction(actionId);
    showModal(<LaunchBlockedModal appid={appid} gameId={String(gameId)} />, window);
    refreshUnavailable();
  });
  return () => registration?.unregister?.();
}

// ── Notice on the game page ───────────────────────────────────────────────────

const UnavailableNotice = ({ appid }: { appid: number }) => {
  const blocked = useIsUnavailable(appid);
  useEffect(() => {
    refreshUnavailable();
  }, [appid]);
  if (!blocked) return null;
  return (
    <div style={{ padding: "10px 2.8vw", background: "#5c3a12", color: "#fff", fontSize: 14 }}>
      <b>{t("Can't be started right now.")}</b> {t("The game's files can't be reached.")}
    </div>
  );
};

export function patchGamePage(): () => void {
  const patch = routerHook.addPatch(GAME_PAGE_ROUTE, (tree: any) => {
    const route = findInReactTree(tree, (x: any) => x?.renderFunc);
    if (!route) return tree;
    const addNotice = createReactTreePatcher(
      [(page: any) => findInReactTree(page, (x: any) => x?.props?.children?.props?.overview)?.props?.children],
      (_: any, page: any) => {
        try {
          const container = findInReactTree(
            page,
            (x: any) =>
              Array.isArray(x?.props?.children) && x.props.className?.includes?.(appDetailsClasses.InnerContainer)
          );
          const appid = findInReactTree(page, (x: any) => x?.props?.overview?.appid)?.props.overview.appid;
          const children = container?.props.children;
          if (children && appid && !children.some((c: any) => c?.key === NOTICE_KEY)) {
            // After the header image, above the row with the Play button
            children.splice(1, 0, <UnavailableNotice key={NOTICE_KEY} appid={appid} />);
          }
        } catch (e) {
          console.error("CopyDeck: could not add the notice to the game page", e);
        }
        return page;
      }
    );
    afterPatch(route, "renderFunc", addNotice);
    return tree;
  });
  return () => routerHook.removePatch(GAME_PAGE_ROUTE, patch);
}

// ── Settings ──────────────────────────────────────────────────────────────────

export const UnavailableGameSettings = () => {
  const { check, markCovers } = useUnavailableSettings();
  return (
    <>
      <SettingToggle
        label={t("Check if Lutris Games Can Start")}
        description={t("When on, a Lutris game whose files can't be reached, for example because its drive isn't connected, shows a notice on its page and can't be started.")}
        value={check}
        onChange={(v) => changeUnavailableSettings({ check: v })}
      />
      {check && (
        <SettingToggle
          label={t("Mark Covers Too")}
          description={t("When on, the covers of these games get a small mark. A Steam update can break this part.")}
          value={markCovers}
          onChange={(v) => changeUnavailableSettings({ markCovers: v })}
        />
      )}
    </>
  );
};
