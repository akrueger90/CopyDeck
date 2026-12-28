# Reading Steam collections from a Decky plugin

Researched 2026-12-28 by reading source code. Nothing was run on a device.

## Short answer

- Use the frontend global `window.collectionStore`. `GetCollectionListForAppID(appid)` returns the collections that contain an app, and **non-Steam shortcuts work the same way as Steam games**.
- Then filter on `bIsEditable`. Without it, the list can also contain Steam's computed "installed locally" collection in Game Mode.
- Wait for `App.WaitForServicesInitialized()` first. CopyDeck [already does this](https://github.com/akrueger90/copydeck/blob/9a1719b9e960a675e64de45e2f08419c5596fa34/src/patch.tsx#L98-L105) for its shortcut list.
- Shortcut appids are **unsigned 32-bit** in the store. CopyDeck's backend already [reads `shortcuts.vdf` as unsigned](https://github.com/akrueger90/copydeck/blob/9a1719b9e960a675e64de45e2f08419c5596fa34/main.py#L426), so the ids should match with no conversion.
- Do not build a disk fallback. Steam keeps shortcut membership in a different file from the collection names, so a reader of only `cloud-storage-namespace-1.json` would miss the shortcuts.

"Steam UI" below means Valve's shipped client JavaScript as mirrored by SteamDatabase, at commit `9cbe9f5` (2026-12-27). The mirror's release channel (stable or beta) was not checked. Its variable names are minified and its line numbers change with every client update. `ui.js` is about 14 MB, so GitHub may not render the line links; the file can be read from a clone.

## The store

Steam assigns [`window.collectionStore`](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L432929) itself. It is not a Decky API. Current decky-frontend-lib (5.0.4) has [community-written types](https://github.com/SteamDeckHomebrew/decky-frontend-lib/blob/2e6689eb6696f44aca31995263c25209e30e2e85/src/globals/stores/collectionstore.ts#L365-L544). The [published 4.11.3 package](https://registry.npmjs.org/@decky%2fui/-/ui-4.11.3.tgz), which CopyDeck locks, has none, so CopyDeck must declare a small interface.

| Member | What it does |
|---|---|
| [`GetCollectionListForAppID(id)`](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L432666-L432673) | Goes through `userCollections`, skips system ids and `uncategorized`, keeps those where `apps.has(id)` |
| [`userCollections`](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L432363-L432376) | Despite the name, also includes Favorites, soundtracks, Uncategorized and, in the gamepad UI, `local-install` |
| `GetCollection(id)`, [`GetUserCollectionsByName(name)`](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L432779) | Look up by id or by name |

Each collection has [`id`, `displayName`, `apps` (a Set of appids), `allApps` and `visibleApps` (app overviews)](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L431633-L431673). `visibleApps` leaves out hidden games, so use `apps` for membership.

## Kinds of collection

| Kind | Id | How to recognise it |
|---|---|---|
| User-made | [`uc-` + 9 random bytes in base64](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L431981-L431984) | [`bIsEditable`](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L431817-L431821) is true |
| From an old tag | [`from-tag-<name>`](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L431907-L431916) | Editable |
| Made by Steam ROM Manager | [`srm-...`](https://github.com/SteamGridDB/steam-rom-manager/blob/a02608984941eea9361afbc4a7b1fe2a162845e8/src/lib/category-manager.ts#L121) | Editable by the same rule (inferred) |
| Dynamic (filter-based) | As user-made | Editable, and [`bIsDynamic`](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L431808-L431810) is true |
| Favorites, Hidden | `favorite`, `hidden` | [System ids](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L432747-L432755), so not editable |
| Computed | [`uncategorized`, `type-games`, `local-install`, `deck-desktop-apps`, ...](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L431941-L431978) | Base class, where [`bIsEditable` is always false](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L431706-L431708) |
| Partner (EA) | `partner-ea-access` | Not editable |

- System names are [localized](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L432701-L432739). Compare ids, never names such as "Favorites".
- Dynamic membership is [filter matches, plus manual additions, minus manual removals](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L431751-L431760). `apps` holds the result. It can change by itself, which makes a dynamic collection a poor folder name.
- `local-install` is missing from the system-id check, so `GetCollectionListForAppID` can return it (read from the code). In the gamepad UI it [excludes shortcuts](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L432353-L432362), so only installed Steam games are affected.

## Shortcut appids

- The app overview declares [`appid` as uint32](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L154601), and collections store `overview.appid`.
- Tools that parse `shortcuts.vdf` as signed must convert. SteamGridDB's plugin compares after [`(appid & 0xffffffff) \| 0x80000000`](https://github.com/SteamGridDB/decky-steamgriddb/blob/ad8e414305c617679b2ba3827a581c8036ab85c8/main.py#L104). In JavaScript the conversion is `id >>> 0`.
- `gameid` is a separate 64-bit value. Steam ROM Manager builds it as [`(appid << 32) \| 0x02000000`](https://github.com/SteamGridDB/steam-rom-manager/blob/a02608984941eea9361afbc4a7b1fe2a162845e8/src/lib/helpers/steam/generate-app-id.ts#L23-L25). Do not look up collections with it.
- Inferred: the context menu's appid is the same number, because CopyDeck already uses it as the key into its unsigned `shortcuts.vdf` map.

## When it is ready

1. After login, Steam starts CloudStorage, then AppStore, [then CollectionStore, then the rest](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L441304-L441407). `WaitForServicesInitialized()` resolves after all of them.
2. CollectionStore is [filled during its own init](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L432075-L432088), because registering for changes [calls back at once with every stored key](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L162462-L162469).
3. Before that, `collectionsFromStorage` is undefined and `userCollections` throws (inferred from the code). Wrap reads in `try`.
4. If startup fails, Steam logs the error and never sets the ready flag, so the promise may never resolve (inferred). Do not block the menu on it.

Later cloud changes update the store live. Reading it at the moment the user selects Copy avoids caching and stale data.

## Code sketch (untested)

```ts
interface SteamCollection { id: string; displayName: string; bIsEditable: boolean; bIsDynamic: boolean; apps: { has(id: number): boolean } }

/** null = could not read; [] = the game is in no user collection */
export function getUserCollections(appid: number): SteamCollection[] | null {
  try {
    const store = (window as any).collectionStore;
    if (!store?.userCollections) return null;
    const id = appid >>> 0; // no-op for ids that are already unsigned
    return (store.userCollections as SteamCollection[])
      .filter((c) => c.bIsEditable && !c.bIsDynamic && c.apps.has(id));
  } catch {
    return null;
  }
}
```

This filters `userCollections` directly because more plugins use it than `GetCollectionListForAppID`; the result should be the same.

## Who relies on it, and how fragile it is

- [TabMaster](https://github.com/Tormak9970/TabMaster/blob/345f6b48d23e6f5fd10f540dae47938f9131fd3b/src/components/filters/FilterOptions.tsx#L69-L76) lists `userCollections` and uses `bIsEditable` to tell user-made ones apart. It declares `GetCollectionListForAppID` in its types but does not call it.
- [MoonDeck](https://github.com/FrogTheFrog/moondeck/blob/d8b641c4595c1ac36668359334d230027aea9c45/src/steam-utils/removeShortcut.ts#L47-L52) checks `collection.apps.has(appId)` for **shortcuts**, which is exactly this use case.
- MoonDeck also warns that the built-in non-Steam collection [can be null when the UI is not visible](https://github.com/FrogTheFrog/moondeck/blob/d8b641c4595c1ac36668359334d230027aea9c45/src/steam-utils/getAllNonSteamAppIds.ts#L19-L21). Avoid `deckDesktopApps`.
- Steam makes no promise to keep this API. TabMaster broke after a [July 2026 client update](https://github.com/Tormak9970/TabMaster/issues/357), but in its patch of the library page, not in `collectionStore`.
- Judgement: medium-low fragility for reading. It is still undocumented, so treat a failed read as "unknown" and tell the user.

## Reading from disk instead

| File (under `userdata/<id>/`) | Contents |
|---|---|
| `config/cloudstorage/cloud-storage-namespace-1.json` | Collection names, Steam game ids and filters. It is a list of [`user-collections.<id>` entries](https://github.com/SteamGridDB/steam-rom-manager/blob/a02608984941eea9361afbc4a7b1fe2a162845e8/src/lib/category-manager.ts#L108-L133) whose `value` is JSON inside a string; skip `is_deleted` ones |
| `config/localconfig.vdf`, key `user-collections` | **Shortcut membership**, by collection id, without names |
| `7/remote/sharedconfig.vdf` | Older categories. Depressurizer [still imports it by default](https://github.com/Depressurizer/Depressurizer/blob/e1a0e111a09701cbeaf9c78e33288af1ba281c29/src/Depressurizer.Core/Models/GameList.cs#L635-L643). That it is stale on current clients is inferred |

The split is explicit in Steam's code: on save, [shortcuts go to `localData` and everything else to `roamingData`](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L431869-L431878). `localData` has only an id and app lists, and is written to [local storage](https://github.com/SteamDatabase/SteamTracking/blob/9cbe9f540b056b47af10e3f8c7e8a7ab0a7120f9/ClientExtracted/steamui/ui.js#L432841-L432846) through `SteamClient.Storage`, which decky-frontend-lib documents as [`localconfig.vdf`](https://github.com/SteamDeckHomebrew/decky-frontend-lib/blob/2e6689eb6696f44aca31995263c25209e30e2e85/src/globals/steam-client/Storage.ts#L6). A [SteamTinkerLaunch investigation](https://github.com/sonic2kk/steamtinkerlaunch/issues/949) reports the same from real files, with unsigned ids. An outside tool can still put shortcut ids in the cloud file, and Steam merges both lists on load.

A fallback is therefore possible but **not wise**: it must join two files in different formats, cannot evaluate dynamic filters, and may lag behind the running client (inferred). The backend is only used while the frontend runs, so it adds little. Never write these files.

## Recommendation

1. Read `collectionStore` in the frontend when the user selects Copy, and pass the chosen **name** to the backend.
2. Use editable, non-dynamic collections only. Dynamic ones could be a later option.
3. A game can be in several collections. One match: use it. Several: ask. None, or a failed read: use the existing destination and say so.
4. Clean the name in the backend before using it as a folder. Names are free text, so handle `/`, `..`, control characters, trailing dots and spaces, and characters that exFAT or NTFS reject. If a folder differing only in case exists, reuse it.
5. Renaming a collection will not move folders already on disk. Decide in the spec whether that matters.

## Still to test on a device

- [ ] A shortcut in a user collection is found, with the context-menu appid equal to the `shortcuts.vdf` one.
- [ ] Results are the same in Game Mode and Desktop Mode, and right after a cold boot.
- [ ] An installed Steam game does not report `local-install` once filtered.
- [ ] A shortcut newly added to a collection shows up without restarting Steam.
- [ ] Behaviour offline, and with several Steam accounts.
- [ ] The current stable client matches the mirrored code read here.
