"""Safety tests. They only work inside a temporary folder they create themselves.  python -m unittest discover tests"""
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import actions  # noqa: E402
import main  # noqa: E402
import rules  # noqa: E402
import scanner  # noqa: E402
import settings  # noqa: E402


def write(path, data=b"x", age_hours=0):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(data)
    stamp = time.time() - age_hours * 3600
    os.utime(path, (stamp, stamp))


class Safety(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        logs = mock.patch.object(actions, "LOG_DIR", os.path.join(self.dir, "logs"))
        logs.start()
        self.addCleanup(logs.stop)
        prefs = mock.patch.object(settings, "SETTINGS_DIR", os.path.join(self.dir, "settings"))
        prefs.start()
        self.addCleanup(prefs.stop)

    def path(self, *parts):
        return os.path.join(self.dir, *parts)

    def junction(self, link, target):
        subprocess.run(["cmd", "/c", "mklink", "/J", link, target], check=True, capture_output=True)
        self.addCleanup(lambda: os.path.isdir(link) and os.rmdir(link))

    def test_clear_keeps_new_files_kept_names_and_root(self):
        write(self.path("cache", "old.bin"), age_hours=48)
        write(self.path("cache", "new.bin"))
        write(self.path("cache", "claude", "keep.bin"), age_hours=48)
        _, removed, _ = actions.clear_folder(self.path("cache"), 24, {"claude"})
        self.assertEqual(removed, 1)
        self.assertTrue(os.path.exists(self.path("cache", "new.bin")))
        self.assertTrue(os.path.exists(self.path("cache", "claude", "keep.bin")))

    def test_clear_never_follows_junction(self):
        write(self.path("personal", "important.txt"), age_hours=48)
        os.makedirs(self.path("cache"))
        self.junction(self.path("cache", "link"), self.path("personal"))
        actions.clear_folder(self.path("cache"), 0)
        self.assertTrue(os.path.exists(self.path("personal", "important.txt")))
        actions.clear_folder(self.path("cache", "link"), 0)
        self.assertTrue(os.path.exists(self.path("personal", "important.txt")))

    def test_scan_skips_junction(self):
        write(self.path("data", "a.bin"), b"abc")
        self.junction(self.path("again"), self.path("data"))
        scan = scanner.Scan(self.dir).run()
        self.assertEqual((scan.count, scan.bytes), (1, 3))

    def test_scan_rows_folder_and_search(self):
        write(self.path("d", "Setup One.exe"), b"abcd", age_hours=48)
        write(self.path("d", "two.txt"), b"ab")
        write(self.path("d", "sub", "setup2.msi"), b"a")
        os.makedirs(self.path("empty"))
        state = main.State(self.dir)
        scan = state.scan.run()
        rows = sorted(scan.files)
        self.assertEqual([(os.path.relpath(f, self.dir), n, s, c) for f, n, s, _, c in rows],
                         [("d", "Setup One.exe", 4, False), ("d", "two.txt", 2, False),
                          (os.path.join("d", "sub"), "setup2.msi", 1, False)])
        self.assertAlmostEqual(rows[0][3], time.time() - 48 * 3600, delta=60)
        self.assertEqual(list(scan.files_in(self.path("empty"))), [])
        view = state.folder(self.path("d"))
        self.assertEqual([(r["name"], r["size"], r["dir"]) for r in view["rows"]],
                         [("Setup One.exe", 4, False), ("two.txt", 2, False), ("sub", 1, True)])
        self.assertEqual([os.path.basename(h["path"]) for h in state.search("SETUP")], ["Setup One.exe", "setup2.msi"])
        self.assertEqual(state.search("e.e"), [{"path": self.path("d", "Setup One.exe"), "size": 4}])
        self.assertEqual(state.search("\x00t"), [])  # the separator never matches across two names

    def test_cache_totals(self):
        write(self.path("app", "p1", "Cache", "deep", "a.bin"), b"abc", age_hours=48)
        write(self.path("app", "p2", "Cache", "b.bin"), b"de", age_hours=48)
        write(self.path("app", "p2", "Cache", "claude", "c.bin"), b"f", age_hours=48)
        write(self.path("app", "p2", "Other", "d.bin"), b"g", age_hours=48)
        scan = scanner.Scan(self.dir).run()
        rule = [("t", "T", "", [self.path("app", "*", "Cache")], 24)]
        with mock.patch.object(rules, "CACHE_RULES", rule):
            item = rules.cache_items(scan)[0]
        self.assertEqual((item["count"], item["size"], len(item["roots"])), (2, 5, 2))

    def rules_for_fake_user(self):
        """A second copy of rules.py whose user and Windows folders are inside the temp folder."""
        env = {"USERPROFILE": self.path("me"), "LOCALAPPDATA": self.path("me", "Local"),
               "APPDATA": self.path("me", "Roaming"), "SystemRoot": self.path("Windows")}
        spec = importlib.util.spec_from_file_location("rules_fake_user", rules.__file__)
        fake = importlib.util.module_from_spec(spec)
        with mock.patch.dict(os.environ, env):
            spec.loader.exec_module(fake)
        return fake

    def test_every_cache_rule_finds_its_folder_and_spares_the_neighbours(self):
        fake = self.rules_for_fake_user()
        neighbours = []
        for rule_id, _, _, patterns, _ in fake.CACHE_RULES:
            for pattern in patterns:
                if not fake.under(pattern, self.dir):
                    continue  # on the real drive (Steam in Program Files)
                folder = pattern.replace("*", "x")
                name = fake.CACHE_FILES.get(rule_id, ("data.bin",))[0].replace("*", "1")
                write(os.path.join(folder, name), age_hours=100)
                for private in ("Cookies", os.path.join("Local Storage", "db"), os.path.join("IndexedDB", "db")):
                    neighbours.append(os.path.join(os.path.dirname(folder), private))
        for path in neighbours:
            write(path, age_hours=100)
        scan = scanner.Scan(self.dir).run()
        items = {i["id"]: i for i in fake.cache_items(scan)}
        self.assertEqual(set(items), {"cache:" + r[0] for r in fake.CACHE_RULES})
        app_rules = set(fake.CLOSE_FIRST) - {"firefox", "roblox"}
        for rule_id in app_rules:
            for root in items["cache:" + rule_id]["roots"]:
                for path in neighbours:
                    self.assertFalse(fake.under(path, root), (rule_id, path))

    def test_cache_rules_stay_out_of_personal_and_protected_places(self):
        self.assertEqual(len({r[0] for r in rules.CACHE_RULES}), len(rules.CACHE_RULES))
        ids = {r[0] for r in rules.CACHE_RULES}
        self.assertLessEqual(set(rules.CACHE_FILES) | set(rules.CLOSE_FIRST), ids)
        personal = [os.path.join(rules.HOME, n) for n in ("Documents", "Desktop", "Downloads", "Pictures", "Videos", "Music")]
        broad = [rules.DRIVE, rules.HOME, rules.LOCAL, rules.ROAMING, rules.WINDIR, rules.PROGRAMS_X86, rules.STEAM,
                 rules.SPOTIFY, os.path.join(rules.SPOTIFY, "Data"), os.path.join(rules.SPOTIFY, "Storage")]
        for rule_id, _, _, patterns, _ in rules.CACHE_RULES:
            for pattern in patterns:
                self.assertTrue(os.path.isabs(pattern), pattern)
                self.assertFalse(any(rules.under(pattern, p) for p in personal), pattern)
                self.assertFalse(any(rules.under(b, pattern) for b in broad), pattern)
                self.assertFalse({p.lower() for p in pattern.split(os.sep)} & rules.PROTECTED_PARTS, pattern)

    def test_thumbnail_rule_takes_only_thumbcache_files(self):
        fake = self.rules_for_fake_user()
        folder = os.path.join(fake.LOCAL, "Microsoft", "Windows", "Explorer")
        keep = ["iconcache_16.db", "ExplorerStartupLog.etl", "thumbcache_16.db.bak", os.path.join("sub", "thumbcache_1.db")]
        gone = ["thumbcache_16.db", "ThumbCache_idx.db"]
        for name in keep + gone:
            write(os.path.join(folder, name), b"abc", age_hours=1)
        item = fake.cache_items(scanner.Scan(self.dir).run())[0]
        self.assertEqual((item["id"], item["count"], item["size"]), ("cache:thumbs", 2, 6))
        result = actions.clean([item["id"]], {item["id"]: item}, [])[0]
        self.assertEqual(result["freed"], 6)
        self.assertEqual([n for n in keep if not os.path.exists(os.path.join(folder, n))], [])
        self.assertEqual([n for n in gone if os.path.exists(os.path.join(folder, n))], [])

    def test_conda_rule_takes_only_package_archives(self):
        fake = self.rules_for_fake_user()
        pkgs = os.path.join(fake.HOME, "miniconda3", "pkgs")
        write(os.path.join(pkgs, "numpy-1.conda"), age_hours=1)
        write(os.path.join(pkgs, "urls.txt"), age_hours=1)
        write(os.path.join(pkgs, "numpy-1", "lib", "a.tar.bz2"), age_hours=1)
        item = fake.cache_items(scanner.Scan(self.dir).run())[0]
        actions.clean([item["id"]], {item["id"]: item}, [])
        left = sorted(os.path.relpath(os.path.join(f, n), pkgs) for f, _, names in os.walk(pkgs) for n in names)
        self.assertEqual(left, [os.path.join("numpy-1", "lib", "a.tar.bz2"), "urls.txt"])

    def test_virtual_disks_and_games_are_listed_in_system_notes(self):
        fake = self.rules_for_fake_user()
        disk = os.path.join(fake.LOCAL, "Docker", "wsl", "disk")
        linux = os.path.join(fake.LOCAL, "wsl", "{id}")
        game = self.path("games", "Big Game")
        scan = scanner.Scan(self.dir)
        for folder, name in ((disk, "docker_data.vhdx"), (linux, "ext4.vhdx"), (game, "data.pak")):
            write(os.path.join(folder, name))
        scan.run()
        rows = {os.path.join(f, n): (f, n, 200 * fake.MB, m, c) for f, n, _, m, c in scan.files}
        scan.files_in = lambda folder: (r for r in rows.values() if r[0] == folder)
        scan.folders[game][0] = 200 * fake.MB
        with mock.patch.dict(fake.ENV, {"STORAGE_CLEANER_GAME_DIRS": self.path("games")}):
            notes = {n["title"]: n for n in fake.system_notes(scan)}
        self.assertEqual(set(notes), {"Docker disk", "WSL Linux disks", "Big Game"})
        self.assertEqual(notes["Big Game"]["group"], "Games in " + self.path("games"))
        self.assertEqual(notes["Docker disk"]["group"], "")

    def test_protected_locations(self):
        for p in [rules.DRIVE, rules.WINDIR, os.path.join(rules.WINDIR, "System32", "x.dll"), rules.HOME,
                  os.path.join(rules.DRIVE, "Users"), os.path.join(rules.LOCAL, "x"),
                  os.path.join(rules.HOME, "p", ".git", "config"), rules.APP_DIR]:
            self.assertTrue(rules.is_protected(p), p)
        self.assertFalse(rules.is_protected(os.path.join(rules.HOME, "Downloads", "setup.exe")))
        with self.assertRaises(PermissionError):
            actions.recycle(os.path.join(rules.WINDIR, "notepad.exe"))

    def test_duplicates_and_keep_one(self):
        for name in ("a", "b"):
            write(self.path(name), b"same" * 100)
        write(self.path("c"), b"diff" * 100)
        os.link(self.path("a"), self.path("hardlink"))
        found = scanner.find_duplicates([(self.path(n), 400) for n in ("a", "b", "c", "hardlink")])
        self.assertEqual(len(found), 1)
        self.assertEqual(len(found[0][1]), 2)
        group = [self.path("a"), self.path("b")]
        items = {str(n): {"id": str(n), "kind": "file", "path": p, "size": 400} for n, p in enumerate(group)}
        with mock.patch.object(actions, "recycle") as recycle:
            results = actions.clean(["0", "1"], items, [group])
        recycle.assert_not_called()
        self.assertFalse(any(r["ok"] for r in results))

    def test_unknown_id_ignored(self):
        self.assertEqual(actions.clean([r"C:\Windows"], {}, []), [])

    def test_server_rejects_without_token(self):
        state = main.State(self.dir)
        server = main.ThreadingHTTPServer(("127.0.0.1", 0), main.make_handler(state, "secret"))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        url = f"http://127.0.0.1:{server.server_address[1]}/api/status"

        def code(headers):
            try:
                return urllib.request.urlopen(urllib.request.Request(url, headers=headers)).status
            except urllib.error.HTTPError as error:
                return error.code

        self.assertEqual(code({}), 403)
        self.assertEqual(code({"X-Token": "secret", "Host": "evil.example"}), 403)
        self.assertEqual(code({"X-Token": "secret"}), 200)
        self.assertFalse(state.started)  # scan menunggu tombol ditekan

        def post(headers):
            request = urllib.request.Request(url.replace("status", "scan"), data=b"{}", headers=headers)
            try:
                return urllib.request.urlopen(request).status
            except urllib.error.HTTPError as error:
                return error.code

        self.assertEqual(post({}), 403)
        self.assertFalse(state.started)
        self.assertEqual(post({"X-Token": "secret"}), 200)
        for _ in range(200):
            if state.ready:
                break
            time.sleep(0.05)
        self.assertTrue(state.ready)

    def test_background_only_takes_pictures_and_resets_its_own_copy(self):
        server = main.ThreadingHTTPServer(("127.0.0.1", 0), main.make_handler(main.State(self.dir), "secret"))
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_address[1]}/api/background"

        def call(path="", data=None, token="secret"):
            request = urllib.request.Request(base + path, data=data, headers={"X-Token": token} if token else {})
            try:
                with urllib.request.urlopen(request) as res:
                    return res.status, res.read()
            except urllib.error.HTTPError as error:
                return error.code, b""

        png = b"\x89PNG\r\n\x1a\n" + bytes(64)
        neighbour = self.path("settings", "keep.txt")
        write(neighbour)
        self.assertEqual(call(data=png, token="")[0], 403)
        self.assertEqual(call(data=b"MZ not a picture")[0], 400)
        self.assertEqual(call()[0], 204)
        self.assertEqual(call(data=png)[0], 200)
        self.assertEqual(call(), (200, png))
        status, body = call("/view", data=b'{"x": 250, "y": -5, "zoom": "big"}')
        self.assertEqual((status, json.loads(body)), (200, {"x": 100, "y": 0, "zoom": 1}))  # clamped, bad value ignored
        self.assertEqual(call("/reset", data=b"{}")[0], 200)
        self.assertEqual(json.loads(call("/view")[1]), settings.DEFAULT_VIEW)
        self.assertEqual(call()[0], 204)
        self.assertTrue(os.path.exists(neighbour))  # reset removes only the stored picture


if __name__ == "__main__":
    unittest.main()
