"""Updates StorageCleaner.exe to the newest release on GitHub.

check() asks GitHub which release is newest. install() downloads the new .exe next to the
running one, checks its size and SHA-256 against what GitHub lists, then swaps the files:
the running .exe is renamed to StorageCleaner.exe.old (Windows allows renaming a running
program) and the new one takes its name. If any step fails, the old file is put back.
The .old copy is removed the next time the program starts, so a broken download never
leaves the user without a working program.
"""
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.request

from version import __version__

REPO = "FlandyKumara/storage-cleaner"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
PAGE = f"https://github.com/{REPO}/releases/latest"
DOWNLOADS = f"https://github.com/{REPO}/releases/download/"
EXE = "StorageCleaner.exe"
SETUP = "StorageCleaner-Setup.exe"
HEADERS = {"User-Agent": "StorageCleaner-updater", "Accept": "application/vnd.github+json"}


class UpdateError(Exception):
    pass


def parse_version(text):
    """'v1.2.0' -> (1, 2, 0). None for anything else."""
    found = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", (text or "").strip())
    return tuple(int(n) for n in found.groups()) if found else None


def frozen():
    """True when running as the built StorageCleaner.exe (not from python main.py)."""
    return bool(getattr(sys, "frozen", False))


def check(timeout=5, url=API):
    """Newest release, or None if it is not newer than this version. Raises OSError/ValueError offline."""
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=timeout) as res:
        release = json.loads(res.read())
    latest = parse_version(release.get("tag_name"))
    if release.get("draft") or release.get("prerelease") or not latest or latest <= parse_version(__version__):
        return None
    assets = {a.get("name"): a for a in release.get("assets", [])}
    return {"version": ".".join(map(str, latest)), "page": release.get("html_url") or PAGE,
            "exe": _asset(assets.get(EXE)), "setup": _asset(assets.get(SETUP))}


def _asset(asset):
    """Only files from this repository's own release downloads, with a size and a SHA-256."""
    if not asset or not str(asset.get("browser_download_url", "")).startswith(DOWNLOADS):
        return None
    digest = str(asset.get("digest") or "")
    if not digest.startswith("sha256:") or not asset.get("size"):
        return None
    return {"url": asset["browser_download_url"], "size": int(asset["size"]), "sha256": digest[7:].lower()}


def download(asset, target, timeout=60, progress=lambda done, total: None):
    """Download to target and check size, SHA-256 and that it is a Windows program. Removes target on failure."""
    try:
        h = hashlib.sha256()
        done = 0
        with urllib.request.urlopen(urllib.request.Request(asset["url"], headers=HEADERS), timeout=timeout) as res, \
                open(target, "wb") as f:
            while chunk := res.read(1 << 16):
                done += len(chunk)
                if done > asset["size"]:
                    raise UpdateError("the download is larger than GitHub says it should be")
                h.update(chunk)
                f.write(chunk)
                progress(done, asset["size"])
        if done != asset["size"]:
            raise UpdateError("the download is incomplete")
        if h.hexdigest() != asset["sha256"]:
            raise UpdateError("the download does not match the checksum on GitHub")
        with open(target, "rb") as f:
            if f.read(2) != b"MZ":
                raise UpdateError("the download is not a Windows program")
    except BaseException:
        try:
            os.remove(target)
        except OSError:
            pass
        raise


def swap(current, new):
    """Put new in place of current; current is kept as current + '.old'. Rolls back on failure."""
    old = current + ".old"
    if os.path.exists(old):
        os.remove(old)
    os.replace(current, old)
    try:
        os.replace(new, current)
    except OSError:
        os.replace(old, current)
        raise


def clean_leftovers(exe, tries=1, wait=1.0):
    """Remove the backup and any half download left by an earlier update. Only these two names.

    Right after an update the old program may still be closing, so it can try a few times.
    """
    for attempt in range(tries):
        left = [p for p in (exe + ".old", exe + ".new") if os.path.exists(p)]
        for path in left:
            try:
                os.remove(path)
            except OSError:
                pass
        if not any(os.path.exists(p) for p in left):
            return
        time.sleep(wait)


def can_write(folder):
    try:
        with tempfile.TemporaryFile(dir=folder):
            return True
    except OSError:
        return False


def start(path, *args):
    """Start a fresh copy of the program, not tied to this one's unpacked files."""
    env = dict(os.environ, PYINSTALLER_RESET_ENVIRONMENT="1")
    subprocess.Popen([path, *args], env=env, close_fds=True,
                     creationflags=subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP)


def fetch(asset, target, progress, tries=3):
    """download() with a few more tries when the connection stalls or drops. A bad file is not retried."""
    for attempt in range(1, tries + 1):
        try:
            return download(asset, target, progress=progress)
        except OSError:
            if attempt == tries:
                raise
            time.sleep(2 * attempt)


def install(release, exe=None, progress=lambda done, total: None):
    """Install the release. Returns the program to start afterwards ('exe' or 'setup', path).

    The .exe is swapped in place when its folder can be written; an installed copy (in
    Program Files) gets the installer instead, which asks Windows for permission itself.
    """
    exe = exe or sys.executable
    folder = os.path.dirname(exe)
    if release.get("exe") and can_write(folder):
        new = exe + ".new"
        fetch(release["exe"], new, progress)
        try:
            swap(exe, new)
        except OSError as error:
            os.remove(new)
            raise UpdateError(f"could not replace {os.path.basename(exe)} ({error.strerror or error})")
        return "exe", exe
    if release.get("setup"):
        setup = os.path.join(tempfile.gettempdir(), f"StorageCleaner-Setup-{release['version']}.exe")
        fetch(release["setup"], setup, progress)
        return "setup", setup
    raise UpdateError("this release has no file this program can install, download it from " + release["page"])


def message(text, title="Storage Cleaner update", error=False):
    """A plain Windows message box, for update.bat where there is no window or console."""
    import ctypes
    ctypes.windll.user32.MessageBoxW(None, text, title, 0x10 if error else 0x40)


def run_from_command_line():
    """python main.py --update / StorageCleaner.exe --update (what update.bat does)."""
    if not frozen():
        message("You are running Storage Cleaner from its source code. Update it with  git pull  instead.\n"
                f"Or download the newest StorageCleaner.exe from {PAGE}")
        return 0
    try:
        release = check(timeout=15)
    except (OSError, ValueError) as error:
        message(f"Could not reach GitHub to check for updates.\n\n{error}", error=True)
        return 1
    if not release:
        message(f"Storage Cleaner {__version__} is the newest version.")
        return 0
    try:
        kind, path = install(release)
    except (OSError, UpdateError) as error:
        message(f"The update to {release['version']} failed. Nothing was changed.\n\n{error}", error=True)
        return 1
    if kind == "exe":
        message(f"Storage Cleaner was updated to {release['version']}. It starts when you press OK.")
    start(path)
    return 0
