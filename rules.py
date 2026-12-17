"""Rules: what counts as junk, what needs a manual check, and what must never be touched."""
import fnmatch
import os
import time
import winreg

MB = 1024 * 1024
ENV = os.environ
HOME = ENV.get("USERPROFILE", os.path.expanduser("~"))
LOCAL = ENV.get("LOCALAPPDATA", os.path.join(HOME, "AppData", "Local"))
ROAMING = ENV.get("APPDATA", os.path.join(HOME, "AppData", "Roaming"))
WINDIR = ENV.get("SystemRoot", r"C:\Windows")
DRIVE = os.path.splitdrive(WINDIR)[0] + os.sep
PROGRAMS_X86 = os.path.join(DRIVE, "Program Files (x86)")
STEAM = os.path.join(PROGRAMS_X86, "Steam")
APP_DIR = os.path.dirname(os.path.abspath(__file__))

INSTALLER_EXT = {".exe", ".msi", ".msix", ".msixbundle", ".appx", ".iso", ".img", ".apk"}
ARCHIVE_EXT = {".zip", ".rar", ".7z", ".tar", ".gz"}


CHROMIUM_CACHES = ["Cache", "Code Cache", "GPUCache", "DawnCache", "DawnGraphiteCache", "DawnWebGPUCache"]


def _chromium(base):
    """Only the cache folders of a Chromium profile. Cookies, logins and site data sit next to them and stay."""
    return ([os.path.join(base, "*", n) for n in CHROMIUM_CACHES]
            + [os.path.join(base, n) for n in ("ShaderCache", "GrShaderCache", "GraphiteDawnCache")])


def _profile(base):
    """The same cache folders when the profile is the folder itself, not one level down."""
    return [os.path.join(base, n) for n in CHROMIUM_CACHES]


def _electron(name):
    return [os.path.join(ROAMING, name, n) for n in ("Cache", "Code Cache", "GPUCache", "CachedData")]


OPERA = [os.path.join(root, "Opera Software", name) for root in (LOCAL, ROAMING)
         for name in ("Opera Stable", "Opera GX Stable")]
SPOTIFY = os.path.join(LOCAL, "Spotify")
DELIVERY = ("Microsoft", "Windows", "DeliveryOptimization", "Cache")

# id, title, explanation, folder patterns, minimum age (hours)
CACHE_RULES = [
    ("temp-user", "Temporary files (user)", "Installer and app leftovers. Only files older than 24 hours.",
     [os.path.join(LOCAL, "Temp")], 24),
    ("temp-windows", "Temporary files (Windows)", "Needs Run as administrator. Only files older than 24 hours.",
     [os.path.join(WINDIR, "Temp")], 24),
    ("windows-update", "Windows Update downloads", "Update installers that were already used. Needs administrator.",
     [os.path.join(WINDIR, "SoftwareDistribution", "Download")], 72),
    ("delivery", "Delivery Optimization files", "Update files kept to share with other PCs. Needs administrator.",
     [os.path.join(WINDIR, "ServiceProfiles", "NetworkService", "AppData", "Local", *DELIVERY),
      os.path.join(WINDIR, "SoftwareDistribution", "DeliveryOptimization")], 72),
    ("thumbs", "Thumbnail cache", "Explorer draws the small previews again. The ones it has open are skipped.",
     [os.path.join(LOCAL, "Microsoft", "Windows", "Explorer")], 0),
    ("chrome", "Google Chrome cache", "Logins and history stay.",
     _chromium(os.path.join(LOCAL, "Google", "Chrome", "User Data")), 0),
    ("edge", "Microsoft Edge cache", "Logins and history stay.",
     _chromium(os.path.join(LOCAL, "Microsoft", "Edge", "User Data")), 0),
    ("brave", "Brave cache", "Logins and history stay.",
     _chromium(os.path.join(LOCAL, "BraveSoftware", "Brave-Browser", "User Data")), 0),
    ("firefox", "Firefox cache", "Logins and history stay.",
     [os.path.join(LOCAL, "Mozilla", "Firefox", "Profiles", "*", "cache2")], 0),
    ("opera", "Opera / Opera GX cache", "Logins and history stay.",
     [p for base in OPERA for p in _chromium(base) + _profile(base)], 0),
    ("vivaldi", "Vivaldi cache", "Logins and history stay.",
     _chromium(os.path.join(LOCAL, "Vivaldi", "User Data")), 0),
    ("vscode", "VS Code / Cursor cache", "Rebuilt automatically.", _electron("Code") + _electron("Cursor"), 0),
    ("discord", "Discord cache", "Rebuilt automatically.", _electron("discord"), 0),
    ("slack", "Slack cache", "Messages and the login stay.", _electron("Slack"), 0),
    ("teams", "Microsoft Teams cache", "Chats and the login stay.",
     _chromium(os.path.join(LOCAL, "Packages", "MSTeams_8wekyb3d8bbwe", "LocalCache", "Microsoft", "MSTeams",
                            "EBWebView")), 0),
    ("whatsapp", "WhatsApp cache", "Chats and the login stay.",
     _chromium(os.path.join(LOCAL, "Packages", "5319275A.WhatsAppDesktop_cv1g1gvanyjgm", "LocalCache",
                            "EBWebView")), 0),
    ("zoom", "Zoom cache", "Recordings, chats and the login stay.",
     _chromium(os.path.join(ROAMING, "Zoom", "data", "WebviewCacheX64", "*", "EBWebView")), 0),
    # Data and Storage are left out: downloaded songs can be in either one.
    ("spotify", "Spotify page cache", "Covers and pages load again. Downloaded songs stay.",
     _chromium(SPOTIFY) + _profile(os.path.join(SPOTIFY, "Browser", "*")), 0),
    ("npm", "npm cache", "Packages are downloaded again when needed.", [os.path.join(LOCAL, "npm-cache")], 0),
    ("yarn", "Yarn cache", "Packages are downloaded again.", [os.path.join(LOCAL, "Yarn", "Cache")], 0),
    ("pip", "pip cache (Python)", "Packages are downloaded again.", [os.path.join(LOCAL, "pip", "Cache")], 0),
    ("nuget", "NuGet cache", "HTTP cache only. Project packages are not touched.",
     [os.path.join(LOCAL, "NuGet", "v3-cache")], 0),
    ("gradle", "Gradle cache", "The first Android build afterwards will take longer.",
     [os.path.join(HOME, ".gradle", "caches")], 0),
    ("conda", "conda package archives", "Downloaded again when needed. Environments are not touched.",
     [os.path.join(HOME, *parts, "pkgs") for parts in (("anaconda3",), ("miniconda3",), (".conda",))], 0),
    ("cargo", "Cargo cache (Rust)", "Crates are downloaded again.",
     [os.path.join(HOME, ".cargo", "registry", "cache")], 0),
    ("go", "Go cache", "Modules are downloaded again and the next build takes longer.",
     [os.path.join(LOCAL, "go-build"), os.path.join(HOME, "go", "pkg", "mod", "cache", "download")], 0),
    # shadercache sits inside steamapps, which this program never touches, so it is left out.
    ("steam", "Steam cache", "Store pages load again. Games and the login stay.",
     [os.path.join(STEAM, "appcache", "httpcache")] + _chromium(os.path.join(LOCAL, "Steam", "htmlcache")), 0),
    ("epic", "Epic Games Launcher cache", "Store pages load again. Games and the login stay.",
     _profile(os.path.join(LOCAL, "EpicGamesLauncher", "Saved", "webcache*")), 0),
    ("shader", "GPU shader cache", "Games may stutter at first while the cache is rebuilt.",
     [os.path.join(LOCAL, "NVIDIA", "DXCache"), os.path.join(LOCAL, "NVIDIA", "GLCache"),
      os.path.join(LOCAL, "AMD", "DxCache"), os.path.join(LOCAL, "AMD", "DxcCache"),
      os.path.join(LOCAL, "D3DSCache")], 0),
    ("arduino", "Arduino IDE package downloads", "Leftover board install archives. Installed boards are not touched.",
     [os.path.join(LOCAL, "Arduino15", "staging")], 24),
    ("roblox", "Roblox asset cache", "Downloaded again while playing.",
     [os.path.join(LOCAL, "Roblox", "rbx-storage"), os.path.join(LOCAL, "RobloxPCGDK", "rbx-storage")], 0),
    ("crash", "Crash dumps and error reports", "Only useful for debugging.",
     [os.path.join(LOCAL, "CrashDumps"), os.path.join(LOCAL, "Microsoft", "Windows", "WER"),
      os.path.join(DRIVE, "ProgramData", "Microsoft", "Windows", "WER", "ReportArchive")], 0),
]

# Rules that take only some files directly inside their folders, never the whole folder.
CACHE_FILES = {"thumbs": ("thumbcache_*.db",), "conda": ("*.conda", "*.tar.bz2")}

# Shown as "Close X first", because an open app keeps its cache locked.
CLOSE_FIRST = {"vscode": "VS Code and Cursor", "discord": "Discord", "chrome": "Chrome", "edge": "Edge", "brave": "Brave", "firefox": "Firefox", "opera": "Opera",
               "vivaldi": "Vivaldi", "slack": "Slack", "teams": "Teams", "whatsapp": "WhatsApp", "zoom": "Zoom",
               "spotify": "Spotify", "steam": "Steam", "epic": "Epic Games", "roblox": "Roblox"}

# Subfolders inside Temp that other tools are using.
KEEP_NAMES = {"claude"}

PROTECTED_ROOTS = [
    WINDIR, os.path.join(DRIVE, "Program Files"), os.path.join(DRIVE, "Program Files (x86)"),
    os.path.join(DRIVE, "ProgramData"), os.path.join(DRIVE, "$Recycle.Bin"),
    os.path.join(DRIVE, "System Volume Information"), os.path.join(DRIVE, "Recovery"),
    os.path.join(HOME, "AppData"), os.path.join(DRIVE, "eSupport"), APP_DIR,
]
PROTECTED_PARTS = {".git", ".ssh", ".gnupg", ".claude", ".vscode", ".cursor", ".antigravity",
                   "steamapps", "xboxgames", "windowsapps"}
# Files inside these folders belong to a dependency; delete the whole folder or nothing.
PACKAGE_PARTS = {"node_modules", "site-packages", "venv", ".venv", "bin", "obj"}


def under(path, root):
    p, r = os.path.normcase(path), os.path.normcase(root).rstrip("\\")
    return p == r or p.startswith(r + "\\")


def is_protected(path):
    """True if this program must not delete the path."""
    path = os.path.abspath(path)
    if os.path.dirname(path) == path:
        return True
    if any(under(path, root) or under(root, path) for root in PROTECTED_ROOTS):
        return True
    parts = {p.lower() for p in path.split(os.sep)}
    if parts & PROTECTED_PARTS:
        return True
    # Files at the drive root (pagefile, hiberfil, and so on) are never touched.
    return os.path.dirname(path) == DRIVE and os.path.isfile(path)


def match_folders(scan, pattern):
    """Scanned folders that match the pattern; * stands for one level only."""
    parts = os.path.normcase(pattern).split("\\")
    fixed = next((n for n, p in enumerate(parts) if "*" in p), len(parts))
    base = "\\".join(parts[:fixed])
    hits = [f for f in scan.folders if os.path.normcase(f) == base]
    for part in parts[fixed:]:
        hits = [c for f in hits for c in scan.children.get(f, [])
                if fnmatch.fnmatchcase(os.path.normcase(os.path.basename(c)), part)]
    return hits


def name_matches(name, patterns):
    return any(fnmatch.fnmatchcase(name.lower(), p) for p in patterns)


def files_below(scan, root, keep=frozenset(), only=()):
    """All files under root, except those under a first-level entry named `keep`.

    With `only` (file name patterns), just the matching files directly inside root."""
    if only:
        yield from (f for f in scan.files_in(root) if name_matches(f[1], only))
        return
    stack = [c for c in scan.children.get(root, []) if os.path.basename(c).lower() not in keep]
    yield from (f for f in scan.files_in(root) if f[1].lower() not in keep)
    while stack:
        folder = stack.pop()
        yield from scan.files_in(folder)
        stack.extend(scan.children.get(folder, []))


def cache_items(scan):
    items = []
    now = time.time()
    for rule_id, title, note, patterns, hours in CACHE_RULES:
        roots = sorted({f for p in patterns for f in match_folders(scan, p)})
        if not roots:
            continue
        size = count = 0
        only = CACHE_FILES.get(rule_id, ())
        for root in roots:
            for _, _, fsize, mtime, _ in files_below(scan, root, KEEP_NAMES, only):
                if now - mtime >= hours * 3600:
                    size += fsize
                    count += 1
        if count:
            items.append({"id": "cache:" + rule_id, "kind": "cache", "title": title, "note": note,
                          "size": size, "count": count, "roots": roots, "hours": hours, "only": only,
                          "close": CLOSE_FIRST.get(rule_id, "")})
    return sorted(items, key=lambda i: -i["size"])


def user_roots(scan):
    """Folders that hold personal files (outside system, program and AppData folders)."""
    return [f for f in scan.children.get(scan.root, []) if not is_protected(f)] if scan.root == DRIVE else [scan.root]


def program_checker(scan):
    """Is this folder part of an installed program or game (a .dll inside it or in a parent)?"""
    with_dll = {f for f, name, *_ in scan.files if name.lower().endswith(".dll")}
    # A common folder may hold a stray .dll without everything in it counting as a program.
    general = {os.path.normcase(os.path.join(HOME, n)) for n in ("Downloads", "Desktop", "Documents")}
    general |= {os.path.normcase(HOME), os.path.normcase(scan.root)}
    cache = {}

    def inside(folder):
        if folder not in cache:
            parent = os.path.dirname(folder)
            if os.path.normcase(folder) in general or parent == folder:
                cache[folder] = False
            else:
                cache[folder] = folder in with_dll or inside(parent)
        return cache[folder]

    return inside


def review_items(scan):
    in_program = program_checker(scan)
    now = time.time()
    downloads = os.path.join(HOME, "Downloads")
    installers, archives, big, old = [], [], [], []
    for folder, name, size, mtime, cloud in scan.files:
        if cloud or size < MB:
            continue
        path = os.path.join(folder, name)
        ext = os.path.splitext(name)[1].lower()
        in_downloads = under(path, downloads)
        looks_setup = any(w in name.lower() for w in ("setup", "install"))
        parts = {p.lower() for p in folder.split(os.sep)}
        if parts & PACKAGE_PARTS or in_program(folder) or is_protected(path):
            continue
        # uninstall.exe / unins000.exe remove a program; they are not leftover installers.
        if ext == ".exe" and name.lower().startswith("unins"):
            continue
        row = (path, size, mtime)
        if ext in INSTALLER_EXT and (in_downloads or looks_setup or ext in {".iso", ".msi"}):
            installers.append(row)
        elif ext in ARCHIVE_EXT and size >= 20 * MB:
            archives.append(row)
        elif size >= 200 * MB:
            big.append(row)
        elif in_downloads and now - mtime > 90 * 86400 and size >= 10 * MB:
            old.append(row)
    sections = []
    for kind, title, line, note, rows in [
        ("installer", "Installers", "Some .exe files are portable programs.",
         "Once an app is installed, its installer is usually not needed.", installers),
        ("archive", "Zip/rar archives", "", "Make sure the contents are extracted or no longer needed.", archives),
        ("big", "Large files (over 200 MB)", "", "Videos, datasets, virtual machines, backups, game files. Check them one by one.", big),
        ("old", "Old downloads (over 90 days)", "", "Based on the last modified date.", old),
    ]:
        rows.sort(key=lambda r: -r[1])
        items = [{"id": f"{kind}:{n}", "kind": "file", "path": p, "size": s, "mtime": m}
                 for n, (p, s, m) in enumerate(rows[:300])]
        sections.append({"id": kind, "title": title, "line": line, "note": note, "items": items})
    sections.insert(2, dev_section(scan))
    return sections


def dev_section(scan):
    """node_modules, virtualenvs and build output that can be recreated."""
    # Only the two names asked about below, not every file on the drive.
    names = {(f, n.lower()) for f, n, *_ in scan.files if n.lower() in ("package.json", "pyvenv.cfg")}
    found = []
    for folder in sorted(scan.folders, key=len):
        base = os.path.basename(folder).lower()
        parent = os.path.dirname(folder)
        rebuildable = (
            (base == "node_modules" and (parent, "package.json") in names)
            or (base == ".next" and (parent, "package.json") in names)
            or (folder, "pyvenv.cfg") in names
        )
        if not rebuildable or is_protected(folder) or any(under(folder, f) for f, *_ in found):
            continue
        size = scan.folders[folder][0]
        if size >= 20 * MB:
            try:
                mtime = os.path.getmtime(parent)
            except OSError:
                mtime = 0
            found.append((folder, size, mtime))
    found.sort(key=lambda r: -r[1])
    items = [{"id": f"dev:{n}", "kind": "folder", "path": p, "size": s, "mtime": m}
             for n, (p, s, m) in enumerate(found)]
    return {"id": "dev", "title": "Project dependency folders", "line": "",
            "note": "node_modules, .next, virtualenv. They can be rebuilt (npm install / pip install) as long as the dependency list still exists.",
            "items": items}


def duplicate_candidates(scan):
    in_program = program_checker(scan)
    out = []
    for folder, name, size, _, cloud in scan.files:
        if cloud or size < 5 * MB or PACKAGE_PARTS & {p.lower() for p in folder.split(os.sep)} or in_program(folder):
            continue
        path = os.path.join(folder, name)
        if not is_protected(path):
            out.append((path, size))
    return out


def system_notes(scan):
    """Space hogs that must not be deleted by hand, with the official way to deal with them."""
    sizes = {os.path.normcase(os.path.join(f, n)): s for f, n, s, *_ in scan.files_in(DRIVE)}
    notes = []

    def add(title, size, how, group=""):
        if size > 100 * MB:
            notes.append({"title": title, "size": size, "how": how, "group": group})

    def disk_files(*patterns):
        """Total size of the virtual disks directly inside the matching folders."""
        return sum(f[2] for p in patterns for folder in match_folders(scan, p)
                   for f in scan.files_in(folder) if f[1].lower().endswith(".vhdx"))

    add("hiberfil.sys (hibernation)", sizes.get(os.path.normcase(DRIVE + "hiberfil.sys"), 0),
        "If you never use Hibernate: open an Administrator terminal and run  powercfg /hibernate off  (this also turns off Fast Startup).")
    add("pagefile.sys (virtual memory)", sizes.get(os.path.normcase(DRIVE + "pagefile.sys"), 0),
        "Leave it managed by Windows.")
    add("Large .tmp files in the drive root", sum(s for p, s in sizes.items() if p.endswith(".tmp") and not p.endswith("dumpstack.log.tmp")),
        "Origin unknown. Find out what created them before deleting them yourself.")
    for path, title, how in [
        (os.path.join(DRIVE, "Windows.old"), "Windows.old", "Settings > System > Storage > Temporary files > Previous Windows installation."),
        (os.path.join(DRIVE, "$Recycle.Bin"), "Recycle Bin", "Check its contents, then use the Empty Recycle Bin button at the top."),
        (os.path.join(WINDIR, "WinSxS"), "WinSxS (Windows components)", "Do not delete by hand. Run  Dism /Online /Cleanup-Image /StartComponentCleanup  as Administrator. The size looks larger than it is because of hardlinks."),
        (os.path.join(WINDIR, "Installer"), "Windows\\Installer", "Do not delete. It is used to uninstall and update programs."),
    ]:
        add(title, scan.folders.get(path, [0])[0], how)
    for path, title, how in [
        (os.path.join(LOCAL, "Spotify", "Data"), "Spotify: cache and offline songs", "Spotify > Settings > Storage > Clear cache. Offline songs are managed separately there."),
        (os.path.join(LOCAL, "Google", "Chrome", "User Data"), "Chrome: all profile data (including cache)", "Use chrome://settings/content/all to remove site data. Do not delete the folder: logins, bookmarks and history are in it."),
        (os.path.join(LOCAL, "Packages", "MSTeams_8wekyb3d8bbwe"), "Microsoft Teams", "Settings > Apps > Installed apps > Teams > Advanced options > Reset (you will need to sign in again)."),
        (os.path.join(LOCAL, "Arduino15", "packages"), "Installed Arduino boards", "Arduino IDE > Boards Manager > Remove the boards you no longer use."),
    ]:
        add(title, scan.folders.get(path, [0])[0], how)
    docker = os.path.join(LOCAL, "Docker", "wsl")
    add("Docker disk", disk_files(docker, os.path.join(docker, "*"), os.path.join(docker, "*", "*")),
        "Run  docker system prune  to remove stopped containers, unused networks, dangling images and build cache. The disk file keeps its size until it is compacted: quit Docker Desktop, run  wsl --shutdown , then in diskpart use  select vdisk file=\"path to the .vhdx\"  and  compact vdisk . Do not delete the file.")
    add("WSL Linux disks", disk_files(os.path.join(LOCAL, "wsl", "*"), os.path.join(LOCAL, "Packages", "*", "LocalState")),
        "Delete files you do not need inside Linux. Then run  wsl --shutdown  and in diskpart use  select vdisk file=\"path to ext4.vhdx\"  and  compact vdisk . Do not delete the file: your Linux system is in it.")
    # Games on other drives: set STORAGE_CLEANER_GAME_DIRS to folders that hold one folder per game, separated by ";".
    extra = [(os.path.normpath(d.strip()), "Games in " + os.path.normpath(d.strip()),
              "Uninstall them through the launcher they came from.")
             for d in ENV.get("STORAGE_CLEANER_GAME_DIRS", "").split(";") if d.strip()]
    for library, group, how in [
        (os.path.join(STEAM, "steamapps", "common"), "Steam games", "Uninstall in Steam > Library > right-click the game > Manage > Uninstall."),
        *extra,
    ]:
        for game in scan.children.get(library, []):
            add(os.path.basename(game), scan.folders[game][0], how, group)
    return sorted(notes, key=lambda n: -n["size"])


def installed_apps():
    apps = {}
    base = r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"
    for hive, key, view in [(winreg.HKEY_LOCAL_MACHINE, base, winreg.KEY_WOW64_64KEY),
                            (winreg.HKEY_LOCAL_MACHINE, base, winreg.KEY_WOW64_32KEY),
                            (winreg.HKEY_CURRENT_USER, base, 0)]:
        try:
            root = winreg.OpenKey(hive, key, 0, winreg.KEY_READ | view)
        except OSError:
            continue
        for i in range(winreg.QueryInfoKey(root)[0]):
            try:
                sub = winreg.OpenKey(root, winreg.EnumKey(root, i), 0, winreg.KEY_READ | view)
                name = winreg.QueryValueEx(sub, "DisplayName")[0]
                size = winreg.QueryValueEx(sub, "EstimatedSize")[0] * 1024
            except OSError:
                continue
            apps[name] = max(size, apps.get(name, 0))
    return [{"name": n, "size": s} for n, s in sorted(apps.items(), key=lambda a: -a[1])[:60]]
