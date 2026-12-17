# Design direction: Storage Cleaner

Design Read: a Windows utility for people whose storage is almost full, using the visual language of a game home screen (stacked light tiles over a background scene). Dials: ENERGY 3 / RHYTHM 3 / MOTION 2.

## Three screens
1. Title: the name over the background art, one light slab holding the Start scan button, then the real percentage and a striped bar while scanning.
2. Summary: the left reads the drive (a ring for percent used, drive name, skipped folders if any, disk band); the right is a stack of tilted tiles, each opening a list.
3. List: dark category tabs on the left (the active one turns light), a light panel on the right, a selection tray at the bottom, and a review dialog.

## Reference
The home screen of a popular mobile game: a full-bleed scene behind, mixed-size white tiles tilted slightly in 3D, bold labels with small grey captions, one big number with a small unit, and a single cyan tile. Only the shape language is borrowed. No logo, character, icon, font, or asset from the game is used.

## Decisions and why
- Background art: a night-time container yard, drawn by hand as inline SVG in `ui.html`. Storage is the theme, so it fits the app. No human figures.
- One fixed look (dark behind, light tiles in front) that does not follow the Windows theme: the art is the identity, and light tiles over a dark scene are the reference's signature.
- A dark scrim over the art, thicker on screens with more text, so text contrast holds.
- A cut bottom-right corner is the motif shared by every light surface (tiles, slab, panel, dialog).
- The tilted tile stack only appears on wide screens. On phones the tiles sit flat in two columns.
- Tile size follows the weight of its content: the cache tile is the largest (focal point), "Check first" is wide, and the view-only tools are small.
- Cyan marks only the main action (Start scan, Open the list, Review before cleaning). Yellow means "check first", red means permanent deletion, and orange appears only in the disk band for games.
- Big numbers with small units, set in Bahnschrift (ships with Windows): size is the main information. Body text stays Segoe UI so paths are easy to read.
- The red diagonal warning stripe appears only when something will be deleted permanently.
- Motion: a striped bar while scanning, and tiles sliding in from the right when the summary appears. Animation is always on (the owner's choice), so there is no Animation button.
- Custom background: the user can swap the art for any picture on their PC. The same scrim sits on top, so text contrast holds whatever the picture is. The picture is stored by the program in `%LOCALAPPDATA%\StorageCleaner`, because the page gets a new port (and so empty browser storage) every run.
- Little text on screen: a tab shows its title, its tag and, only where it prevents a mistake, one short line. Every other explanation sits behind a small square "?" next to the title it explains (a 44px button, closed at first, read out by screen readers).
- Row actions are icon buttons with a tooltip and a label for screen readers: folder = open location, right arrow = open folder, down arrow = show locations.
- One name per thing everywhere: Safe to clean, Check first, Games and tips, Installed apps.
- Games of one library share a header with the uninstall step written once. Search shows 50 results at a time.
