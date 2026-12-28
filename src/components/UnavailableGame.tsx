import {
  afterPatch,
  appDetailsClasses,
  createReactTreePatcher,
  DialogBody,
  DialogButton,
  DialogFooter,
  Field,
  findInReactTree,
  Focusable,
  ModalRoot,
  PanelSectionRow,
  showModal,
  Toggle,
} from "@decky/ui";
import { routerHook } from "@decky/api";
import { useEffect } from "react";
import { appidFromGameId } from "../lib/gameId";
import {
  changeUnavailableSettings,
  isUnavailable,
  refreshUnavailable,
  useIsUnavailable,
  useUnavailableSettings,
} from "../lib/unavailableGames";

const GAME_PAGE_ROUTE = "/library/app/:appid";
const NOTICE_KEY = "copydeck-unavailable";

// ── Blocking the launch ───────────────────────────────────────────────────────

const LaunchBlockedModal = ({ appid, gameId, closeModal }: { appid: number; gameId: string; closeModal?: () => void }) => {
  const blocked = useIsUnavailable(appid);
  const name = (window as any).appStore?.GetAppOverviewByAppID?.(appid)?.display_name ?? "This game";
  const play = () => {
    closeModal?.();
    (window as any).SteamClient?.Apps?.RunGame?.(gameId, "", -1, 100);
  };
  return (
    <ModalRoot onCancel={closeModal}>
      <DialogBody>
        <div style={{ fontSize: 18, fontWeight: 600, marginBottom: 12 }}>
          {blocked ? `${name} can't be started right now` : `${name} is ready`}
        </div>
        <div style={{ fontSize: 14 }}>
          {blocked
            ? "The game's files can't be reached. Connect the drive they are on and try again."
            : "The game's files can be reached again."}
        </div>
      </DialogBody>
      <DialogFooter>
        <Focusable style={{ display: "flex", gap: 8 }}>
          {!blocked && <DialogButton onClick={play}>Play</DialogButton>}
          <DialogButton onClick={() => closeModal?.()}>Close</DialogButton>
        </Focusable>
      </DialogFooter>
    </ModalRoot>
  );
};

export function blockUnavailableLaunches(): () => void {
  const apps = (window as any).SteamClient?.Apps;
  const registration = apps?.RegisterForGameActionStart?.((actionId: number, gameId: string, action: string) => {
    if (action !== "LaunchApp") return;
    const appid = appidFromGameId(gameId);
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
      <b>Can't be started right now.</b> The game's files can't be reached.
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

const SettingToggle = (props: { label: string; description: string; value: boolean; onChange: (v: boolean) => void }) => (
  <PanelSectionRow>
    <Field
      label={<span style={{ fontSize: 13 }}>{props.label}</span>}
      description={<span style={{ fontSize: 11, color: "#888" }}>{props.description}</span>}
    >
      <Focusable>
        <Toggle value={props.value} onChange={props.onChange} />
      </Focusable>
    </Field>
  </PanelSectionRow>
);

export const UnavailableGameSettings = () => {
  const { check, markCovers } = useUnavailableSettings();
  return (
    <>
      <SettingToggle
        label="Check if Lutris Games Can Start"
        description="When on, a Lutris game whose files can't be reached, for example because its drive isn't connected, shows a notice on its page and can't be started."
        value={check}
        onChange={(v) => changeUnavailableSettings({ check: v })}
      />
      {check && (
        <SettingToggle
          label="Mark Covers Too"
          description="When on, the covers of these games get a small mark. A Steam update can break this part."
          value={markCovers}
          onChange={(v) => changeUnavailableSettings({ markCovers: v })}
        />
      )}
    </>
  );
};
