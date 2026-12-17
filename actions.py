"""The only module that deletes anything."""
import ctypes
import datetime
import os
import stat
import sys
import time
from ctypes import wintypes

import rules
from scanner import is_link, long_path

if getattr(sys, "frozen", False):
    # The bundle unpacks to a temp folder, so keep logs somewhere permanent.
    LOG_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "StorageCleaner", "logs")
else:
    LOG_DIR = os.path.join(rules.APP_DIR, "logs")


def log(line):
    os.makedirs(LOG_DIR, exist_ok=True)
    name = datetime.date.today().isoformat() + ".log"
    with open(os.path.join(LOG_DIR, name), "a", encoding="utf-8") as f:
        f.write(f"{datetime.datetime.now():%H:%M:%S}  {line}\n")


def has_link_in_path(path):
    """True if the path or any of its parents is a junction or symlink."""
    current = os.path.abspath(path)
    while os.path.dirname(current) != current:
        try:
            if is_link(os.lstat(long_path(current))):
                return True
        except OSError:
            return True
        current = os.path.dirname(current)
    return False


def clear_folder(root, hours, keep=frozenset(), only=()):
    """Permanently delete what is inside a cache folder. The folder itself stays. Locked files are skipped.

    With `only` (file name patterns), just the matching files directly inside it; subfolders are not entered."""
    freed = removed = skipped = 0
    if has_link_in_path(root):
        return freed, removed, 1
    cutoff = time.time() - hours * 3600

    def walk(folder, top):
        nonlocal freed, removed, skipped
        try:
            entries = list(os.scandir(folder))
        except OSError:
            skipped += 1
            return
        for entry in entries:
            if top and entry.name.lower() in keep:
                continue
            try:
                st = entry.stat(follow_symlinks=False)
                if is_link(st):
                    continue  # never follow a link out of the folder
                if only and (stat.S_ISDIR(st.st_mode) or not rules.name_matches(entry.name, only)):
                    continue
                if stat.S_ISDIR(st.st_mode):
                    walk(entry.path, False)
                    try:
                        os.rmdir(entry.path)
                    except OSError:
                        pass  # still has content
                elif st.st_mtime <= cutoff:
                    os.remove(entry.path)
                    freed += st.st_size
                    removed += 1
            except OSError:
                skipped += 1

    walk(long_path(root), True)
    return freed, removed, skipped


class _FileOp(ctypes.Structure):
    _fields_ = [("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT), ("pFrom", ctypes.c_void_p),
                ("pTo", ctypes.c_void_p), ("fFlags", ctypes.c_ushort),
                ("fAnyOperationsAborted", wintypes.BOOL), ("hNameMappings", ctypes.c_void_p),
                ("lpszProgressTitle", wintypes.LPCWSTR)]


def recycle(path):
    """Move to the Recycle Bin. Windows asks first if the file does not fit there."""
    path = os.path.abspath(path)
    if rules.is_protected(path):
        raise PermissionError("protected location")
    if not os.path.exists(path):
        raise FileNotFoundError("no longer exists")
    if has_link_in_path(path):
        raise PermissionError("path goes through a junction or symlink")
    if len(path) >= 260:
        raise OSError("path is too long for the Recycle Bin, delete it by hand")
    buffer = ctypes.create_unicode_buffer(path + "\0")
    delete, allow_undo, no_confirm, warn_if_permanent = 3, 0x40, 0x10, 0x4000
    op = _FileOp(None, delete, ctypes.cast(buffer, ctypes.c_void_p), None,
                 allow_undo | no_confirm | warn_if_permanent, False, None, None)
    code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if code or op.fAnyOperationsAborted:
        raise OSError(f"cancelled or failed (code {code})")


def empty_recycle_bin():
    code = ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 0x1 | 0x2 | 0x4)
    ok = code in (0, -2147418113)  # E_UNEXPECTED is returned when it is already empty
    log(f"kosongkan recycle bin -> {'ok' if ok else code}")
    return ok


def clean(selected, items, duplicate_groups):
    """selected: the ticked ids. Only ids from the scan result are accepted."""
    chosen = [items[i] for i in dict.fromkeys(selected) if i in items]
    chosen_paths = {i["path"] for i in chosen if i["kind"] != "cache"}
    blocked = set()
    for group in duplicate_groups:
        # At least one copy must stay.
        survivors = [p for p in group if p not in chosen_paths and os.path.exists(p)]
        if not survivors:
            blocked.update(group)
    results = []
    for item in chosen:
        if item["kind"] == "cache":
            freed = removed = skipped = 0
            for root in item["roots"]:
                f, r, s = clear_folder(root, item["hours"], rules.KEEP_NAMES, item["only"])
                freed, removed, skipped = freed + f, removed + r, skipped + s
            log(f"cache {item['title']}: {removed} files, {freed} bytes, {skipped} skipped")
            results.append({"name": item["title"], "ok": True, "freed": freed, "recycled": 0,
                            "message": f"{removed} files deleted, {skipped} skipped"})
            continue
        path = item["path"]
        try:
            if path in blocked:
                raise PermissionError("all copies were selected, keep at least one")
            recycle(path)
            log(f"recycle {path} ({item['size']} bytes)")
            results.append({"name": path, "ok": True, "freed": 0, "recycled": item["size"],
                            "message": "moved to Recycle Bin"})
        except OSError as error:
            log(f"gagal {path}: {error}")
            results.append({"name": path, "ok": False, "freed": 0, "recycled": 0, "message": str(error)})
    return results
