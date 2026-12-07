"""Things the user picks that should still be there next time, such as the background picture.

They live in %LOCALAPPDATA%\\StorageCleaner, because the page runs on a new port every time
(so the browser's own storage is lost) and the .exe unpacks to a temp folder.
"""
import json
import os

SETTINGS_DIR = os.path.join(os.environ.get("LOCALAPPDATA", os.path.expanduser("~")), "StorageCleaner")
MAX_BACKGROUND = 25 * 1024 * 1024

# Checked by the first bytes, not the file name, so only real pictures are stored.
KINDS = {"png": "image/png", "jpg": "image/jpeg", "gif": "image/gif", "webp": "image/webp", "bmp": "image/bmp"}


def picture_kind(data):
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp"
    if data[:2] == b"BM":
        return "bmp"
    return None


VIEW_FILE = "background.json"
DEFAULT_VIEW = {"x": 50.0, "y": 50.0, "zoom": 1.0}


def load_view():
    """Which part of the picture shows: x and y in percent (the point kept in view) and zoom (1 to 4)."""
    try:
        with open(os.path.join(SETTINGS_DIR, VIEW_FILE), encoding="utf-8") as f:
            return clean_view(json.load(f))
    except (OSError, ValueError):
        return dict(DEFAULT_VIEW)


def clean_view(view):
    def number(key, low, high):
        try:
            value = float(view.get(key, DEFAULT_VIEW[key]))
        except (TypeError, ValueError, AttributeError):
            value = DEFAULT_VIEW[key]
        return min(max(value, low), high) if value == value else DEFAULT_VIEW[key]  # NaN check
    return {"x": number("x", 0, 100), "y": number("y", 0, 100), "zoom": number("zoom", 1, 4)}


def save_view(view):
    os.makedirs(SETTINGS_DIR, exist_ok=True)
    with open(os.path.join(SETTINGS_DIR, VIEW_FILE), "w", encoding="utf-8") as f:
        json.dump(clean_view(view if isinstance(view, dict) else {}), f)


def background_files():
    return [os.path.join(SETTINGS_DIR, "background." + ext) for ext in KINDS]


def save_background(data):
    """Store the picture as the background. Returns an error text, or "" when it worked."""
    if len(data) > MAX_BACKGROUND:
        return "The picture is larger than 25 MB."
    kind = picture_kind(data)
    if not kind:
        return "That file is not a PNG, JPG, GIF, WebP or BMP picture."
    os.makedirs(SETTINGS_DIR, exist_ok=True)
    clear_background()
    with open(os.path.join(SETTINGS_DIR, "background." + kind), "wb") as f:
        f.write(data)
    return ""


def load_background():
    """Returns (bytes, content type), or None when the default art is used."""
    for path in background_files():
        if os.path.isfile(path):
            with open(path, "rb") as f:
                return f.read(), KINDS[path.rsplit(".", 1)[1]]
    return None


def clear_background():
    """Go back to the default art. Only removes the copy this program stored itself."""
    for path in background_files() + [os.path.join(SETTINGS_DIR, VIEW_FILE)]:
        if os.path.isfile(path):
            os.remove(path)
