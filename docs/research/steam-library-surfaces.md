# Which Steam Game Mode surfaces can show "drive not connected"?

Researched 2026-12-28 by reading source code. Nothing was run on a device. "Verified live" below means that plugin's author says so in a comment, not that we checked it. Items marked **Inferred** are our reasoning.

## Short answer

- **Launches: yes, they can be cancelled, including non-Steam shortcuts.** Listen with `SteamClient.Apps.RegisterForGameActionStart` and call `CancelGameAction(gameActionId)` synchronously. This is the most reliable hook, because it doesn't touch Steam's React tree. The catch: the callback's second argument is a 64-bit **game ID**, not the appid, for shortcuts.
- **Game page: yes.** Inserting a banner in `/library/app/:appid` is the common pattern. It has moderate fragility.
- **Covers (home, library, collections): yes, for shortcuts too, but no stable API exists.** Plugins either draw over the DOM or patch Steam's tile component. Treat covers as best effort.
- **Play button: possible, but the most fragile.** One plugin gives shortcuts Steam's own "unavailable" button state. Cancelling the launch gives the same protection for much less risk.
- **Largest current risk:** Steam's client moved from webpack to ES modules in late 2026. `@decky/ui` 5 [dropped webpack support](https://github.com/SteamDeckHomebrew/decky-frontend-lib/commit/63fe76046d4e46dbcc99688c6848e188604fc842), and Decky Loader added [support for "new Steam Betas (only)"](https://github.com/SteamDeckHomebrew/decky-loader/commit/24082fe63cdcdf41993f9e1430d1405152a2c930). See [CopyDeck's own menu patch](#effect-on-copydecks-existing-menu-patch).

## Surfaces

| Surface | Possible for shortcuts? | How | Precedent | Fragility |
|---|---|---|---|---|
| Home covers | Yes | DOM overlay, or patch the shared tile component | Drive Label, Non-Steam Badges; Unifideck (tile component) | High |
| Library grid | Yes | Same | Same | High |
| Collections | Yes, by the same scan or tile (**inferred** for Drive Label; its README doesn't name collections) | Same | Non-Steam Badges, Unifideck | High |
| Game page banner | Yes | Route patch, then insert into `InnerContainer` | ProtonDB Badges, MoonDeck, Non-Steam Badges | Medium |
| Play button look | Yes | Patch Steam's button component and give it a proxied app overview | Unifideck | Very high |
| Replace the whole play section | Yes | Remove Steam's overview panel and render your own | RomM Tender | High: you must rebuild the native page |
| Launch attempt | Yes | `RegisterForGameActionStart` + `CancelGameAction` | MoonDeck, RomM Tender, Memcard | Low to medium |

### Covers: two techniques

**1. DOM overlay.** [Drive Label](https://github.com/DavidDeNicola/decky-drive-label/blob/a3899853a455811087c5ef0b908e4e6295f22ee2/README.md) is almost our feature: it labels covers with the drive a game is on, on the home shelf, the large home cover and the library grid, for Steam games and shortcuts.
- It takes the Big Picture document from `findSP()` ([L89-95](https://github.com/DavidDeNicola/decky-drive-label/blob/a3899853a455811087c5ef0b908e4e6295f22ee2/src/index.tsx#L89-L95)), watches it with a `MutationObserver` ([L267-281](https://github.com/DavidDeNicola/decky-drive-label/blob/a3899853a455811087c5ef0b908e4e6295f22ee2/src/index.tsx#L267-L281)) and appends an absolutely positioned `div` beside each cover image ([L219-258](https://github.com/DavidDeNicola/decky-drive-label/blob/a3899853a455811087c5ef0b908e4e6295f22ee2/src/index.tsx#L219-L258)).
- The appid comes from the image URL; shortcut covers match `customimages/<appid>p.` ([L78-82](https://github.com/DavidDeNicola/decky-drive-label/blob/a3899853a455811087c5ef0b908e4e6295f22ee2/src/index.tsx#L78-L82)). The fallback walks React fiber props ([L105-118](https://github.com/DavidDeNicola/decky-drive-label/blob/a3899853a455811087c5ef0b908e4e6295f22ee2/src/index.tsx#L105-L118)).
- Stated limits: a Steam update can break it, a game **without a cover image gets no label**, and it was tested only on a ROG Ally with CachyOS and Decky 3.2 ([README](https://github.com/DavidDeNicola/decky-drive-label/blob/a3899853a455811087c5ef0b908e4e6295f22ee2/README.md)).
- [Non-Steam Badges](https://github.com/sebet/decky-nonsteam-badges) is a second, independent example. It observes tab panels ([observer.ts L123-171](https://github.com/sebet/decky-nonsteam-badges/blob/d22f34603e58ccaff6380894a5355161717723b6/src/utils/observer.ts#L123-L171)) and reads the tile's `data-id` first, then the image URL, a link, and fiber props ([addBadgeToCapsule.ts L106-190](https://github.com/sebet/decky-nonsteam-badges/blob/d22f34603e58ccaff6380894a5355161717723b6/src/feature/addBadgeToCapsule.ts#L106-L190)). It needs repeated follow-up scans because Steam's grid is virtualized.
- Advantage: failures should be mild (a missing or misplaced badge, not a broken library). **Inferred.**

**2. Patch the tile component.** Unifideck wraps the library tile's `React.memo` type and adds a store badge to shortcut tiles ([tile-store-badge-patch.ts L1-43](https://github.com/mubaraknumann/unifideck/blob/87e553cc0902cdb4ba08e4a21366a2927c3e2040/src/lib/steam-bridge/tile-store-badge-patch.ts#L1-L43)).
- It finds the tile by strings in Steam's bundle and now carries **separate webpack and Vite lookups** ([L128-153](https://github.com/mubaraknumann/unifideck/blob/87e553cc0902cdb4ba08e4a21366a2927c3e2040/src/lib/steam-bridge/tile-store-badge-patch.ts#L128-L153)), added in [a December refactor "due to latest steam webpack changes"](https://github.com/mubaraknumann/unifideck/commit/e5adb4ff61dd13a4e9e1fb1faaffdd4045f1a20b).
- Its comment says Steam hides the Deck compatibility badge on shortcuts, so that corner is free.

Avoid the third option, chaining route patches down to each grid. SteamGridDB does this for square covers, with separate paths for main tabs, user collections and the non-Steam tab ([squareLibraryPatch.tsx](https://github.com/SteamGridDB/decky-steamgriddb/blob/ad8e414305c617679b2ba3827a581c8036ab85c8/src/patches/squareLibraryPatch.tsx)), and has open bugs such as [unresponsive home tabs](https://github.com/SteamGridDB/decky-steamgriddb/issues/187).

### Game page

The common recipe: `routerHook.addPatch("/library/app/:appid", …)`, find `renderFunc`, then use `createReactTreePatcher` to reach the element whose class includes `appDetailsClasses.InnerContainer`, and splice in a component.
- [ProtonDB Badges L11-47](https://github.com/OMGDuke/protondb-decky/blob/59a1f74e7e88aa17a2232b8a7c987f9d78f33636/src/lib/patchLibraryApp.tsx#L11-L47)
- [MoonDeck libaryapp.tsx L14-101](https://github.com/MoonDeckTeam/moondeck/blob/d8b641c4595c1ac36668359334d230027aea9c45/src/routes/libaryapp.tsx), which also reads `app_type` and `appid` from the overview
- [Non-Steam Badges L28-66](https://github.com/sebet/decky-nonsteam-badges/blob/d22f34603e58ccaff6380894a5355161717723b6/src/feature/patchGameDetails.tsx#L28-L66), which uses it for shortcuts

All of these return the tree unchanged if the anchor is missing, so the banner disappears instead of crashing the page. Several plugins splice into the same array, so give our element a unique `key` and never rely on a fixed index.

### Play button

- Unifideck wraps the button's `forwardRef` render and its `OnClick` getter ([action-button-patch.ts L1-121](https://github.com/mubaraknumann/unifideck/blob/87e553cc0902cdb4ba08e4a21366a2927c3e2040/src/lib/steam-bridge/native-app-details/action-button-patch.ts#L1-L121)). It passes a proxied overview with a different `display_status` ([overview-proxy.ts L100-140](https://github.com/mubaraknumann/unifideck/blob/87e553cc0902cdb4ba08e4a21366a2927c3e2040/src/lib/steam-bridge/native-app-details/overview-proxy.ts#L100-L140)). Its "PC unsupported" state maps to a `PlayUnavailable` status with no action ([native-action.ts L42-92](https://github.com/mubaraknumann/unifideck/blob/87e553cc0902cdb4ba08e4a21366a2927c3e2040/src/lib/steam-bridge/native-app-details/native-action.ts#L42-L92)), which is what we would want.
- RomM Tender replaces Steam's overview panel instead ([gameDetailPatch.tsx L163-230](https://github.com/danielcopper/romm-tender/blob/b4a34a8cd5391dc8ee3d576cd814051ad66a130e/frontend/src/bigpicture/patches/gameDetailPatch.tsx#L163-L230)). That also drops native page content.

## Launch interception

**API.** `RegisterForGameActionStart(callback(gameActionId, appId, action, launchSource))` and `CancelGameAction(gameActionId)` are typed in [`@decky/ui`](https://github.com/SteamDeckHomebrew/decky-frontend-lib/blob/2e6689eb6696f44aca31995263c25209e30e2e85/src/globals/steam-client/App.ts#L45-L49). They are reverse-engineered types, not a documented Valve API.

**Who does it**
- [MoonDeck](https://github.com/MoonDeckTeam/moondeck/blob/d8b641c4595c1ac36668359334d230027aea9c45/src/steam-utils/registerForGameLaunchIntercept.ts): the smallest example. It checks `action === "LaunchApp"` and cancels, for shortcuts it manages ([usage L265-285](https://github.com/MoonDeckTeam/moondeck/blob/d8b641c4595c1ac36668359334d230027aea9c45/src/lib/moondeckapplauncher.ts#L265-L285)).
- [RomM Tender L200-302](https://github.com/danielcopper/romm-tender/blob/b4a34a8cd5391dc8ee3d576cd814051ad66a130e/frontend/src/utils/launchInterceptor.ts#L200-L302): for shortcuts. It cancels first, then shows a toast and does not relaunch if the ROM isn't installed. This is the closest match to "drive not connected".
- [Memcard](https://github.com/imahungrypanda/memcard/blob/60b8967daf80682b22bc4d272076f3e1b6385227/decky/src/launchController.ts): cancels synchronously, syncs saves, then relaunches.

**Does cancel work before launch?** RomM Tender's docs say the event arrives [before Steam creates the game's process](https://github.com/danielcopper/romm-tender/blob/b4a34a8cd5391dc8ee3d576cd814051ad66a130e/docs/architecture/save-file-sync-architecture.md). But it can only cancel, not pause. Waiting for a backend answer before cancelling [races the launch and can lose](https://github.com/danielcopper/romm-tender/blob/b4a34a8cd5391dc8ee3d576cd814051ad66a130e/docs/adr/0015-single-launch-gate-cancel-then-relaunch.md). So either:
1. keep the set of unavailable appids in the frontend, updated on `drives_changed`, and decide synchronously (recommended); or
2. cancel first, check, then relaunch with `RunGame(gameId, "", -1, 100)`, with a one-time skip mark so our own relaunch isn't cancelled again.

**The shortcut ID trap.** For shortcuts the callback's `appId` is really `(appid << 32) | 0x02000000` as a decimal string. RomM Tender mistook it for the appid, and its watcher [blocked nothing until this was fixed](https://github.com/danielcopper/romm-tender/blob/b4a34a8cd5391dc8ee3d576cd814051ad66a130e/docs/adr/0015-single-launch-gate-cancel-then-relaunch.md); it says it measured the format on a device on 2026-09-30. [Memcard](https://github.com/imahungrypanda/memcard/blob/60b8967daf80682b22bc4d272076f3e1b6385227/decky/src/launchController.ts#L43-L46) and Unifideck use the same format. Convert with `BigInt`, as in [gameId.ts](https://github.com/danielcopper/romm-tender/blob/b4a34a8cd5391dc8ee3d576cd814051ad66a130e/frontend/src/utils/gameId.ts), or compare with the overview's `gameid` as MoonDeck does.

**Alternatives, not recommended**
- `RegisterForAppLifetimeNotifications` (on `SteamClient.GameSessions`, not `Apps`) reports running or stopped, so it is too late to block. The types also warn that [`unAppID` is 0 for shortcuts](https://github.com/SteamDeckHomebrew/decky-frontend-lib/blob/2e6689eb6696f44aca31995263c25209e30e2e85/src/globals/steam-client/GameSessions.ts#L37-L42), although MoonDeck and RomM Tender match on it. Sources conflict; don't depend on it.
- Patching `RunGame`: Deck Curfew does this [as well as cancelling](https://github.com/MichielSaey/deck-curfew/blob/f610aa949d212bb4c75c1fda60e984568ef43b92/src/enforce.ts#L63-L120). RomM Tender rejected it because it [misses launches that bypass that function](https://github.com/danielcopper/romm-tender/blob/b4a34a8cd5391dc8ee3d576cd814051ad66a130e/docs/adr/0015-single-launch-gate-cancel-then-relaunch.md).

**Where presses come from.** RomM Tender reports that pressing a tile normally opens the game page and doesn't launch; `steam://rungameid` links launch directly ([same ADR](https://github.com/danielcopper/romm-tender/blob/b4a34a8cd5391dc8ee3d576cd814051ad66a130e/docs/adr/0015-single-launch-gate-cancel-then-relaunch.md)). Plugins such as [Straight to Play](https://github.com/pegasd/decky-straight-to-play/blob/55cad0b964e78bf9b9685282bc699837e707e5cd/src/direct-play.ts) make tiles launch directly. The global listener should cover all of these; a changed Play button would not (**inferred**).

## Evidence of recent breakage

| Date (2026) | What broke | Source |
|---|---|---|
| Mar, May, Jun, Sep, Oct | Decky needed fixes for Steam betas | [Mar](https://github.com/SteamDeckHomebrew/decky-loader/commit/b97c27aac4b9ba9a81cda972e65757ec29fa9066), [May](https://github.com/SteamDeckHomebrew/decky-loader/commit/511dd121bdd1cb04f4eb0206bf2df6c2a0d544f8), [Jun](https://github.com/SteamDeckHomebrew/decky-loader/commit/232fadd796087bbcbc4dd080cf12b42bf53b71ce), [Sep](https://github.com/SteamDeckHomebrew/decky-loader/commit/f75dc1df134daf53b1ec02c351b12313c1696a7e), [Oct](https://github.com/SteamDeckHomebrew/decky-loader/commit/ee23786bee76906a578bc28d6eb39f7804a33ace) |
| 29 Jul | Library crashed with TabMaster on a new client | [TabMaster #357](https://github.com/Tormak9970/TabMaster/issues/357) |
| Sep | Decky pages blank; MoonDeck's buttons reported missing | [decky-loader #964](https://github.com/SteamDeckHomebrew/decky-loader/issues/964) |
| Nov | ES-module Steam; `@decky/ui` 5 breaking change | [commit](https://github.com/SteamDeckHomebrew/decky-frontend-lib/commit/63fe76046d4e46dbcc99688c6848e188604fc842) |
| Dec | SteamGridDB reworked class lookups, menu patch and React 19 support | [classes](https://github.com/SteamGridDB/decky-steamgriddb/commit/8706ddf8f95cda24f0f3e3509c83ec6c3a907818), [menu](https://github.com/SteamGridDB/decky-steamgriddb/commit/6dc6872eb5026298755122914c56cf21d98b289f), [React 19](https://github.com/SteamGridDB/decky-steamgriddb/commit/57a036ebd77d82878dbcc9838c1d74cd736f9839) |

We found no report of `CancelGameAction` itself breaking. The search was limited, so that is weak evidence.

### Effect on CopyDeck's existing menu patch

`src/patch.tsx` finds the context menu by searching for the string `().LibraryContextMenu`. SteamGridDB used the same lookup and [replaced it with `findVar`](https://github.com/SteamGridDB/decky-steamgriddb/commit/6dc6872eb5026298755122914c56cf21d98b289f) while moving to the new client. **Inferred:** CopyDeck's menu entries probably don't appear on the new client. Check this before adding more patches.

## Recommendation

1. **Block the launch** with a synchronous cancel and a toast or dialog naming the drive. Let the launch through if the state is unknown.
2. **Add a banner on the game page** through the `InnerContainer` recipe.
3. **Offer a cover badge as an optional setting**, using the DOM overlay. Re-scan on `drives_changed`, and don't fail if nothing matches.
4. **Leave Steam's Play button alone.**

Wrap each surface in its own `try/catch` and setting, so one failing doesn't affect the others. All cleanup belongs in `onDismount`.

## Still unverified: test on a device

- Which Steam client (webpack or ES modules) and Decky version the target runs, and whether CopyDeck's menu entries still appear there.
- That cancelling a **Lutris** shortcut stops it before Lutris starts, and what Steam's launch screen shows afterwards. No Lutris-specific precedent was found.
- The exact `gameId` string for a Lutris shortcut, and whether the overview's `gameid` matches it.
- Whether `appDetailsClasses.InnerContainer` still resolves on the current client.
- Cover badges on home, grid, collections and search; covers without artwork; scrolling cost on a large library.
- Behaviour when another plugin cancels and relaunches the same game, and after sleep with the drive removed.
- Whether an already-open page updates on `drives_changed` without navigating away.
