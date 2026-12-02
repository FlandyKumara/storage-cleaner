# Storage Cleaner

A storage scanner and cleaner for Windows. It scans a drive (read only), shows where the space went, and lets you pick what to clean. Nothing is deleted until you tick it and confirm it in a review dialog.

It runs a small web server on your own machine and opens its page in your browser. Nothing is uploaded anywhere, and it needs no packages beyond Python.

> **Use at your own risk.** The program deletes files when you confirm it. It refuses to touch system folders, but you are the one who picks what goes. Read the review dialog before pressing **Clean now**.

![Title screen with the Start scan button](docs/title.png)

![Drive summary with the tile stack](docs/summary.png)

![Cache list with two items selected](docs/list.png)

![Review dialog listing what will be deleted permanently](docs/review.png)

## Requirements
- Windows (tested on Windows 11)
- Python 3 (written and tested on 3.13)
- A current browser (Chrome or Edge 117+, Firefox 119+, Safari 17.4+)

## Run it
Download or clone this folder, then double-click `run.bat`, or from a terminal:

```
python main.py
```

Right-click `run.bat` and choose **Run as administrator** for a fuller scan. Without administrator rights some folders cannot be read.

The flow: title screen (press **Start scan**), a drive summary, then a list for each category you open.

Other options:
- `python main.py --report` prints a summary in the terminal and opens no page.
- `python main.py --root "D:\some\folder"` scans one folder or drive instead of the system drive.
- Games installed outside the Steam default folder: set `STORAGE_CLEANER_GAME_DIRS` to the folders that hold one folder per game, separated by `;`, before starting.

## What it does
- **Cache and temporary files** (browsers, npm, pip, shader caches, crash dumps, and more) are deleted permanently. Files in use are skipped.
- **Personal files** (installers, archives, large files, old downloads, duplicates, dependency folders such as `node_modules`) go to the Recycle Bin, so space is freed only after you empty it.
- **Games, installed apps, and system items** are only listed, with the official way to remove them.
- A folder map, file search, and file-type totals help you look around. They never delete anything.

## Safety rules
- Scanning only reads.
- Windows, Program Files, ProgramData, AppData, `.git`, and program folders cannot be deleted from the file lists.
- Junctions and symlinks are never followed.
- The page is served on `127.0.0.1` only, checks the Host header, and needs a random token that is printed when the program starts.
- A duplicate group is skipped if every copy is selected, so one copy always stays.
- Every deletion is logged in the `logs` folder next to the program.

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

## Design
See [DESIGN.md](DESIGN.md). The look is inspired by game home-screen menus (stacked light tiles over a dark scene). The background art is an original drawing, and no artwork, logo, or font from any game is used.

## License
MIT. See [LICENSE](LICENSE).
