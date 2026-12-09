@echo off
rem Double-click to update StorageCleaner.exe in this folder to the newest version on GitHub.
rem The app also offers updates by itself when it opens; this is the manual way.
cd /d "%~dp0"
if exist StorageCleaner.exe (
    start "" StorageCleaner.exe --update
) else (
    python main.py --update
)
