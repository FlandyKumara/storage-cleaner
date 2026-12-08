"""Drive scanner (read only, never changes a file)."""
import array
import ctypes
import hashlib
import os
import queue
import stat
import threading
import time

ATTR_REPARSE = 0x400
ATTR_SPARSE = 0x200
ATTR_COMPRESSED = 0x800
# OneDrive "online only" files: they take no disk space, and reading them would download them.
ATTR_CLOUD = 0x1000 | 0x40000 | 0x400000
# Reparse tags that point somewhere else (junctions and symlinks).
LINK_TAGS = {0xA0000003, 0xA000000C}


# Joins the file names of one folder. Windows does not allow it in a file name.
SEP = "\0"


def size_on_disk(path, logical):
    k32 = ctypes.windll.kernel32
    k32.GetCompressedFileSizeW.restype = ctypes.c_uint32
    high = ctypes.c_uint32(0)
    low = k32.GetCompressedFileSizeW(long_path(path), ctypes.byref(high))
    if low == 0xFFFFFFFF and k32.GetLastError():
        return logical
    return (high.value << 32) + low


def long_path(path):
    if os.name == "nt" and not path.startswith("\\\\?\\"):
        return "\\\\?\\" + os.path.abspath(path)
    return path


def short_path(path):
    return path[4:] if path.startswith("\\\\?\\") else path


def is_link(st):
    attrs = getattr(st, "st_file_attributes", 0)
    if stat.S_ISLNK(st.st_mode):
        return True
    return bool(attrs & ATTR_REPARSE) and getattr(st, "st_reparse_tag", 0) in LINK_TAGS


class Scan:
    """A full drive can hold over a million files, so they are not kept as one Python object each.

    Per folder only the file names are kept, joined into one string; sizes, dates and the
    online-only flag sit in flat arrays. files_in() and files hand out the usual
    (folder, name, size_on_disk, mtime, online_only) rows one at a time.
    """

    def __init__(self, root, workers=8):
        self.root = os.path.abspath(root)
        self.workers = workers
        self.folders = {}      # folder -> [total_size, file_count]
        self.children = {}     # folder -> (subfolders)
        self._names = {}       # folder -> (first index in the arrays, names joined by SEP)
        self._sizes = array.array("q")
        self._mtimes = array.array("d")
        self._cloud = bytearray()
        self.files = _AllFiles(self)
        self.denied = []
        self.count = 0
        self.bytes = 0
        self.current = ""
        self.seconds = 0.0

    def files_in(self, folder):
        """The files directly inside one folder."""
        found = self._names.get(folder)
        if not found:
            return
        start, joined = found
        names = joined.split(SEP)
        end = start + len(names)
        for name, size, mtime, cloud in zip(names, self._sizes[start:end], self._mtimes[start:end],
                                            self._cloud[start:end]):
            yield folder, name, size, mtime, cloud == 1

    def joined_names(self):
        """(folder, every file name in it joined by SEP), for a quick text search."""
        return ((folder, joined) for folder, (_, joined) in self._names.items())

    def run(self):
        start = time.time()
        todo = queue.Queue()
        todo.put(self.root)
        lock = threading.Lock()

        def worker():
            while True:
                folder = todo.get()
                if folder is None:
                    return
                try:
                    self._read(folder, todo, lock)
                finally:
                    todo.task_done()

        threads = [threading.Thread(target=worker, daemon=True) for _ in range(self.workers)]
        for t in threads:
            t.start()
        todo.join()
        for _ in threads:
            todo.put(None)
        self._add_up()
        self.seconds = time.time() - start
        return self

    def _read(self, folder, todo, lock):
        names, sizes, mtimes, cloud_flags, subs, own = [], [], [], [], [], 0
        try:
            with os.scandir(long_path(folder)) as it:
                for entry in it:
                    try:
                        st = entry.stat(follow_symlinks=False)
                        if is_link(st):
                            continue
                        if stat.S_ISDIR(st.st_mode):
                            subs.append(os.path.join(folder, entry.name))
                            continue
                        attrs = getattr(st, "st_file_attributes", 0)
                        cloud = bool(attrs & ATTR_CLOUD)
                        size = st.st_size
                        if cloud:
                            size = 0
                        elif attrs & (ATTR_SPARSE | ATTR_COMPRESSED):
                            size = size_on_disk(os.path.join(folder, entry.name), size)
                        names.append(entry.name)
                        sizes.append(size)
                        mtimes.append(st.st_mtime)
                        cloud_flags.append(cloud)
                        own += size
                    except OSError:
                        continue
        except OSError:
            with lock:
                self.denied.append(folder)
        joined = SEP.join(names)
        with lock:
            if names:
                self._names[folder] = (len(self._sizes), joined)
                self._sizes.extend(sizes)
                self._mtimes.extend(mtimes)
                self._cloud.extend(cloud_flags)
            self.folders[folder] = [own, len(names)]
            self.children[folder] = tuple(subs)
            self.count += len(names)
            self.bytes += own
            self.current = folder
        for sub in subs:
            todo.put(sub)

    def _add_up(self):
        for folder in sorted(self.folders, key=lambda p: p.count(os.sep), reverse=True):
            if folder == self.root:
                continue
            parent = os.path.dirname(folder)
            if parent in self.folders:
                self.folders[parent][0] += self.folders[folder][0]
                self.folders[parent][1] += self.folders[folder][1]


class _AllFiles:
    """Every scanned file, folder by folder, as (folder, name, size_on_disk, mtime, online_only)."""

    def __init__(self, scan):
        self._scan = scan

    def __iter__(self):
        scan = self._scan
        for folder in list(scan._names):
            yield from scan.files_in(folder)


def _digest(path, limit=None):
    h = hashlib.blake2b()
    with open(long_path(path), "rb") as f:
        if limit:
            h.update(f.read(limit))
            f.seek(0, os.SEEK_END)
            f.seek(max(f.tell() - limit, 0))
            h.update(f.read(limit))
        else:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
    return h.digest()


def find_duplicates(candidates, progress=lambda text: None):
    """candidates: [(path, size)]. Result: [(size, [path, ...])] with identical content."""
    by_size = {}
    for path, size in candidates:
        by_size.setdefault(size, []).append(path)
    groups = []
    todo = [(s, p) for s, p in by_size.items() if len(p) > 1]
    for index, (size, paths) in enumerate(sorted(todo, reverse=True), 1):
        progress(f"checking duplicates {index}/{len(todo)}")
        for narrowed in _split(paths, lambda p: _digest(p, 65536)):
            for same in _split(narrowed, _digest):
                # A hardlink is one file with two names, not a copy.
                unique = {}
                for p in same:
                    try:
                        st = os.stat(long_path(p))
                    except OSError:
                        continue
                    unique.setdefault((st.st_dev, st.st_ino), p)
                if len(unique) > 1:
                    groups.append((size, sorted(unique.values())))
    return groups


def _split(paths, key):
    out = {}
    for p in paths:
        try:
            out.setdefault(key(p), []).append(p)
        except OSError:
            continue
    return [g for g in out.values() if len(g) > 1]
