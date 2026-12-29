**Test version, not an official CopyDeck release.** It combines all changes from the `feat/*` branches of this fork. The automated tests pass. Back up your saves and `~/.local/share/lutris` first, and start with one small game that is easy to reinstall.

Changed since 0.2.0-test.1:
- Move has its own switch among the settings for the game menu, and shows without Copy
- A game folder that is named like the game's collection has to be confirmed first, and is no longer the example in the drive settings

New, all optional and off by default:
- **Whole Lutris Game Folders**: copy a Lutris game with its prefix and everything else, with a destination per drive and folders named after Steam collections
- **Offer Move**: remove the original once the copy is complete and Lutris uses it
- Sort existing games into collection folders
- Copy or move several Lutris games at once
- **Check if Lutris Games Can Start**: a notice, and no launch, while a game's drive isn't connected

Repaired:
- The game menu entry is back on the current Steam client
- Copying a Lutris game keeps its subfolder and long paths intact

Install: Decky settings, turn on Developer mode, then Developer, Install Plugin from URL, with the address of the zip below.
