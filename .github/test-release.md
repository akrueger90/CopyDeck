**Test version, not an official CopyDeck release.** It combines all changes from the `feat/*` branches of this fork. The automated tests pass. Back up your saves and the Lutris settings first (`~/.local/share/lutris` and `~/.config/lutris`, or `~/.var/app/net.lutris.Lutris` for the Flatpak), and start with one small game that is easy to reinstall.

Changed since 0.2.0-test.6:
- With Steam set to German, everything in CopyDeck is now in German, including the file browser, **Select Games**, the copy and uninstall windows, the copy progress and error messages

Changed in 0.2.0-test.6, after another review of all changes:
- Continuing an interrupted Move or copy starts a large file again if it changed in the meantime. Before, the copy could end up with a mix of old and new data
- Files that were removed from a game while its copy was interrupted don't come back
- Overwrite and Move also protect Lutris games that have no .exe in their settings, and games whose settings are missing
- Lutris games that share a folder are listed with the reason why they can't be sorted, copied or moved
- A collection folder made by hand is used even if its name has characters such as `:`
- An interrupted sort is repaired in one more case
- Turning off **Enable Lutris Support** also hides the Lutris games under **Select Games**
- **Update CopyDeck** waits until copying has finished

Changed in 0.2.0-test.5:
- **Update CopyDeck** at the bottom of the panel looks for a newer test version, and Decky then asks whether to install it
- The newest test version is always at `github.com/akrueger90/CopyDeck/releases/download/test/CopyDeck.zip`

Changed in 0.2.0-test.4:
- Only the code was tidied up: whole game folders have a module of their own, and duplicated code is shared. Nothing should behave differently

Changed in 0.2.0-test.3:
- German texts when Steam is set to German.
- **Sort Lutris Games** at the top of the panel, once a drive has collection folders
- "Offer Move" is now called "Show Move" in both places
- Move keeps the original if anything in Lutris would still lead into it, and follows paths written with `~` or through a link
- Overwrite checks the free space first, and never replaces a folder that another Lutris game may use
- Unticking a game frees its destination for another one
- Drive changes are noticed while a game is copied or moved
- The launch check follows "Enable Lutris Support", and never blocks a game when it isn't certain which one is meant

New, all optional and off by default:
- **Whole Lutris Game Folders**: copy a Lutris game with its prefix and everything else, with a destination per drive and folders named after Steam collections
- **Show Move**: remove the original once the copy is complete and Lutris uses it
- Sort existing games into collection folders
- Copy or move several Lutris games at once
- **Check if Lutris Games Can Start**: a notice, and no launch, while a game's drive isn't connected

Repaired:
- The game menu entry is back on the current Steam client
- Copying a Lutris game keeps its subfolder and long paths intact

Install: Decky settings, turn on Developer mode, then Developer, Install Plugin from URL, with the address of the zip below.
