"""Updater tests against a fake GitHub on 127.0.0.1. They only write inside their own temp folder."""
import hashlib
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import main  # noqa: E402
import updater  # noqa: E402

NEW_EXE = b"MZ" + b"new program " * 5000


class FakeGitHub:
    """Serves /latest (the release JSON) and /download/<name> (the files)."""

    def __init__(self):
        self.files = {}
        self.release = {}
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path == "/latest":
                    body = json.dumps(fake.release).encode()
                elif self.path.startswith("/download/") and self.path[10:] in fake.files:
                    body = fake.files[self.path[10:]]
                else:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def publish(self, tag, files, digests=None):
        self.files = dict(files)
        assets = []
        for name, data in files.items():
            digest = (digests or {}).get(name, "sha256:" + hashlib.sha256(data).hexdigest())
            assets.append({"name": name, "size": len(data), "digest": digest,
                           "browser_download_url": f"{self.url}/download/{name}"})
        self.release = {"tag_name": tag, "draft": False, "prerelease": False,
                        "html_url": self.url + "/page", "assets": assets}

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Updater(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = os.path.realpath(tmp.name)
        self.gh = FakeGitHub()
        self.addCleanup(self.gh.close)
        for name, value in [("__version__", "1.1.1"), ("DOWNLOADS", self.gh.url + "/download/")]:
            patch = mock.patch.object(updater, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        self.exe = os.path.join(self.dir, "StorageCleaner.exe")
        with open(self.exe, "wb") as f:
            f.write(b"MZ old program")

    def check(self):
        return updater.check(url=self.gh.url + "/latest")

    def read(self, path):
        with open(path, "rb") as f:
            return f.read()

    def test_parse_version(self):
        self.assertEqual(updater.parse_version("v1.2.10"), (1, 2, 10))
        self.assertEqual(updater.parse_version("1.0.0"), (1, 0, 0))
        for bad in ("", None, "v1.2", "1.2.3-beta", "latest"):
            self.assertIsNone(updater.parse_version(bad))
        self.assertGreater(updater.parse_version("1.10.0"), updater.parse_version("1.9.9"))

    def test_only_newer_releases_count(self):
        for tag, newer in [("v1.2.0", True), ("v1.1.2", True), ("v1.1.1", False), ("v1.0.9", False), ("nightly", False)]:
            self.gh.publish(tag, {"StorageCleaner.exe": NEW_EXE})
            self.assertEqual(bool(self.check()), newer, tag)
        self.gh.publish("v9.0.0", {"StorageCleaner.exe": NEW_EXE})
        self.gh.release["prerelease"] = True
        self.assertIsNone(self.check())

    def test_rejects_files_from_elsewhere_or_without_checksum(self):
        self.gh.publish("v1.2.0", {"StorageCleaner.exe": NEW_EXE}, {"StorageCleaner.exe": ""})
        self.assertIsNone(self.check()["exe"])
        self.gh.publish("v1.2.0", {"StorageCleaner.exe": NEW_EXE})
        self.gh.release["assets"][0]["browser_download_url"] = "https://evil.example/StorageCleaner.exe"
        self.assertIsNone(self.check()["exe"])

    def test_offline_raises(self):
        self.gh.close()
        with self.assertRaises(OSError):
            self.check()

    def test_update_swaps_and_keeps_backup_until_cleaned(self):
        self.gh.publish("v1.2.0", {"StorageCleaner.exe": NEW_EXE})
        kind, path = updater.install(self.check(), exe=self.exe)
        self.assertEqual((kind, path), ("exe", self.exe))
        self.assertEqual(self.read(self.exe), NEW_EXE)
        self.assertEqual(self.read(self.exe + ".old"), b"MZ old program")
        self.assertFalse(os.path.exists(self.exe + ".new"))
        updater.clean_leftovers(self.exe)
        self.assertEqual(sorted(os.listdir(self.dir)), ["StorageCleaner.exe"])

    def test_bad_downloads_change_nothing(self):
        cases = {
            "checksum": ({"StorageCleaner.exe": NEW_EXE}, {"StorageCleaner.exe": "sha256:" + "0" * 64}),
            "not a program": ({"StorageCleaner.exe": b"<html>not found</html>"}, None),
        }
        for name, (files, digests) in cases.items():
            self.gh.publish("v1.2.0", files, digests)
            with self.assertRaises(updater.UpdateError, msg=name):
                updater.install(self.check(), exe=self.exe)
            self.assertEqual(sorted(os.listdir(self.dir)), ["StorageCleaner.exe"], name)
            self.assertEqual(self.read(self.exe), b"MZ old program", name)
        # GitHub lists a different size than what arrives (cut off or padded).
        for size in (len(NEW_EXE) + 10, len(NEW_EXE) - 10):
            self.gh.publish("v1.2.0", {"StorageCleaner.exe": NEW_EXE})
            release = self.check()
            release["exe"]["size"] = size
            with self.assertRaises(updater.UpdateError):
                updater.install(release, exe=self.exe)
            self.assertEqual(sorted(os.listdir(self.dir)), ["StorageCleaner.exe"])

    def test_stalled_download_is_tried_again_but_bad_file_is_not(self):
        calls = []

        def flaky(asset, target, progress):
            calls.append(1)
            if len(calls) == 1:
                raise TimeoutError("The read operation timed out")
        with mock.patch.object(updater, "download", flaky), mock.patch.object(updater.time, "sleep"):
            updater.fetch({}, "x", None)
        self.assertEqual(len(calls), 2)
        calls.clear()
        with mock.patch.object(updater, "download", side_effect=updater.UpdateError("bad")) as bad:
            with self.assertRaises(updater.UpdateError):
                updater.fetch({}, "x", None)
        self.assertEqual(bad.call_count, 1)

    def test_locked_exe_rolls_back(self):
        self.gh.publish("v1.2.0", {"StorageCleaner.exe": NEW_EXE})
        release = self.check()
        with open(self.exe, "rb"):  # opened without delete sharing, so Windows refuses to rename it
            with self.assertRaises(updater.UpdateError):
                updater.install(release, exe=self.exe)
        self.assertEqual(sorted(os.listdir(self.dir)), ["StorageCleaner.exe"])
        self.assertEqual(self.read(self.exe), b"MZ old program")

    def test_swap_restores_old_file_if_new_one_cannot_move(self):
        with self.assertRaises(OSError):
            updater.swap(self.exe, os.path.join(self.dir, "missing.new"))
        self.assertEqual(self.read(self.exe), b"MZ old program")
        self.assertFalse(os.path.exists(self.exe + ".old"))

    def test_read_only_folder_gets_installer(self):
        setup = b"MZ installer"
        self.gh.publish("v1.2.0", {"StorageCleaner.exe": NEW_EXE, "StorageCleaner-Setup.exe": setup})
        with mock.patch.object(updater, "can_write", return_value=False), \
                mock.patch.object(updater.tempfile, "gettempdir", return_value=self.dir):
            kind, path = updater.install(self.check(), exe=self.exe)
        self.assertEqual(kind, "setup")
        self.assertEqual(self.read(path), setup)
        self.assertEqual(self.read(self.exe), b"MZ old program")

    def test_app_flow(self):
        self.gh.publish("v1.2.0", {"StorageCleaner.exe": NEW_EXE})
        started, quit = [], threading.Event()
        update = main.Update(check=self.check, install=lambda r, progress: updater.install(r, self.exe, progress),
                             start=started.append, quit=quit.set)
        update.info["can_install"] = True
        update.look()
        self.assertEqual((update.status()["state"], update.status()["version"]), ("available", "1.2.0"))
        self.assertTrue(update.install())
        self.assertFalse(update.install())  # a second click does nothing
        self.assertTrue(quit.wait(10))
        self.assertEqual(update.status()["state"], "restarting")
        self.assertEqual(started, [self.exe])
        self.assertEqual(self.read(self.exe), NEW_EXE)

    def test_app_flow_failure_and_offline(self):
        self.gh.publish("v1.2.0", {"StorageCleaner.exe": b"MZ" * 10}, {"StorageCleaner.exe": "sha256:" + "1" * 64})
        quit = threading.Event()
        update = main.Update(check=self.check, install=lambda r, progress: updater.install(r, self.exe, progress),
                             start=lambda p: None, quit=quit.set)
        update.info["can_install"] = True
        update.look()
        update.install()
        for _ in range(100):
            if update.status()["state"] == "failed":
                break
            time.sleep(0.05)
        self.assertEqual(update.status()["state"], "failed")
        self.assertIn("checksum", update.status()["error"])
        self.assertFalse(quit.is_set())
        self.assertEqual(self.read(self.exe), b"MZ old program")
        self.gh.close()
        update.look()
        self.assertEqual(update.status()["state"], "offline")


if __name__ == "__main__":
    unittest.main()
