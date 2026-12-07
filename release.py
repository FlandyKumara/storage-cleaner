"""Publish a new version: python release.py (or double-click release.bat).

It sets the version, runs the safety tests, builds StorageCleaner.exe into this folder
(so it sits at the top of the repo, ready to click), commits, tags vX.Y.Z and pushes.
GitHub then builds the .exe files again and puts them on the Releases page.
"""
import re
import shutil
import subprocess
import sys

import version


def git(*args, check=True):
    return subprocess.run(["git", *args], check=check, capture_output=True, text=True).stdout.strip()


def suggest(current):
    major, minor, _ = (int(n) for n in current.split("."))
    return f"{major}.{minor + 1}.0"


def build_exe():
    print("\nBuilding StorageCleaner.exe (takes a minute or two)...")
    steps = [[sys.executable, "-m", "pip", "install", "--quiet", "pywebview", "pyinstaller"],
             [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed",
              "--name", "StorageCleaner", "--add-data", "ui.html;.", "main.py"]]
    for step in steps:
        if subprocess.run(step).returncode:
            sys.exit("The build failed. Nothing was committed or pushed.")
    shutil.copy2("dist/StorageCleaner.exe", "StorageCleaner.exe")


def main():
    current = version.__version__
    if git("tag", "--list", f"v{current}"):
        default = suggest(current)
    else:
        default = current  # this version was never released, so release it as is
    print(f"Current version: {current}")
    print("Use x.y.z: raise the middle number for new features, the last one for fixes.")
    new = input(f"New version [{default}]: ").strip().lstrip("v") or default
    if not re.fullmatch(r"\d+\.\d+\.\d+", new):
        sys.exit(f"'{new}' is not in x.y.z form.")
    if git("tag", "--list", f"v{new}"):
        sys.exit(f"v{new} already exists. Pick a higher number.")

    changes = git("status", "--short")
    print("\nFiles that go into this release:" if changes else "\nNo changed files besides the version.")
    if changes:
        print(changes)

    print("\nRunning the safety tests...")
    if subprocess.run([sys.executable, "-m", "unittest", "discover", "tests"]).returncode:
        sys.exit("Tests failed. Nothing was committed or pushed.")

    if input(f"\nCommit, tag v{new} and push to GitHub? Type yes: ").strip().lower() != "yes":
        sys.exit("Stopped. Nothing was committed or pushed.")

    with open("version.py", "w", encoding="utf-8") as f:
        f.write(f'"""The app version. release.bat changes it; the release workflow checks the tag matches."""\n'
                f'__version__ = "{new}"\n')
    build_exe()
    branch = git("branch", "--show-current")
    git("add", "-A")
    git("commit", "-m", f"Release v{new}")
    git("tag", "-a", f"v{new}", "-m", f"Storage Cleaner v{new}")
    subprocess.run(["git", "push", "origin", branch], check=True)
    subprocess.run(["git", "push", "origin", f"v{new}"], check=True)

    remote = git("remote", "get-url", "origin").removesuffix(".git")
    print(f"\nPushed v{new}. GitHub is building the .exe files now (about 5 minutes).")
    print(f"Progress: {remote}/actions")
    print(f"Release:  {remote}/releases/tag/v{new}")


if __name__ == "__main__":
    main()
