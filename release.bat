@echo off
rem Double-click to publish a new version to GitHub Releases. It asks before it commits or pushes anything.
cd /d "%~dp0"
python release.py
pause
