# Storage Cleaner

A storage scanner and cleaner for Windows. It scans a drive (read only), shows where the space went, and lets you pick what to clean. Nothing is deleted until you tick it and confirm it in a review dialog.

It runs on your own machine and opens in its own window. Nothing is uploaded anywhere.

## Open the app
**[Download StorageCleaner.exe](https://github.com/FlandyKumara/storage-cleaner/releases/latest/download/StorageCleaner.exe)**, then double-click it. No install and no Python needed.

The same file is at the top of this repository as [`StorageCleaner.exe`](StorageCleaner.exe), so if you cloned or downloaded the folder, just double-click it there.

Other downloads are on the [Releases page](https://github.com/FlandyKumara/storage-cleaner/releases/latest):
- **[StorageCleaner-Setup.exe](https://github.com/FlandyKumara/storage-cleaner/releases/latest/download/StorageCleaner-Setup.exe)** installs it with a Start menu entry and an optional desktop shortcut.

The files are not code-signed, so Windows SmartScreen may say "Windows protected your PC" the first time. Click **More info**, then **Run anyway**. Right-click and choose **Run as administrator** for a fuller scan.

### Updates
When the app opens it checks GitHub for a newer release. If there is one, a notice in the lower right offers **Update now**: the program downloads the new `StorageCleaner.exe`, checks it against the size and SHA-256 listed on GitHub, swaps it in and starts again. Your files are not touched. If anything fails, the old version stays. A copy installed in Program Files downloads and opens the installer instead.

To update by hand, double-click `update.bat` in the same folder as `StorageCleaner.exe`.

> **Use at your own risk.** The program deletes files when you confirm it. It refuses to touch system folders, but you are the one who picks what goes. Read the review dialog before pressing **Clean now**.

![Title screen with the Start scan button](docs/title.png)

![Drive summary with the tile stack](docs/summary.png)

![Cache list with two items selected](docs/list.png)

![Review dialog listing what will be deleted permanently](docs/review.png)

## Run from source
Needs Windows (tested on Windows 11) and Python 3 (written and tested on 3.13). Download or clone this folder, then double-click `run.bat`, or from a terminal:

```
python main.py
```

Right-click `run.bat` and choose **Run as administrator** for a fuller scan. Without administrator rights some folders cannot be read.

With `pywebview` installed (`pip install pywebview`) it opens in its own window. Without it, the page opens in your browser (Chrome or Edge 117+, Firefox 119+).

The flow: title screen (press **Start scan**), a drive summary, then a list for each category you open.

Other options:
- `python main.py --browser` opens the page in your browser instead of the app window.
- `python main.py --report` prints a summary in the terminal and opens no page.
- `python main.py --root "D:\some\folder"` scans one folder or drive instead of the system drive.
- Games installed outside the Steam default folder: set `STORAGE_CLEANER_GAME_DIRS` to the folders that hold one folder per game, separated by `;`, before starting.

## What it does
- **Cache and temporary files** are deleted permanently: browsers (Chrome, Edge, Brave, Firefox, Opera, Vivaldi), apps (Spotify, Teams, Slack, WhatsApp, Zoom, Discord, VS Code), launchers (Steam, Epic), developer caches (npm, pip, conda, Cargo, Go, Gradle and more), the thumbnail cache, Windows Update and Delivery Optimization files, shader caches and crash dumps. Only the cache folders are taken: logins, chats, downloaded songs and games stay. Files in use are skipped, and a row shows which app to close first.
- **Personal files** (installers, archives, large files, old downloads, duplicates, dependency folders such as `node_modules`) go to the Recycle Bin, so space is freed only after you empty it.
- **Games, installed apps, and system items** are only listed, with the official way to remove them. Games are grouped by launcher, and Docker and WSL disks come with the commands that shrink them.
- A folder map, file search, and file-type totals help you look around. They never delete anything.
- Each page keeps its explanation behind a small **?** next to the title, so the lists stay short.
- **Background**: the **Change background** button (bottom right of the title screen, and in the top bar) lets you use any picture on your PC instead of the default art. Drag the picture and use the zoom slider to pick which part shows. A copy is kept in `%LOCALAPPDATA%\StorageCleaner`, and **Use default art** brings the original back.

## Safety rules
- Scanning only reads.
- Windows, Program Files, ProgramData, AppData, `.git`, and program folders cannot be deleted from the file lists.
- Junctions and symlinks are never followed.
- The page is served on `127.0.0.1` only, checks the Host header, and needs a random token that is printed when the program starts.
- A duplicate group is skipped if every copy is selected, so one copy always stays.
- Every deletion is logged: in the `logs` folder next to the program when run from source, or in `%LOCALAPPDATA%\StorageCleaner\logs` for the .exe.

## Limits
- Windows only.
- Without administrator rights, some folders are not read.
- The size of WinSxS is overcounted because of hardlinks.
- Duplicates are only checked for files of 5 MB or more, outside AppData and program folders.

## Tests
```
python -m unittest discover tests
```
The tests work inside a temporary folder they create themselves.

## Releasing a new version
1. Double-click `release.bat`.
2. Type the new version number (for example `1.2.0`: raise the middle number for new features, the last one for fixes). It runs the safety tests, shows what changed, and asks before it builds `StorageCleaner.exe` into the top folder, commits, tags and pushes.
3. GitHub builds both .exe files in about 5 minutes and adds them to a new release on the Releases page, with notes listing the changes. Progress shows on the **Actions** tab.

To build the .exe on your own PC without releasing, double-click `build.bat`. It puts `StorageCleaner.exe` in the top folder (the installer goes to `dist`).

## Design
See [DESIGN.md](DESIGN.md). The look is inspired by game home-screen menus (stacked light tiles over a dark scene). The background art is an original drawing, and no artwork, logo, or font from any game is used.

## License
MIT. See [LICENSE](LICENSE).
