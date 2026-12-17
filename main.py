"""Storage Cleaner: run `python main.py`, then choose what to clean yourself."""
import argparse
import ctypes
import heapq
import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import actions
import rules
import scanner
import settings
import updater
from version import __version__


class State:
    def __init__(self, root):
        self.root = root
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        self.ready = False
        self.started = False
        self.error = ""
        self.phase = "scanning files"
        self.scan = scanner.Scan(self.root)
        self.report = {}
        self.items = {}
        self.groups = []

    def start(self):
        """Start the scan in the background. A second call while it runs does nothing."""
        if not self.started:
            self.started = True
            threading.Thread(target=self.run, daemon=True).start()

    def status(self):
        usage = shutil.disk_usage(self.root)
        return {"started": self.started, "ready": self.ready, "error": self.error, "phase": self.phase,
                "files": self.scan.count, "bytes": self.scan.bytes, "current": self.scan.current,
                "root": self.scan.root, "total": usage.total, "used": usage.used, "free": usage.free,
                "version": __version__}

    def run(self):
        self.started = True
        try:
            scan = self.scan.run()
            self.phase = "sorting"
            caches = rules.cache_items(scan)
            sections = rules.review_items(scan)
            dupes = scanner.find_duplicates(rules.duplicate_candidates(scan),
                                            lambda text: setattr(self, "phase", text))
            dupes.sort(key=lambda g: -g[0] * (len(g[1]) - 1))
            dup_items, self.groups = [], []
            for g, (size, paths) in enumerate(dupes[:200]):
                self.groups.append(paths)
                for n, path in enumerate(paths):
                    dup_items.append({"id": f"dup:{g}:{n}", "kind": "file", "path": path, "size": size,
                                      "mtime": os.path.getmtime(path), "group": g})
            sections.append({"id": "dup", "title": "Duplicate files (identical content)",
                             "line": "One copy in each group always stays.",
                             "note": "Files in a group are exactly the same. If you tick every copy in a group, the whole group is skipped.",
                             "items": dup_items})
            self.items = {i["id"]: i for i in caches + [i for s in sections for i in s["items"]]}
            usage = shutil.disk_usage(scan.root)
            self.report = {
                "root": scan.root, "total": usage.total, "used": usage.used, "free": usage.free,
                "scanned": scan.bytes, "files": scan.count, "folders": len(scan.folders),
                "denied": len(scan.denied), "seconds": round(scan.seconds, 1),
                "admin": bool(ctypes.windll.shell32.IsUserAnAdmin()),
                "caches": caches, "sections": sections,
                "system": rules.system_notes(scan), "apps": rules.installed_apps(),
                "extensions": extensions(scan),
            }
            self.ready = True
        except Exception as error:  # shown on the page instead of vanishing in the thread
            self.error = repr(error)
            raise

    def folder(self, path):
        scan = self.scan
        path = path or scan.root
        if path not in scan.folders:
            return None
        rows = [{"name": os.path.basename(c), "path": c, "size": scan.folders[c][0],
                 "count": scan.folders[c][1], "dir": True} for c in scan.children.get(path, [])]
        rows += [{"name": n, "path": os.path.join(f, n), "size": s, "dir": False}
                 for f, n, s, *_ in scan.files_in(path)]
        rows.sort(key=lambda r: -r["size"])
        parent = None if path == scan.root else os.path.dirname(path)
        return {"path": path, "parent": parent, "size": scan.folders[path][0], "rows": rows[:500],
                "more": max(len(rows) - 500, 0)}

    def search(self, text):
        text = text.lower().strip()
        if len(text) < 2:
            return []
        scan = self.scan
        # Folders whose joined names contain the text at all, then the files themselves.
        hits = (f for folder, joined in scan.joined_names() if text in joined.lower()
                for f in scan.files_in(folder) if text in f[1].lower())
        return [{"path": os.path.join(f[0], f[1]), "size": f[2]}
                for f in heapq.nlargest(300, hits, key=lambda f: f[2])]


class Update:
    """Asks GitHub for a newer release in the background and installs it when the user says so."""

    def __init__(self, check=updater.check, install=updater.install, start=updater.start, quit=None):
        self._check, self._install, self._start = check, install, start
        self.quit = quit or (lambda: None)
        self.lock = threading.Lock()
        self.release = None
        self.info = {"state": "checking", "version": "", "can_install": updater.frozen()}

    def begin(self):
        threading.Thread(target=self.look, daemon=True).start()

    def look(self):
        try:
            self.release = self._check()
        except (OSError, ValueError):
            self.info["state"] = "offline"  # no internet: say nothing
            return
        if self.release:
            self.info.update(state="available", version=self.release["version"], page=self.release["page"])
        else:
            self.info["state"] = "none"

    def status(self):
        return dict(self.info)

    def install(self):
        """Start the download. False if there is nothing to install or it is already running."""
        with self.lock:
            if not self.release or self.info["state"] not in ("available", "failed") or not self.info["can_install"]:
                return False
            self.info.update(state="downloading", done=0, total=0, error="")
        threading.Thread(target=self._run, daemon=True).start()
        return True

    def _run(self):
        def progress(done, total):
            self.info.update(done=done, total=total)
        try:
            kind, path = self._install(self.release, progress=progress)
            self._start(path)
        except (OSError, updater.UpdateError) as error:
            self.info.update(state="failed", error=str(error))
            return
        self.info.update(state="restarting", kind=kind)
        # Give the page a moment to show the message, then close so the new copy takes over.
        threading.Timer(1.5, self.quit).start()


def quit_app():
    try:
        import webview
        for window in list(webview.windows):
            window.destroy()
    except Exception:
        pass
    threading.Timer(3, lambda: os._exit(0)).start()


def extensions(scan):
    totals = {}
    for _, name, size, *_ in scan.files:
        entry = totals.setdefault(os.path.splitext(name)[1].lower() or "(no extension)", [0, 0])
        entry[0] += size
        entry[1] += 1
    top = sorted(totals.items(), key=lambda e: -e[1][0])[:30]
    return [{"ext": e, "size": s, "count": c} for e, (s, c) in top]


def make_handler(state, token, update=None):
    update = update or Update()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def send(self, body, code=200, kind="application/json"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", kind + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def allowed(self, need_token=True):
            # The Host check stops other websites from reaching this local server (DNS rebinding).
            port = self.server.server_address[1]
            if self.headers.get("Host") not in (f"127.0.0.1:{port}", f"localhost:{port}"):
                return False
            return not need_token or secrets.compare_digest(self.headers.get("X-Token", ""), token)

        def do_GET(self):
            url = urlparse(self.path)
            query = parse_qs(url.query)
            if url.path == "/":
                if not self.allowed(False):
                    return self.send({"error": "access denied"}, 403)
                with open(os.path.join(rules.APP_DIR, "ui.html"), "rb") as f:
                    return self.send(f.read(), kind="text/html")
            if not self.allowed():
                return self.send({"error": "access denied"}, 403)
            if url.path == "/api/status":
                return self.send(state.status())
            if url.path == "/api/background/view":
                return self.send(settings.load_view())
            if url.path == "/api/update":
                return self.send(update.status())
            if url.path == "/api/background":
                found = settings.load_background()
                return self.send(found[0], kind=found[1]) if found else self.send(b"", 204)
            if not state.ready:
                return self.send({"error": "the scan is not finished"}, 409)
            if url.path == "/api/report":
                return self.send(state.report)
            if url.path == "/api/folder":
                found = state.folder(query.get("path", [""])[0])
                return self.send(found or {"error": "not found"}, 200 if found else 404)
            if url.path == "/api/search":
                return self.send(state.search(query.get("q", [""])[0]))
            self.send({"error": "not found"}, 404)

        def do_POST(self):
            if not self.allowed():
                return self.send({"error": "access denied"}, 403)
            length = int(self.headers.get("Content-Length") or 0)
            if self.path == "/api/background":
                if length > settings.MAX_BACKGROUND:
                    return self.send({"error": "The picture is larger than 25 MB."}, 413)
                error = settings.save_background(self.rfile.read(length))
                return self.send({"error": error}, 400) if error else self.send({"ok": True})
            if self.path == "/api/update/install":
                if not update.info["can_install"] and update.release:
                    webbrowser.open(update.release["page"])  # running from source: show the download page
                    return self.send({"ok": True, "opened": True})
                if not state.lock.acquire(blocking=False):
                    return self.send({"error": "files are being cleaned, try again when it is done"}, 409)
                try:
                    started = update.install()
                finally:
                    state.lock.release()
                return self.send({"ok": True}) if started else self.send({"error": "no update to install"}, 409)
            if self.path == "/api/background/reset":
                settings.clear_background()
                return self.send({"ok": True})
            body = json.loads(self.rfile.read(length) or b"{}")
            if self.path == "/api/background/view":
                settings.save_view(body)
                return self.send(settings.load_view())
            if self.path == "/api/reveal":
                path = body.get("path", "")
                # Only paths that really are in the scan result.
                if state.ready and (path in state.scan.folders or os.path.dirname(path) in state.scan.folders) \
                        and os.path.exists(path) and '"' not in path:
                    subprocess.Popen(f'explorer /select,"{path}"')
                    return self.send({"ok": True})
                return self.send({"ok": False}, 404)
            if self.path == "/api/scan":
                with state.lock:
                    if state.error:
                        state.reset()  # allow another try after a failure
                    state.start()
                return self.send({"ok": True})
            if not state.ready or not state.lock.acquire(blocking=False):
                return self.send({"error": "busy, try again"}, 409)
            try:
                if self.path == "/api/clean":
                    return self.send(actions.clean(body.get("ids", []), state.items, state.groups))
                if self.path == "/api/empty-bin":
                    return self.send({"ok": actions.empty_recycle_bin()})
                if self.path == "/api/rescan":
                    state.reset()
                    state.start()
                    return self.send({"ok": True})
                self.send({"error": "not found"}, 404)
            finally:
                state.lock.release()

    return Handler


def gb(n):
    return f"{n / 1024 ** 3:,.2f} GB"


def print_report(state):
    r = state.report
    print(f"{r['root']}  total {gb(r['total'])} | used {gb(r['used'])} | free {gb(r['free'])}")
    print(f"scanned {r['files']:,} files ({gb(r['scanned'])}) in {r['seconds']} seconds; "
          f"{r['denied']} folders could not be read; admin={r['admin']}")
    print("\n== Top folders ==")
    for row in state.folder("")["rows"][:15]:
        print(f"  {gb(row['size']):>12}  {row['path']}")
    print("\n== Cache / temporary ==")
    for item in r["caches"]:
        print(f"  {gb(item['size']):>12}  {item['title']}")
    print(f"  TOTAL {gb(sum(i['size'] for i in r['caches']))}")
    for section in r["sections"]:
        items = section["items"]
        total = sum(i["size"] for i in items)
        if section["id"] == "dup":
            total -= sum({i["group"]: i["size"] for i in items}.values())
        print(f"\n== {section['title']}: {len(items)} item, {gb(total)} ==")
        for item in items[:12]:
            print(f"  {gb(item['size']):>12}  {item['path']}")
    print("\n== System ==")
    for note in r["system"]:
        print(f"  {gb(note['size']):>12}  {note['title']}")
    print("\n== Largest apps ==")
    for app in r["apps"][:20]:
        print(f"  {gb(app['size']):>12}  {app['name']}")


def serve_forever(server):
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


def open_window(server, url):
    """Show the page in its own app window. Returns False if no window could be made."""
    try:
        import webview
    except ImportError:
        return False
    threading.Thread(target=server.serve_forever, daemon=True).start()
    webview.create_window(f"Storage Cleaner {__version__}", url, width=1280, height=820, min_size=(960, 640))
    webview.start()
    server.shutdown()
    return True


def main():
    parser = argparse.ArgumentParser(description="Scan and clean up laptop storage.")
    parser.add_argument("--root", default=rules.DRIVE, help="drive or folder to scan")
    parser.add_argument("--report", action="store_true", help="print a summary only, without the web page")
    parser.add_argument("--port", type=int, default=0)
    parser.add_argument("--no-browser", action="store_true", help="start the server without opening anything")
    parser.add_argument("--browser", action="store_true", help="open in the default browser instead of the app window")
    parser.add_argument("--update", action="store_true", help="update StorageCleaner.exe to the newest release (update.bat)")
    args = parser.parse_args()
    if args.update:
        raise SystemExit(updater.run_from_command_line())
    if updater.frozen():
        threading.Thread(target=updater.clean_leftovers, args=(sys.executable, 10), daemon=True).start()
    state = State(args.root)
    if args.report:
        state.run()
        print_report(state)
        return
    token = secrets.token_urlsafe(24)
    update = Update(quit=quit_app)
    update.begin()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), make_handler(state, token, update))
    url = f"http://127.0.0.1:{server.server_address[1]}/#{token}"
    print("Open:", url, flush=True)
    if args.no_browser:
        serve_forever(server)
    elif args.browser or not open_window(server, url):
        webbrowser.open(url)
        serve_forever(server)


if __name__ == "__main__":
    main()
