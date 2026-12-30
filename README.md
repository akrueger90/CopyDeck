# CopyDeck

A Decky Loader plugin for the Steam Deck that copies games and non-Steam titles between drives — instead of Valve's move-only option.

> **This is a test version from a fork, not an official CopyDeck release.** It adds the following to [CopyDeck](https://github.com/geecaleb/CopyDeck):
>
> - [Whole Lutris game folders](#whole-lutris-game-folders), with collection folders, moving and sorting
> - A [launch check](#non-steam--lutris-games) for Lutris games whose drive isn't connected
> - [German](#languages) texts
> - Repairs: the game menu entries show up on the current Steam client again, and copying a Lutris game keeps its subfolders and long paths intact
>
> Back up your saves and the Lutris settings first (`~/.local/share/lutris` and `~/.config/lutris`, or `~/.var/app/net.lutris.Lutris` for the Flatpak), and start with one small game that is easy to reinstall.

> **Note:** After copying a Steam game, **restart Steam** (or for an external drive, eject and re-insert it) before the game appears in your library.

## Features

### Steam Games

- **Copy via context menu** — Focus any installed game, press **Start → Copy To... →** pick a destination drive. The full game folder and `appmanifest_<AppID>.acf` are copied so Steam sees it on the destination when mounted (after a Steam restart).
- **Bulk copy from the Quick Access panel** — Open CopyDeck from the Quick Access Menu, select multiple games, press **Copy selected to...**, and choose a drive. Everything runs in a background queue with per-job progress bars.
- **Optional extras per copy** — Choose to also copy Workshop content, Proton compatdata (saves / prefix), and shader cache alongside the game files.
- **Conflict handling** — If files already exist at the destination you get a prompt to skip duplicates or overwrite all.
- **Duplicate installs supported** — Having the same game on two drives at once works fine; just avoid mounting both simultaneously if you want to avoid Steam's update manager seeing two installs.

### Non-Steam & Lutris Games

- **Copy non-Steam shortcuts** — Copy the game folder of any non-Steam shortcut to a configurable destination path, with optional compatdata copying.
- **Set target path** — After copying, CopyDeck can automatically (or on demand) update the shortcut's Exe and Start Dir fields to point at the new location, so you can launch from the copied drive without editing anything manually.
- **Target history** — CopyDeck remembers up to 6 previous copy destinations per game. One tap swaps the shortcut back and forth between locations.
- **Lutris support** — Detects Lutris-managed shortcuts and updates the Lutris `pga.db` database and per-game YAML config when you set a new target path, keeping Lutris in sync automatically.
- **ROM detection** — Configurable scan depth for ROM-based non-Steam shortcuts.
- **Launch check for Lutris games** — With **Check if Lutris Games Can Start** on, a Lutris game whose files can't be reached, for example because its drive isn't connected, shows a notice on its page and can't be started until the files are back. **Mark Covers Too** adds a small mark to the covers of these games. Off by default.

### Whole Lutris Game Folders

Optional, and off by default. Turn on **Whole Lutris Game Folders** under **Non-Steam** in the CopyDeck panel. It needs **Enable Lutris Support**.

- **Copy the whole folder** — A Lutris game is copied with its prefix and everything else in its folder, and Lutris is set to the new location. A copy that was interrupted can be continued.
- **A destination per drive** — Choose the folder for games on each drive. A preview shows where a game will end up.
- **Collection folders** — Turn them on per drive to put each game in a folder named after its Steam collection, e.g. `Games/<collection>/<game>`. If a game is in several collections, CopyDeck asks which one to use.
- **Move** — **Show Move** adds a **Move** entry to the menu of Lutris games. The original is removed only once the copy is complete and Lutris uses it.
- **Sort existing games** — **Sort Lutris Games** at the top of the panel, which appears once a drive has collection folders, sorts the games in a drive's folder for games into their collection folders.
- **Several games at once** — Lutris games are listed by drive under **Select Games**, to copy or move them together.

### File Browser

- **Built-in file browser** — Browse any mounted drive from inside the plugin panel. Supports copy, move, rename, delete, create folder/file, and symlink creation.
- **Archive support** — Extract and compress files as `.tar.gz` or `.zip` directly from the browser.
- **Multi-tab browsing** — Each mounted drive gets its own tab; add custom tabs pinned to any path. Tabs are persistent across sessions.
- **PDF preview** — Render PDF pages inline for a quick look without leaving Game Mode.

### Queue & Progress

- Real-time progress bars with speed readout (B/s → GB/s) and bytes transferred.
- Pause, resume, or cancel individual jobs or entire groups.
- Option to remove partial files on cancel.
- Completed jobs stay visible until manually cleared.

### Drive Tools

- **Drive info** — See free/total space per drive in the selector.
- **Eject drives** — Safely unmount a drive from the plugin panel.
- **Orphan scanner** — Find and clean up leftover ACF manifests, game folders without manifests, orphaned compatdata, shader caches, and workshop content.

### Languages

English and German, following Steam's language. The file browser and some of the copy and uninstall windows are in English only.

### Uninstall

Uninstall games (or batch-uninstall selected games) with granular control: delete game files, ACF, compatdata, shader cache, and/or workshop content independently.

## Install the test version

1. In Decky's settings, turn on **Developer mode**.
2. Under **Developer**, enter this address at **Install Plugin from URL**. It always leads to the newest test version:

   ```
   github.com/akrueger90/CopyDeck/releases/download/test/CopyDeck.zip
   ```

To update later, press **Update CopyDeck** at the bottom of the CopyDeck panel. What changed is listed under [Releases](https://github.com/akrueger90/CopyDeck/releases).

## Install the official version

### Option A — Install as ZIP (manual)

1. On your Steam Deck, go to **Settings → System** and enable **Developer Mode**.
2. Open **Decky Loader → Settings** and enable **Allow installation from ZIP files**.
3. Download **CopyDeck.zip** from the latest [GitHub Release](https://github.com/geecaleb/CopyDeck/releases/latest).
4. In Decky, choose **Install from ZIP** and select the downloaded file.

### Option C — Extract manually

1. Download **CopyDeck.zip** from the latest [GitHub Release](https://github.com/geecaleb/CopyDeck/releases/latest).
2. Extract it so you have `~/homebrew/plugins/CopyDeck/` (with `main.py`, `plugin.json`, and `dist/` inside).
3. Restart Decky Loader or reload plugins.

## Build from source

```bash
npm install
bash deploy.sh
# then:
cp -r deploy/CopyDeck ~/homebrew/plugins/
```

## Requirements

- Steam Deck running SteamOS with Decky Loader installed.
- At least two Steam library locations (e.g. internal storage + SD card or external USB drive).

## Usage Tips

- **Non-Steam target path** — In the plugin settings you can configure a default destination subfolder for non-Steam copies (e.g. `Games/NonSteam`). Each drive gets a configurable slot so copies land exactly where you want them.
- **Lutris prefix destination** — Set a separate destination path for Lutris Wine prefixes so your saves and prefix don't end up inside the game folder. Not used while **Whole Lutris Game Folders** is on.
- **Auto set target** — Enable "Auto set target" in settings to have CopyDeck automatically update a non-Steam shortcut's launch paths right after a copy completes, with no extra steps.
- **Context menu toggles** — Each entry in the game context menu (Copy, Move, Uninstall, Browse, Set Target) can be individually shown or hidden from the CopyDeck settings panel.

## License

MIT
