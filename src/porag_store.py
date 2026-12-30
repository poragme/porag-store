#!/usr/bin/env python3
"""Porag Store - a native Linux app store.

Reads the real apt catalogue on the machine (apt-cache dumpavail), so every
package in the enabled repositories is searchable and installable.
Install/remove run through pkexec + apt-get; the system asks for the
password, this app never sees or stores it.
"""
import gzip
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import messagebox

APP_NAME = "Porag Store"
VERSION = "1.2.0"
CACHE_DIR = os.path.join(
    os.environ.get("XDG_CACHE_HOME", os.path.expanduser("~/.cache")),
    "porag-store")
CACHE_FILE = os.path.join(CACHE_DIR, "catalogue.json.gz")
CACHE_MAX_AGE = 24 * 3600

# ---------------------------------------------------------------- palette
BG = "#f6f3ec"          # warm cream
SURFACE = "#ffffff"
SIDEBAR = "#173f35"     # deep green
SIDEBAR_HOVER = "#1f5245"
SIDEBAR_ACTIVE = "#2a6b58"
INK = "#1d2a26"
MUTED = "#6b7a72"
ACCENT = "#1e7a5a"
ACCENT_DARK = "#155c43"
AMBER = "#e8a13a"
BORDER = "#e2ddd0"
DANGER = "#b3402e"

TILE_COLORS = [
    "#1e7a5a", "#2563eb", "#b3402e", "#7c4dbd", "#c26d1b",
    "#0e7490", "#a21caf", "#4d7c0f", "#be185d", "#334155",
    "#92600a", "#0f766e", "#9d2c4a", "#3b5bdb", "#5f6c37",
]

FONT = "DejaVu Sans"
F_TITLE = (FONT, 17, "bold")
F_H2 = (FONT, 13, "bold")
F_BODY = (FONT, 10)
F_SMALL = (FONT, 9)
F_CARD = (FONT, 11, "bold")
F_SIDE = (FONT, 10)
F_SIDE_B = (FONT, 10, "bold")

# ------------------------------------------------------------ curated data
# Only shown if the package really exists in the local apt catalogue.
POPULAR = [
    ("vlc", "VLC Media Player"), ("firefox", "Firefox"),
    ("chromium-browser", "Chromium"), ("libreoffice", "LibreOffice"),
    ("gimp", "GIMP"), ("obs-studio", "OBS Studio"),
    ("steam", "Steam"), ("telegram-desktop", "Telegram"),
    ("thunderbird", "Thunderbird"), ("blender", "Blender"),
    ("inkscape", "Inkscape"), ("krita", "Krita"),
    ("audacity", "Audacity"), ("kdenlive", "Kdenlive"),
    ("shotcut", "Shotcut"), ("handbrake", "HandBrake"),
    ("mpv", "mpv Player"), ("qbittorrent", "qBittorrent"),
    ("filezilla", "FileZilla"), ("geany", "Geany"),
    ("code", "Visual Studio Code"), ("gparted", "GParted"),
    ("timeshift", "Timeshift"), ("virtualbox", "VirtualBox"),
    ("wine", "Wine"), ("lutris", "Lutris"),
    ("calibre", "Calibre"), ("okular", "Okular"),
    ("supertuxkart", "SuperTuxKart"), ("0ad", "0 A.D."),
    ("wesnoth", "Battle for Wesnoth"), ("minetest", "Minetest"),
    ("luanti", "Luanti"), ("synaptic", "Synaptic"),
    ("bleachbit", "BleachBit"), ("htop", "htop"),
    ("git", "Git"), ("darktable", "darktable"),
    ("shotwell", "Shotwell"), ("rhythmbox", "Rhythmbox"),
    ("celluloid", "Celluloid"), ("pinta", "Pinta"),
    ("tuxpaint", "Tux Paint"), ("pidgin", "Pidgin"),
    ("hexchat", "HexChat"), ("deluge", "Deluge"),
    ("transmission-gtk", "Transmission"), ("foliate", "Foliate"),
    ("strawberry", "Strawberry"), ("gnome-tweaks", "GNOME Tweaks"),
]
PRETTY = dict(POPULAR)
POPULAR_SET = {p for p, _ in POPULAR}

CATEGORIES = [
    ("Home", None),
    ("Popular", "popular"),
    ("Games", {"games"}),
    ("Internet", {"web", "net", "mail", "news", "comm"}),
    ("Office", {"editors", "text", "tex", "doc"}),
    ("Graphics", {"graphics"}),
    ("Audio & Video", {"video", "sound"}),
    ("Development", {"devel", "vcs", "interpreters", "python", "java",
                      "ruby", "lisp", "ocaml", "haskell", "rust", "golang"}),
    ("Education", {"education", "science", "math", "electronics"}),
    ("Utilities", {"utils", "misc", "x11", "gnome", "kde", "xfce",
                    "fonts", "shells", "otherosfs"}),
    ("System", {"admin", "kernel", "base", "boot", "metapackages",
                 "embedded"}),
    ("Installed", "installed"),
    ("Updates", "updates"),
    ("Porag Apps", "porag"),
]

PORAG_APPS = [
    ("Porag Dhaka — Open World", "GTA-style open world game set in Dhaka. "
     "Play in the browser.", "https://poragme.github.io/porag-dhaka-open-world/"),
    ("Porag City — Open World", "Open world city game with cars, missions "
     "and a big map.", "https://poragme.github.io/porag-city-open-world/"),
    ("Porag 2D to 3D AI", "Turn a photo into a real 360-degree 3D model.",
     "https://poragme.github.io/porag-2d-to-3d-ai/"),
    ("Porag Photo", "Photo editor for Linux, made by Porag.",
     "https://porag.me/apps.html"),
    ("Porag Codes", "Code editor with 28 languages.",
     "https://porag.me/apps.html"),
    ("Porag Football", "Football game for Linux.",
     "https://porag.me/games.html"),
    ("Porag Car Race", "Car racing game for Linux.",
     "https://porag.me/games.html"),
    ("Porag Patience", "15-level platformer game.",
     "https://porag.me/games.html"),
    ("All Porag apps & games", "The full catalogue on porag.me.",
     "https://porag.me/"),
]


def pretty_name(pkg):
    if pkg in PRETTY:
        return PRETTY[pkg]
    name = re.sub(r"[-_]+", " ", pkg).strip()
    return name[:1].upper() + name[1:] if name else pkg


def human_size(nbytes):
    if not nbytes:
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if nbytes < 1024:
            return f"{nbytes:.0f} {unit}" if unit == "B" else f"{nbytes:.1f} {unit}"
        nbytes /= 1024.0
    return f"{nbytes:.1f} TB"


def tile_color(pkg):
    h = int(hashlib.md5(pkg.encode()).hexdigest(), 16)
    return TILE_COLORS[h % len(TILE_COLORS)]


# ------------------------------------------------------------- real icons
# Package name -> icon names to try, best first. The desktop file of an
# installed app (parsed below) always wins over this list; the list mainly
# helps for apps that are not installed yet but whose icon already exists
# in a theme or in the AppStream icon cache.
ICON_ALIASES = {
    "vlc": ["vlc", "org.videolan.VLC"],
    "firefox": ["firefox", "firefox-esr", "org.mozilla.firefox"],
    "chromium-browser": ["chromium-browser", "chromium",
                         "org.chromium.Chromium"],
    "chromium": ["chromium", "chromium-browser"],
    "libreoffice": ["libreoffice-startcenter", "libreoffice-main",
                    "libreoffice", "org.libreoffice.LibreOffice"],
    "gimp": ["gimp", "org.gimp.GIMP"],
    "obs-studio": ["obs", "obs-studio", "com.obsproject.Studio"],
    "steam": ["steam", "com.valvesoftware.Steam"],
    "telegram-desktop": ["telegram", "org.telegram.desktop",
                         "telegram-desktop"],
    "thunderbird": ["thunderbird", "org.mozilla.Thunderbird"],
    "blender": ["blender", "org.blender.Blender"],
    "inkscape": ["inkscape", "org.inkscape.Inkscape"],
    "krita": ["krita", "org.kde.krita"],
    "audacity": ["audacity", "org.audacityteam.Audacity"],
    "kdenlive": ["kdenlive", "org.kde.kdenlive"],
    "shotcut": ["shotcut", "org.shotcut.Shotcut"],
    "handbrake": ["handbrake", "fr.handbrake.ghb", "ghb"],
    "mpv": ["mpv", "io.mpv.Mpv"],
    "qbittorrent": ["qbittorrent", "org.qbittorrent.qBittorrent"],
    "filezilla": ["filezilla", "org.filezillaproject.Filezilla"],
    "geany": ["geany", "org.geany.Geany"],
    "code": ["code", "vscode", "com.visualstudio.code",
             "visual-studio-code"],
    "gparted": ["gparted", "org.gnome.GParted"],
    "timeshift": ["timeshift"],
    "virtualbox": ["virtualbox", "org.virtualbox.VirtualBox", "VBox"],
    "wine": ["wine", "org.winehq.Wine"],
    "lutris": ["lutris", "net.lutris.Lutris"],
    "calibre": ["calibre", "calibre-gui", "com.calibre_ebook.calibre"],
    "okular": ["okular", "org.kde.okular"],
    "supertuxkart": ["supertuxkart", "net.supertuxkart.SuperTuxKart"],
    "0ad": ["0ad", "com.play0ad.zeroad"],
    "wesnoth": ["wesnoth", "org.wesnoth.Wesnoth"],
    "minetest": ["minetest", "luanti", "org.minetest.minetest"],
    "luanti": ["luanti", "minetest", "org.luanti.luanti"],
    "synaptic": ["synaptic"],
    "bleachbit": ["bleachbit", "org.bleachbit.BleachBit"],
    "htop": ["htop"],
    "git": ["git", "git-logo"],
    "darktable": ["darktable", "org.darktable.Darktable"],
    "shotwell": ["shotwell", "org.gnome.Shotwell"],
    "rhythmbox": ["rhythmbox", "org.gnome.Rhythmbox3"],
    "celluloid": ["celluloid", "io.github.celluloid_player.Celluloid"],
    "pinta": ["pinta", "com.github.PintaProject.Pinta"],
    "tuxpaint": ["tuxpaint"],
    "pidgin": ["pidgin", "im.pidgin.Pidgin"],
    "hexchat": ["hexchat", "io.github.Hexchat"],
    "deluge": ["deluge", "org.deluge_torrent.deluge"],
    "transmission-gtk": ["transmission", "transmission-gtk",
                         "com.transmissionbt.Transmission"],
    "foliate": ["foliate", "com.github.johnfactotum.Foliate"],
    "strawberry": ["strawberry", "org.strawberrymusicplayer.strawberry"],
    "gnome-tweaks": ["gnome-tweaks", "org.gnome.tweaks",
                     "gnome-tweak-tool"],
}

# Preferred icon themes, best first. Anything else found on disk is tried
# after these and before hicolor (where apps install their own icons).
_THEME_PREF = ["papirus", "papirus-dark", "papirus-light", "yaru",
               "breeze", "breeze-dark", "adwaita", "humanity",
               "ubuntu-mono-light", "ubuntu-mono-dark"]
_ICON_SIZES = [16, 22, 24, 32, 36, 48, 64, 72, 96, 128, 192, 256, 512]


def _data_dirs():
    dirs = [os.environ.get("XDG_DATA_HOME") or
            os.path.expanduser("~/.local/share")]
    dirs += [d for d in os.environ.get(
        "XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":") if d]
    return dirs


def _bundled_icon_dirs():
    """Dirs holding the icons shipped with Porag Store itself.

    In the .deb they live in /usr/share/porag-store/icons (found both
    absolutely and relative to /usr/bin/porag-store, so an extracted
    .deb works too); in the source tree they are the repo's icons/
    folder, next to or one level above this script. Sources and
    licences for every bundled icon are in icons/LICENSES.txt.
    """
    here = os.path.dirname(os.path.realpath(__file__))
    candidates = [
        os.path.join(here, "icons"),
        os.path.join(here, "..", "icons"),
        os.path.join(here, "..", "share", "porag-store", "icons"),
        "/usr/share/porag-store/icons",
        "/usr/local/share/porag-store/icons",
    ]
    seen, out = set(), []
    for path in candidates:
        norm = os.path.normpath(path)
        if norm not in seen:
            seen.add(norm)
            out.append(norm)
    return out


class IconFinder:
    """Finds a real PNG icon for a package on this machine.

    Sources, in order: the Icon= of an installed app's .desktop file,
    icon themes under the XDG data dirs (Papirus, Yaru, Adwaita, breeze,
    hicolor, ...), /usr/share/pixmaps, and the AppStream icon cache
    (/var/lib/app-info, /usr/share/swcatalog) which also covers many
    apps that are not installed yet. If the machine has none of those
    for a package, the 64px icon bundled with Porag Store for each of
    the curated Popular apps is used (see icons/LICENSES.txt), so they
    show a real icon even with no icon theme installed. Only packages
    with no icon anywhere keep the letter tile.

    Only PNG is used: Tkinter's PhotoImage reads PNG natively, while
    SVG would need an external converter that is not guaranteed to be
    installed. Apps with only an SVG icon keep the letter tile.

    The desktop/theme index is built once, lazily, on first use (a few
    directory listings, no full filesystem walk), and every lookup
    result is cached per (package, tile size).
    """

    def __init__(self):
        self._ready = False
        self._desktop_icons = {}   # desktop id / exec name -> icon name
        self._theme_dirs = {}      # nominal size -> [apps dirs, best first]
        self._appstream_dirs = {}  # nominal size -> [dirs]
        self._bundled = {}         # package name -> bundled PNG path
        self._cache = {}           # (pkg, size) -> path or None

    # ------------------------------------------------------------ index
    def _ensure_index(self):
        if self._ready:
            return
        self._ready = True
        try:
            self._index_desktop_files()
        except Exception:
            pass
        try:
            self._index_themes()
        except Exception:
            pass
        try:
            self._index_appstream()
        except Exception:
            pass
        try:
            self._index_bundled()
        except Exception:
            pass

    def _index_bundled(self):
        for icons_dir in _bundled_icon_dirs():
            try:
                names = os.listdir(icons_dir)
            except OSError:
                continue
            for fname in names:
                if fname.lower().endswith(".png"):
                    # First (highest-priority) directory wins.
                    self._bundled.setdefault(
                        fname[:-len(".png")],
                        os.path.join(icons_dir, fname))

    def _index_desktop_files(self):
        app_dirs = [os.path.join(d, "applications") for d in _data_dirs()]
        app_dirs += ["/var/lib/snapd/desktop/applications",
                     "/var/lib/flatpak/exports/share/applications",
                     os.path.expanduser(
                         "~/.local/share/flatpak/exports/share/applications")]
        for app_dir in app_dirs:
            try:
                names = os.listdir(app_dir)
            except OSError:
                continue
            for fname in names:
                if not fname.endswith(".desktop"):
                    continue
                icon, exec_name = self._parse_desktop(
                    os.path.join(app_dir, fname))
                if not icon:
                    continue
                keys = [fname[:-len(".desktop")].lower()]
                if exec_name:
                    keys.append(exec_name.lower())
                for key in keys:
                    # First (highest-priority) directory wins.
                    self._desktop_icons.setdefault(key, icon)

    @staticmethod
    def _parse_desktop(path):
        """Return (Icon=, exec binary name) from the main entry only."""
        icon = exec_name = None
        in_entry = False
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    line = line.strip()
                    if line.startswith("["):
                        if in_entry:
                            break   # main entry ended (actions follow)
                        in_entry = line == "[Desktop Entry]"
                        continue
                    if not in_entry:
                        continue
                    if icon is None and line.startswith("Icon="):
                        icon = line[5:].strip()
                    elif exec_name is None and line.startswith("Exec="):
                        parts = [p for p in line[5:].split()
                                 if "=" not in p and p != "env"]
                        if parts:
                            exec_name = os.path.basename(
                                parts[0].strip("\"'"))
                    if icon and exec_name:
                        break
        except OSError:
            return None, None
        return icon, exec_name

    def _index_themes(self):
        found = []   # (root priority, theme priority, theme path)
        for root_pri, data_dir in enumerate(_data_dirs()):
            icons_root = os.path.join(data_dir, "icons")
            try:
                themes = os.listdir(icons_root)
            except OSError:
                continue
            for theme in themes:
                path = os.path.join(icons_root, theme)
                if not os.path.isdir(path):
                    continue
                low = theme.lower()
                if low in _THEME_PREF:
                    pri = _THEME_PREF.index(low)
                elif low == "hicolor":
                    pri = 60
                elif low == "locolor":
                    pri = 99
                else:
                    pri = 50      # e.g. Zorin's own themes
                found.append((root_pri, pri, path))
        found.sort(key=lambda t: (t[0], t[1]))
        for _root_pri, _pri, theme_path in found:
            for size in _ICON_SIZES:
                for sub in (f"{size}x{size}/apps", f"{size}x{size}@2x/apps",
                            f"apps/{size}", f"apps/{size}x{size}"):
                    apps_dir = os.path.join(theme_path, sub)
                    if os.path.isdir(apps_dir):
                        self._theme_dirs.setdefault(size, []).append(apps_dir)

    def _index_appstream(self):
        roots = ["/var/lib/app-info/icons", "/usr/share/swcatalog/icons"]
        for root in roots:
            try:
                origins = os.listdir(root)
            except OSError:
                continue
            for origin in origins:
                origin_path = os.path.join(root, origin)
                if not os.path.isdir(origin_path):
                    continue
                for size in _ICON_SIZES:
                    size_dir = os.path.join(origin_path, f"{size}x{size}")
                    if os.path.isdir(size_dir):
                        self._appstream_dirs.setdefault(size, []).append(
                            size_dir)

    # ------------------------------------------------------------ lookup
    def _candidates(self, pkg):
        names = []
        desktop_icon = self._desktop_icons.get(pkg.lower())
        if desktop_icon:
            names.append(desktop_icon)
        names += ICON_ALIASES.get(pkg, [])
        names.append(pkg)
        for suffix in ("-desktop", "-browser", "-gtk", "-qt", "-bin",
                       "-common"):
            if pkg.endswith(suffix):
                names.append(pkg[:-len(suffix)])
        seen, out = set(), []
        for name in names:
            if name and name not in seen:
                seen.add(name)
                out.append(name)
        return out

    def find(self, pkg, tile_size):
        """Best PNG icon path for pkg on a tile_size tile, or None."""
        if not pkg or " " in pkg:      # Porag Apps display names etc.
            return None
        key = (pkg, tile_size)
        if key in self._cache:
            return self._cache[key]
        self._ensure_index()
        result = self._find(pkg, tile_size)
        self._cache[key] = result
        return result

    def _find(self, pkg, tile_size):
        candidates = self._candidates(pkg)
        # An absolute Icon= path from a desktop file, if it is a PNG.
        for name in candidates:
            if name.startswith("/") and name.lower().endswith(".png") \
                    and os.path.isfile(name):
                return name
        names = [os.path.splitext(os.path.basename(n))[0]
                 if n.startswith("/") else n for n in candidates]
        target = tile_size - 4
        # Nominal sizes closest to the target first (48 for a card,
        # 72/64/96 for the detail page), never tiny 16/22px icons.
        sizes = sorted((s for s in _ICON_SIZES if s >= 32),
                       key=lambda s: (abs(s - target) / max(s, target), -s))
        for size in sizes[:6]:
            for name in names:
                for apps_dir in self._theme_dirs.get(size, []):
                    path = os.path.join(apps_dir, name + ".png")
                    if os.path.isfile(path):
                        return path
                for cache_dir in self._appstream_dirs.get(size, []):
                    path = os.path.join(cache_dir, name + ".png")
                    if os.path.isfile(path):
                        return path
        for name in names:
            path = os.path.join("/usr/share/pixmaps", name + ".png")
            if os.path.isfile(path):
                return path
        # Last resort before the letter tile: the icon bundled with
        # Porag Store (curated Popular apps, keyed by package name;
        # alias names cover e.g. chromium -> chromium-browser.png).
        for name in [pkg] + names:
            path = self._bundled.get(name)
            if path:
                return path
        return None


# ------------------------------------------------------------- catalogue
class Catalogue:
    def __init__(self):
        self.packages = {}      # name -> dict
        self.installed = set()
        self.ready = False

    def load(self, progress_cb):
        try:
            if self._load_cache():
                progress_cb("cache")
            else:
                self._parse_apt(progress_cb)
                self._save_cache()
        except Exception as exc:  # keep app alive with empty catalogue
            progress_cb(f"error:{exc}")
        self._load_installed()
        self.ready = True
        progress_cb("done")

    def _load_cache(self):
        try:
            if time.time() - os.path.getmtime(CACHE_FILE) > CACHE_MAX_AGE:
                return False
            with gzip.open(CACHE_FILE, "rt", encoding="utf-8") as fh:
                data = json.load(fh)
            self.packages = {p["name"]: p for p in data}
            return bool(self.packages)
        except Exception:
            return False

    def _save_cache(self):
        try:
            os.makedirs(CACHE_DIR, exist_ok=True)
            tmp = CACHE_FILE + ".tmp"
            with gzip.open(tmp, "wt", encoding="utf-8") as fh:
                json.dump(list(self.packages.values()), fh)
            os.replace(tmp, CACHE_FILE)
        except Exception:
            pass

    def _parse_apt(self, progress_cb):
        proc = subprocess.Popen(
            ["apt-cache", "dumpavail"],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
            errors="replace")
        cur = {}
        last_field = None
        count = 0
        for line in proc.stdout:
            if line == "\n":
                if cur.get("name") and cur["name"] not in self.packages:
                    self.packages[cur["name"]] = cur
                    count += 1
                    if count % 20000 == 0:
                        progress_cb(f"loading:{count}")
                cur, last_field = {}, None
                continue
            if line[:1] in (" ", "\t"):      # continuation (long desc)
                if last_field == "long" and len(cur.get("long", "")) < 1500:
                    text = line.strip()
                    cur["long"] = (cur.get("long", "") + " " +
                                   ("" if text == "." else text)).strip()
                continue
            key, _, val = line.partition(":")
            val = val.strip()
            last_field = None
            if key == "Package":
                cur["name"] = val
            elif key == "Version":
                cur.setdefault("version", val)
            elif key == "Section":
                # sections look like "universe/games" or "games"
                cur.setdefault("section", val.rsplit("/", 1)[-1])
            elif key == "Size":
                try:
                    cur.setdefault("size", int(val))
                except ValueError:
                    pass
            elif key == "Installed-Size":
                try:
                    cur.setdefault("installed_size", int(val) * 1024)
                except ValueError:
                    pass
            elif key == "Homepage":
                cur.setdefault("homepage", val)
            elif key == "Description":
                cur.setdefault("desc", val)
                cur.setdefault("long", "")
                last_field = "long"
        proc.wait()
        if cur.get("name") and cur["name"] not in self.packages:
            self.packages[cur["name"]] = cur

    def _load_installed(self):
        try:
            out = subprocess.run(
                ["dpkg-query", "-W", "-f=${db:Status-Status} ${Package}\n"],
                capture_output=True, text=True, timeout=60).stdout
            self.installed = {ln.split(" ", 1)[1] for ln in out.splitlines()
                              if ln.startswith("installed ")}
        except Exception:
            self.installed = set()

    # ------------------------------------------------------------ queries
    def popular(self):
        return [self.packages[p] for p, _ in POPULAR if p in self.packages]

    def by_category(self, sections):
        items = [p for p in self.packages.values()
                 if p.get("section") in sections]
        items.sort(key=lambda p: (p["name"] not in POPULAR_SET,
                                  p["name"] not in self.installed,
                                  p["name"]))
        return items

    def installed_list(self):
        items = [self.packages[n] for n in self.installed
                 if n in self.packages]
        items.sort(key=lambda p: p["name"])
        return items

    def search(self, query, limit=90):
        q = query.strip().lower()
        if not q:
            return []
        scored = []
        for p in self.packages.values():
            name = p["name"]
            if name == q:
                score = 0
            elif name.startswith(q):
                score = 1
            elif q in name:
                score = 2
            elif q in p.get("desc", "").lower():
                score = 3
            else:
                continue
            if name in POPULAR_SET:
                score -= 0.5
            # library/dev packages sink below real apps
            if name.startswith(("lib", "python3-", "gir1.2-")) or \
                    name.endswith(("-dev", "-dbg", "-doc", "-common")):
                score += 2
            scored.append((score, name, p))
        scored.sort(key=lambda t: (t[0], t[1]))
        return [p for _, _, p in scored[:limit]]


# ---------------------------------------------------------------- updates
_UPGRADABLE_RE = re.compile(
    r"^(?P<name>[^/\s]+)/(?P<suite>\S+)\s+(?P<new_version>\S+)\s+"
    r"(?P<arch>\S+)(?:\s+\[upgradable from:\s*(?P<current_version>[^\]]+)\])?")


def parse_upgradable(text):
    """Parse `apt list --upgradable` output.

    Lines look like:
      git/noble-updates 1:2.43.0-1ubuntu7.5 amd64 [upgradable from: 1:2.43.0-1ubuntu7.4]
    The "Listing..." header and any warning lines are ignored.
    """
    updates = []
    for line in text.splitlines():
        match = _UPGRADABLE_RE.match(line.strip())
        if not match:
            continue
        item = match.groupdict()
        item["current_version"] = item["current_version"] or ""
        updates.append(item)
    updates.sort(key=lambda u: (u["name"] not in POPULAR_SET, u["name"]))
    return updates


def fetch_upgradable():
    """Upgradable packages from the last package refresh.

    This only lists; it never runs `apt update`, so it needs no
    password and does not change the system.
    """
    out = subprocess.run(
        ["apt", "list", "--upgradable"],
        capture_output=True, text=True, timeout=120).stdout
    return parse_upgradable(out)


# ------------------------------------------------------------------- UI
class StoreApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("1180x760")
        self.minsize(900, 560)
        self.configure(bg=BG)
        self.catalogue = Catalogue()
        self.icon_finder = IconFinder()
        self._icon_images = {}     # (pkg, size) -> PhotoImage or None
        self.current_category = "Home"
        self.current_items = []
        self.show_count = 48
        self.search_after = None
        self.busy = False
        self.updates = None        # None = not checked yet
        self.updates_error = None
        self._build_layout()
        self._show_loading()
        threading.Thread(target=self._load_bg, daemon=True).start()
        self._refresh_updates()

    # ------------------------------------------------------------ layout
    def _build_layout(self):
        header = tk.Frame(self, bg=SURFACE, height=64)
        header.pack(fill="x", side="top")
        header.pack_propagate(False)
        logo = tk.Canvas(header, width=40, height=40, bg=SURFACE,
                         highlightthickness=0)
        logo.pack(side="left", padx=(16, 10), pady=12)
        self._round_rect(logo, 1, 1, 39, 39, 10, fill=SIDEBAR, outline="")
        logo.create_text(20, 21, text="P", fill="white",
                         font=(FONT, 18, "bold"))
        tk.Label(header, text=APP_NAME, bg=SURFACE, fg=INK,
                 font=F_TITLE).pack(side="left")
        self.count_label = tk.Label(header, text="", bg=SURFACE, fg=MUTED,
                                    font=F_SMALL)
        self.count_label.pack(side="left", padx=12, pady=(8, 0))

        search_wrap = tk.Frame(header, bg=BG, highlightbackground=BORDER,
                               highlightthickness=1)
        search_wrap.pack(side="right", padx=16, pady=14)
        tk.Label(search_wrap, text="Search", bg=BG, fg=MUTED,
                 font=F_SMALL).pack(side="left", padx=(10, 2))
        self.search_var = tk.StringVar()
        entry = tk.Entry(search_wrap, textvariable=self.search_var, width=34,
                         bg=BG, fg=INK, relief="flat", font=F_BODY,
                         insertbackground=INK)
        entry.pack(side="left", padx=(0, 10), pady=6)
        entry.bind("<KeyRelease>", self._on_search_key)
        self.search_entry = entry

        body = tk.Frame(self, bg=BG)
        body.pack(fill="both", expand=True)

        sidebar = tk.Frame(body, bg=SIDEBAR, width=196)
        sidebar.pack(fill="y", side="left")
        sidebar.pack_propagate(False)
        tk.Label(sidebar, text="CATEGORIES", bg=SIDEBAR, fg="#9fc4b8",
                 font=(FONT, 8, "bold")).pack(anchor="w", padx=18,
                                               pady=(16, 6))
        self.side_buttons = {}     # name -> (row, label, badge or None)
        self.updates_badge = None
        for name, _ in CATEGORIES:
            row = tk.Frame(sidebar, bg=SIDEBAR, cursor="hand2")
            row.pack(fill="x")
            btn = tk.Label(row, text=name, bg=SIDEBAR, fg="#e8f2ee",
                           font=F_SIDE, anchor="w", padx=18, pady=7,
                           cursor="hand2")
            btn.pack(side="left", fill="x", expand=True)
            badge = None
            if name == "Updates":
                badge = tk.Label(row, text="", bg=SIDEBAR, fg="#173f35",
                                 font=(FONT, 8, "bold"), padx=6, pady=1,
                                 cursor="hand2")
                badge.pack(side="right", padx=(0, 14))
                self.updates_badge = badge
            widgets = (row, btn) + ((badge,) if badge else ())
            for widget in widgets:
                widget.bind("<Button-1>",
                            lambda e, n=name: self.show_category(n))
                widget.bind("<Enter>", lambda e, n=name:
                            self._sidebar_paint(n, hover=True))
                widget.bind("<Leave>", lambda e, n=name:
                            self._sidebar_paint(n))
            self.side_buttons[name] = (row, btn, badge)
        tk.Label(sidebar, text=f"{APP_NAME} {VERSION}\nMade by Porag",
                 bg=SIDEBAR, fg="#7fa99c", font=(FONT, 8),
                 justify="left").pack(side="bottom", anchor="w",
                                       padx=18, pady=14)

        self.main = tk.Frame(body, bg=BG)
        self.main.pack(fill="both", expand=True, side="left")

        self.canvas = tk.Canvas(self.main, bg=BG, highlightthickness=0)
        self.scrollbar = tk.Scrollbar(self.main, orient="vertical",
                                      command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.scrollbar.pack(fill="y", side="right")
        self.canvas.pack(fill="both", expand=True, side="left")
        self.content = tk.Frame(self.canvas, bg=BG)
        self.content_id = self.canvas.create_window(
            (0, 0), window=self.content, anchor="nw")
        self.content.bind("<Configure>", self._on_content_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.bind_all("<MouseWheel>", self._on_wheel)
        self.bind_all("<Button-4>", lambda e: self._wheel(-3))
        self.bind_all("<Button-5>", lambda e: self._wheel(3))

    def _on_content_configure(self, _e):
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, e):
        self.canvas.itemconfigure(self.content_id, width=e.width)

    def _wheel(self, delta):
        self.canvas.yview_scroll(delta, "units")

    def _on_wheel(self, e):
        self._wheel(-3 if e.delta > 0 else 3)

    @staticmethod
    def _round_rect(canvas, x1, y1, x2, y2, r, **kw):
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r,
               x2, y2, x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r,
               x1, y1 + r, x1, y1]
        return canvas.create_polygon(pts, smooth=True, **kw)

    def _icon_image(self, pkg, size):
        """Real icon as a PhotoImage fitted to the tile, or None.

        Cached per (pkg, size); the cache also keeps the PhotoImage
        alive, which Tkinter requires.
        """
        key = (pkg, size)
        if key in self._icon_images:
            return self._icon_images[key]
        image = None
        path = self.icon_finder.find(pkg, size)
        if path:
            try:
                image = self._fit_image(tk.PhotoImage(file=path), size)
            except tk.TclError:
                image = None       # unreadable PNG -> letter tile
        self._icon_images[key] = image
        return image

    @staticmethod
    def _fit_image(image, size):
        """Scale image to fit a size x size tile (integer zoom/subsample
        only, which is all Tkinter offers without PIL)."""
        target = size - 4
        width = max(image.width(), image.height())
        if width <= 0:
            return image
        best = None    # (error, zoom, subsample)
        for zoom in range(1, 6):
            for sub in range(1, 9):
                result = width * zoom // sub
                if result > size - 2 or result < 16:
                    continue
                error = abs(result - target)
                if best is None or error < best[0]:
                    best = (error, zoom, sub)
        if best is None or (best[1] == 1 and best[2] == 1):
            return image
        if abs(width - target) <= best[0]:
            return image           # already close enough; keep it crisp
        if best[1] > 1:
            image = image.zoom(best[1], best[1])
        if best[2] > 1:
            image = image.subsample(best[2], best[2])
        return image

    def _icon_tile(self, parent, pkg, size=52, bg=SURFACE):
        c = tk.Canvas(parent, width=size, height=size, bg=bg,
                      highlightthickness=0)
        image = self._icon_image(pkg, size)
        if image is not None:
            # Real icon, centred on a subtle tile in the card colour.
            self._round_rect(c, 1, 1, size - 1, size - 1, 12,
                             fill="#f4f1e8", outline=BORDER)
            c.create_image(size / 2, size / 2, image=image)
            return c
        self._round_rect(c, 1, 1, size - 1, size - 1, 12,
                         fill=tile_color(pkg), outline="")
        letter = pretty_name(pkg)[:1].upper()
        c.create_text(size / 2, size / 2 + 1, text=letter, fill="white",
                      font=(FONT, int(size * 0.42), "bold"))
        return c

    def _clear_content(self):
        for child in self.content.winfo_children():
            child.destroy()
        self.canvas.yview_moveto(0)

    # ------------------------------------------------------------ loading
    def _show_loading(self):
        self._clear_content()
        tk.Label(self.content, text="Loading the app catalogue...",
                 bg=BG, fg=INK, font=F_H2).pack(padx=28, pady=(40, 4),
                                                 anchor="w")
        self.loading_label = tk.Label(
            self.content, text="Reading packages from your system.",
            bg=BG, fg=MUTED, font=F_BODY)
        self.loading_label.pack(padx=28, anchor="w")

    def _load_bg(self):
        self.catalogue.load(
            lambda msg: self.after(0, self._load_progress, msg))

    def _load_progress(self, msg):
        if msg.startswith("loading:"):
            n = msg.split(":", 1)[1]
            if getattr(self, "loading_label", None) and \
                    self.loading_label.winfo_exists():
                self.loading_label.configure(
                    text=f"Reading packages from your system... {n} found")
        elif msg == "done":
            total = len(self.catalogue.packages)
            self.count_label.configure(text=f"{total:,} apps available")
            self.show_category("Home")
            hook = getattr(self, "on_ready_hook", None)
            if hook:
                hook()

    # ------------------------------------------------------------ views
    def _sidebar_paint(self, name, hover=False):
        row, btn, badge = self.side_buttons[name]
        if self.current_category == name:
            bg = SIDEBAR_ACTIVE
        elif hover:
            bg = SIDEBAR_HOVER
        else:
            bg = SIDEBAR
        row.configure(bg=bg)
        btn.configure(bg=bg, font=F_SIDE_B
                      if self.current_category == name else F_SIDE)
        if badge is not None:
            count = len(self.updates) if self.updates else 0
            badge.configure(text=str(count) if count else "",
                            bg=AMBER if count else bg)

    def _mark_sidebar(self, name):
        self.current_category = name
        for n in self.side_buttons:
            self._sidebar_paint(n)

    # ------------------------------------------------------------ updates
    def _refresh_updates(self):
        """Check upgradable packages in the background (list only)."""
        def worker():
            try:
                updates, error = fetch_upgradable(), None
            except Exception as exc:
                updates, error = [], str(exc)
            self.after(0, self._updates_ready, updates, error)
        threading.Thread(target=worker, daemon=True).start()

    def _updates_ready(self, updates, error):
        self.updates = updates
        self.updates_error = error
        self._sidebar_paint("Updates")
        if self.current_category == "Updates" and self.catalogue.ready:
            self._show_updates()

    def _show_updates(self):
        self._clear_content()
        head = tk.Frame(self.content, bg=BG)
        head.pack(fill="x", padx=28, pady=(22, 2))
        tk.Label(head, text="Updates", bg=BG, fg=INK,
                 font=F_H2).pack(side="left")
        count = len(self.updates) if self.updates else 0
        update_btn = tk.Button(
            head, text="Update All", font=(FONT, 10, "bold"),
            relief="flat", padx=22, pady=7, cursor="hand2",
            bg=ACCENT, fg="white", activebackground=ACCENT_DARK,
            activeforeground="white", disabledforeground="#cfe0d8",
            state="normal" if count and not self.busy else "disabled",
            command=self.update_all)
        update_btn.pack(side="right")
        tk.Button(head, text="Refresh list", font=F_BODY, relief="flat",
                  bg=SURFACE, fg=ACCENT_DARK, padx=16, pady=7,
                  cursor="hand2", highlightbackground=BORDER,
                  highlightthickness=1,
                  command=self._refresh_updates).pack(side="right",
                                                       padx=(0, 10))
        note = ("Based on the last package refresh on this computer. "
                "Porag Store does not refresh package lists by itself.")
        if self.updates is None:
            sub = "Checking for updates..."
        elif self.updates_error:
            sub = f"Could not check for updates: {self.updates_error}"
        elif count:
            sub = f"{count:,} packages can be updated. {note}"
        else:
            sub = f"Your computer is up to date. {note}"
        tk.Label(self.content, text=sub, bg=BG, fg=MUTED, font=F_SMALL,
                 wraplength=900, justify="left").pack(anchor="w", padx=28,
                                                      pady=(0, 10))
        if not count:
            return
        for item in self.updates[:self.show_count]:
            self._update_row(item)
        if count > self.show_count:
            tk.Button(self.content, text="Show more updates",
                      font=F_BODY, bg=SURFACE, fg=ACCENT_DARK,
                      relief="flat", padx=18, pady=8, cursor="hand2",
                      highlightbackground=BORDER, highlightthickness=1,
                      command=self._show_more_updates).pack(pady=16)

    def _show_more_updates(self):
        self.show_count += 48
        self._show_updates()

    def _update_row(self, item):
        row = tk.Frame(self.content, bg=SURFACE,
                       highlightbackground=BORDER, highlightthickness=1)
        row.pack(fill="x", padx=28, pady=3)
        inner = tk.Frame(row, bg=SURFACE)
        inner.pack(fill="x", padx=14, pady=9)
        self._icon_tile(inner, item["name"], size=44).pack(side="left")
        texts = tk.Frame(inner, bg=SURFACE)
        texts.pack(side="left", fill="x", expand=True, padx=(12, 0))
        tk.Label(texts, text=pretty_name(item["name"]), bg=SURFACE,
                 fg=INK, font=F_CARD, anchor="w").pack(fill="x")
        if item["current_version"]:
            versions = (f"{item['current_version']}  →  "
                        f"{item['new_version']}")
        else:
            versions = f"New version {item['new_version']}"
        tk.Label(texts, text=f"{item['name']}   ·   {versions}",
                 bg=SURFACE, fg=MUTED, font=F_SMALL,
                 anchor="w").pack(fill="x")
        pkg = self.catalogue.packages.get(item["name"])
        if pkg:
            self._bind_click(row, lambda p=pkg: self.show_detail(p))

    def show_category(self, name):
        if not self.catalogue.ready:
            return
        self._mark_sidebar(name)
        self.show_count = 48
        if name == "Home":
            self._show_home()
        elif name == "Porag Apps":
            self._show_porag()
        elif name == "Popular":
            self._show_grid("Popular apps", self.catalogue.popular())
        elif name == "Installed":
            self._show_grid("Installed on this computer",
                            self.catalogue.installed_list())
        elif name == "Updates":
            self._show_updates()
        else:
            sections = dict(CATEGORIES)[name]
            self._show_grid(name, self.catalogue.by_category(sections))

    def _section_title(self, text, sub=""):
        tk.Label(self.content, text=text, bg=BG, fg=INK,
                 font=F_H2).pack(anchor="w", padx=28, pady=(22, 2))
        if sub:
            tk.Label(self.content, text=sub, bg=BG, fg=MUTED,
                     font=F_SMALL).pack(anchor="w", padx=28, pady=(0, 6))

    def _show_home(self):
        self._clear_content()
        banner = tk.Frame(self.content, bg=SIDEBAR)
        banner.pack(fill="x", padx=28, pady=(22, 6))
        tk.Label(banner, text="Every Linux app, one store.",
                 bg=SIDEBAR, fg="white", font=(FONT, 16, "bold")
                 ).pack(anchor="w", padx=22, pady=(16, 2))
        total = len(self.catalogue.packages)
        tk.Label(banner,
                 text=f"{total:,} packages from your system repositories. "
                      "Search anything, install with one click.",
                 bg=SIDEBAR, fg="#bcd8cf", font=F_BODY
                 ).pack(anchor="w", padx=22, pady=(0, 16))
        self._section_title("Popular apps")
        self._card_grid(self.catalogue.popular()[:12])
        self._section_title("Games")
        self._card_grid(self.catalogue.by_category({"games"})[:6])

    def _show_grid(self, title, items):
        self._clear_content()
        self.current_items = items
        self._section_title(title, f"{len(items):,} apps")
        self._card_grid(items[:self.show_count])
        if len(items) > self.show_count:
            btn = tk.Button(self.content, text="Show more apps",
                            font=F_BODY, bg=SURFACE, fg=ACCENT_DARK,
                            relief="flat", padx=18, pady=8, cursor="hand2",
                            highlightbackground=BORDER, highlightthickness=1,
                            command=self._show_more)
            btn.pack(pady=16)

    def _show_more(self):
        self.show_count += 48
        title = self.current_category
        self._show_grid(title if title != "Popular" else "Popular apps",
                        self.current_items)

    def _card_grid(self, items):
        grid = tk.Frame(self.content, bg=BG)
        grid.pack(fill="x", padx=22, pady=4)
        for col in range(3):
            grid.columnconfigure(col, weight=1, uniform="cards")
        for i, pkg in enumerate(items):
            self._card(grid, pkg).grid(row=i // 3, column=i % 3,
                                       sticky="nsew", padx=6, pady=6)

    def _card(self, parent, pkg):
        card = tk.Frame(parent, bg=SURFACE, highlightbackground=BORDER,
                        highlightthickness=1, cursor="hand2")
        top = tk.Frame(card, bg=SURFACE)
        top.pack(fill="x", padx=14, pady=(14, 0))
        self._icon_tile(top, pkg["name"]).pack(side="left")
        texts = tk.Frame(top, bg=SURFACE)
        texts.pack(side="left", fill="x", expand=True, padx=(12, 0))
        tk.Label(texts, text=pretty_name(pkg["name"]), bg=SURFACE, fg=INK,
                 font=F_CARD, anchor="w").pack(fill="x")
        meta = " · ".join(x for x in [
            human_size(pkg.get("installed_size") or pkg.get("size")),
            pkg.get("section", "")] if x)
        tk.Label(texts, text=meta, bg=SURFACE, fg=MUTED, font=F_SMALL,
                 anchor="w").pack(fill="x")
        desc = pkg.get("desc", "")
        if len(desc) > 86:
            desc = desc[:83].rstrip() + "..."
        tk.Label(card, text=desc, bg=SURFACE, fg="#44554d", font=F_SMALL,
                 anchor="nw", justify="left", wraplength=250, height=2
                 ).pack(fill="x", padx=14, pady=(8, 4))
        bottom = tk.Frame(card, bg=SURFACE)
        bottom.pack(fill="x", padx=14, pady=(0, 12))
        self._install_button(bottom, pkg).pack(side="right")
        self._bind_click(card, lambda p=pkg: self.show_detail(p))
        return card

    def _bind_click(self, widget, command):
        """Make a whole card (icon included) clickable, except buttons."""
        if not isinstance(widget, tk.Button):
            widget.bind("<Button-1>", lambda e: command())
        for child in widget.winfo_children():
            self._bind_click(child, command)

    def _install_button(self, parent, pkg):
        installed = pkg["name"] in self.catalogue.installed
        btn = tk.Button(
            parent, text="Installed" if installed else "Install",
            font=(FONT, 9, "bold"), relief="flat", padx=16, pady=5,
            cursor="hand2",
            bg="#e7efe9" if installed else ACCENT,
            fg=ACCENT_DARK if installed else "white",
            activebackground="#d8e6dc" if installed else ACCENT_DARK,
            activeforeground=ACCENT_DARK if installed else "white",
            command=lambda p=pkg: self.show_detail(p) if
            p["name"] in self.catalogue.installed else self.install(p))
        return btn

    # ------------------------------------------------------------ detail
    def show_detail(self, pkg):
        self._clear_content()
        back = tk.Label(self.content, text="<  Back", bg=BG,
                        fg=ACCENT_DARK, font=(FONT, 10, "bold"),
                        cursor="hand2")
        back.pack(anchor="w", padx=28, pady=(18, 8))
        back.bind("<Button-1>",
                  lambda e: self.show_category(self.current_category))

        head = tk.Frame(self.content, bg=SURFACE,
                        highlightbackground=BORDER, highlightthickness=1)
        head.pack(fill="x", padx=28, pady=4)
        inner = tk.Frame(head, bg=SURFACE)
        inner.pack(fill="x", padx=22, pady=20)
        self._icon_tile(inner, pkg["name"], size=84).pack(side="left")
        texts = tk.Frame(inner, bg=SURFACE)
        texts.pack(side="left", fill="x", expand=True, padx=(18, 0))
        tk.Label(texts, text=pretty_name(pkg["name"]), bg=SURFACE, fg=INK,
                 font=(FONT, 20, "bold"), anchor="w").pack(fill="x")
        tk.Label(texts, text=pkg.get("desc", ""), bg=SURFACE, fg=MUTED,
                 font=F_BODY, anchor="w", wraplength=560,
                 justify="left").pack(fill="x", pady=(2, 6))
        facts = []
        if pkg.get("version"):
            facts.append(f"Version {pkg['version']}")
        size = human_size(pkg.get("installed_size") or pkg.get("size"))
        if size:
            facts.append(f"Package size {size}")
        if pkg.get("section"):
            facts.append(f"Category {pkg['section']}")
        facts.append(f"Package {pkg['name']}")
        tk.Label(texts, text="   ·   ".join(facts), bg=SURFACE, fg=MUTED,
                 font=F_SMALL, anchor="w").pack(fill="x")

        actions = tk.Frame(inner, bg=SURFACE)
        actions.pack(side="right")
        installed = pkg["name"] in self.catalogue.installed
        if installed:
            tk.Label(actions, text="Installed", bg="#e7efe9",
                     fg=ACCENT_DARK, font=(FONT, 10, "bold"),
                     padx=18, pady=7).pack(fill="x", pady=(0, 8))
            tk.Button(actions, text="Remove", font=F_BODY, relief="flat",
                      bg=SURFACE, fg=DANGER, padx=18, pady=6,
                      cursor="hand2", highlightbackground=BORDER,
                      highlightthickness=1,
                      command=lambda: self.remove(pkg)).pack(fill="x")
        else:
            tk.Button(actions, text="Install", font=(FONT, 11, "bold"),
                      relief="flat", bg=ACCENT, fg="white", padx=30,
                      pady=9, cursor="hand2",
                      activebackground=ACCENT_DARK,
                      activeforeground="white",
                      command=lambda: self.install(pkg)).pack(fill="x")

        self._section_title("About this app")
        about = tk.Label(self.content, text=pkg.get("long") or
                         pkg.get("desc", ""), bg=BG, fg="#33423b",
                         font=F_BODY, justify="left", wraplength=860,
                         anchor="w")
        about.pack(fill="x", padx=28)
        if len(pkg.get("long", "")) < 120:
            threading.Thread(target=self._fetch_long_desc,
                             args=(pkg, about), daemon=True).start()
        if pkg.get("homepage"):
            link = tk.Label(self.content, text=pkg["homepage"], bg=BG,
                            fg=ACCENT_DARK, font=F_SMALL, cursor="hand2")
            link.pack(anchor="w", padx=28, pady=(10, 24))
            link.bind("<Button-1>", lambda e, u=pkg["homepage"]:
                      self._open_url(u))

    def _fetch_long_desc(self, pkg, label):
        try:
            out = subprocess.run(["apt-cache", "show", pkg["name"]],
                                 capture_output=True, text=True,
                                 timeout=20).stdout
            lines, capture = [], False
            for line in out.splitlines():
                if line.startswith("Description"):
                    capture = True
                    continue
                if capture:
                    if line[:1] in (" ", "\t"):
                        text = line.strip()
                        lines.append("" if text == "." else text)
                    else:
                        break
            long_desc = " ".join(x for x in lines if x).strip()
            if long_desc:
                pkg["long"] = long_desc[:1500]
                self.after(0, lambda: label.winfo_exists() and
                           label.configure(text=pkg["long"]))
        except Exception:
            pass

    def _show_porag(self):
        self._clear_content()
        self._section_title("Porag Apps",
                            "Apps and games made by Porag. "
                            "Tap one to open it on porag.me.")
        grid = tk.Frame(self.content, bg=BG)
        grid.pack(fill="x", padx=22, pady=4)
        for col in range(3):
            grid.columnconfigure(col, weight=1, uniform="cards")
        for i, (name, desc, url) in enumerate(PORAG_APPS):
            card = tk.Frame(grid, bg=SURFACE, highlightbackground=BORDER,
                            highlightthickness=1, cursor="hand2")
            card.grid(row=i // 3, column=i % 3, sticky="nsew",
                      padx=6, pady=6)
            top = tk.Frame(card, bg=SURFACE)
            top.pack(fill="x", padx=14, pady=(14, 0))
            self._icon_tile(top, name).pack(side="left")
            tk.Label(top, text=name, bg=SURFACE, fg=INK, font=F_CARD,
                     anchor="w", wraplength=190, justify="left"
                     ).pack(side="left", fill="x", expand=True, padx=(12, 0))
            tk.Label(card, text=desc, bg=SURFACE, fg="#44554d",
                     font=F_SMALL, anchor="nw", justify="left",
                     wraplength=250, height=2
                     ).pack(fill="x", padx=14, pady=(8, 4))
            tk.Label(card, text="Open on porag.me", bg=SURFACE,
                     fg=ACCENT_DARK, font=(FONT, 9, "bold")
                     ).pack(anchor="e", padx=14, pady=(0, 12))
            for w in (card, top):
                w.bind("<Button-1>", lambda e, u=url: self._open_url(u))

    def _open_url(self, url):
        opener = shutil.which("xdg-open")
        if opener:
            subprocess.Popen([opener, url],
                             stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)

    # ------------------------------------------------------------ search
    def _on_search_key(self, _e):
        if self.search_after:
            self.after_cancel(self.search_after)
        self.search_after = self.after(280, self._do_search)

    def _do_search(self):
        query = self.search_var.get()
        if not query.strip():
            self.show_category(self.current_category)
            return
        if not self.catalogue.ready:
            return
        results = self.catalogue.search(query)
        self._mark_sidebar(self.current_category)
        self._clear_content()
        self.current_items = results
        self.show_count = 48
        self._section_title(f'Results for "{query.strip()}"',
                            f"{len(results)} apps found" if results
                            else "No apps found. Try another name.")
        self._card_grid(results[:self.show_count])

    # ------------------------------------------------------- install/remove
    def install(self, pkg):
        self._run_apt("install", pkg)

    def remove(self, pkg):
        if messagebox.askyesno(
                APP_NAME,
                f"Remove {pretty_name(pkg['name'])} from this computer?"):
            self._run_apt("remove", pkg)

    @staticmethod
    def apt_command(action, pkg_name):
        """The exact privileged command used for install/remove."""
        return ["pkexec", "apt-get", action, "-y", pkg_name]

    @staticmethod
    def upgrade_command():
        """The exact privileged command used for Update All."""
        return ["pkexec", "apt-get", "upgrade", "-y"]

    def update_all(self):
        if not self.updates:
            return
        self._run_privileged(
            "Updating all packages", self.upgrade_command(),
            "All packages are updated.",
            manual_hint="sudo apt upgrade",
            on_finish=lambda ok: self._refresh_updates())

    def _run_apt(self, action, pkg):
        verb = "Installing" if action == "install" else "Removing"
        self._run_privileged(
            f"{verb} {pretty_name(pkg['name'])}",
            self.apt_command(action, pkg["name"]),
            f"{pretty_name(pkg['name'])} is "
            f"{'installed' if action == 'install' else 'removed'}.",
            manual_hint=f"sudo apt install {pkg['name']}",
            on_finish=lambda ok: self.show_detail(pkg) if ok else None)

    def _run_privileged(self, title, cmd, done_text, manual_hint,
                        on_finish=None):
        """Run one pkexec command with a live log dialog.

        The system asks for the administrator password; this app never
        sees or stores it.
        """
        if self.busy:
            messagebox.showinfo(APP_NAME,
                                "Another task is already running.")
            return
        if not shutil.which("pkexec"):
            messagebox.showerror(
                APP_NAME,
                "pkexec was not found, so the store cannot ask for the "
                "administrator password.\n\nYou can do it manually:\n"
                f"{manual_hint}")
            return
        self.busy = True
        if self.current_category == "Updates":
            self._show_updates()   # disables the Update All button
        dlg = tk.Toplevel(self)
        dlg.title(title)
        dlg.geometry("640x420")
        dlg.configure(bg=SURFACE)
        dlg.transient(self)
        tk.Label(dlg, text=title,
                 bg=SURFACE, fg=INK, font=F_H2).pack(anchor="w",
                                                      padx=20, pady=(16, 2))
        tk.Label(dlg, text="Your system will ask for the administrator "
                           "password.", bg=SURFACE, fg=MUTED,
                 font=F_SMALL).pack(anchor="w", padx=20)
        log = tk.Text(dlg, bg="#12211c", fg="#cfe8dc", font=(FONT, 9),
                      relief="flat", wrap="word")
        log.pack(fill="both", expand=True, padx=20, pady=14)
        close_btn = tk.Button(dlg, text="Working...", state="disabled",
                              font=F_BODY, relief="flat", bg=ACCENT,
                              fg="white", padx=22, pady=7,
                              command=dlg.destroy)
        close_btn.pack(pady=(0, 16))

        def write(text):
            log.insert("end", text)
            log.see("end")

        def worker():
            env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
            try:
                proc = subprocess.Popen(
                    cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                    text=True, errors="replace", env=env)
                for line in proc.stdout:
                    self.after(0, write, line)
                code = proc.wait()
            except Exception as exc:
                code = -1
                self.after(0, write, f"\nError: {exc}\n")
            self.after(0, finish, code)

        def finish(code):
            self.busy = False
            self.catalogue._load_installed()
            ok = code == 0
            write("\nDone. " + (done_text if ok else
                                "Something went wrong. "
                                "Check the messages above."))
            close_btn.configure(text="Close", state="normal")
            if on_finish:
                on_finish(ok)
            elif self.current_category == "Updates":
                self._show_updates()

        threading.Thread(target=worker, daemon=True).start()


def main():
    app = StoreApp()
    # Hidden hooks used only for automated screenshot tests.
    if "--demo-search" in sys.argv:
        q = sys.argv[sys.argv.index("--demo-search") + 1]
        def go():
            app.search_var.set(q)
            app._do_search()
        app.on_ready_hook = lambda: app.after(600, go)
    elif "--demo-updates" in sys.argv:
        app.on_ready_hook = lambda: app.after(
            600, lambda: app.show_category("Updates"))
    elif "--demo-detail" in sys.argv:
        name = sys.argv[sys.argv.index("--demo-detail") + 1]
        def go():
            pkg = app.catalogue.packages.get(name)
            if pkg:
                app.show_detail(pkg)
        app.on_ready_hook = lambda: app.after(600, go)
    app.mainloop()


if __name__ == "__main__":
    main()
