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
VERSION = "1.0.0"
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


# ------------------------------------------------------------------- UI
class StoreApp(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(APP_NAME)
        self.geometry("1180x760")
        self.minsize(900, 560)
        self.configure(bg=BG)
        self.catalogue = Catalogue()
        self.current_category = "Home"
        self.current_items = []
        self.show_count = 48
        self.search_after = None
        self.busy = False
        self._build_layout()
        self._show_loading()
        threading.Thread(target=self._load_bg, daemon=True).start()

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
        self.side_buttons = {}
        for name, _ in CATEGORIES:
            btn = tk.Label(sidebar, text=name, bg=SIDEBAR, fg="#e8f2ee",
                           font=F_SIDE, anchor="w", padx=18, pady=7,
                           cursor="hand2")
            btn.pack(fill="x")
            btn.bind("<Button-1>", lambda e, n=name: self.show_category(n))
            btn.bind("<Enter>", lambda e, b=btn, n=name:
                     b.configure(bg=SIDEBAR_HOVER)
                     if self.current_category != n else None)
            btn.bind("<Leave>", lambda e, b=btn, n=name:
                     b.configure(bg=SIDEBAR_ACTIVE
                                 if self.current_category == n else SIDEBAR))
            self.side_buttons[name] = btn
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

    def _icon_tile(self, parent, pkg, size=52, bg=SURFACE):
        c = tk.Canvas(parent, width=size, height=size, bg=bg,
                      highlightthickness=0)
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
    def _mark_sidebar(self, name):
        self.current_category = name
        for n, btn in self.side_buttons.items():
            btn.configure(bg=SIDEBAR_ACTIVE if n == name else SIDEBAR,
                          font=F_SIDE_B if n == name else F_SIDE)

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
        for w in (card, top, texts):
            w.bind("<Button-1>", lambda e, p=pkg: self.show_detail(p))
        return card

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

    def _run_apt(self, action, pkg):
        if self.busy:
            messagebox.showinfo(APP_NAME,
                                "Another install is already running.")
            return
        if not shutil.which("pkexec"):
            messagebox.showerror(
                APP_NAME,
                "pkexec was not found, so the store cannot ask for the "
                "administrator password.\n\nYou can install manually:\n"
                f"sudo apt install {pkg['name']}")
            return
        self.busy = True
        verb = "Installing" if action == "install" else "Removing"
        dlg = tk.Toplevel(self)
        dlg.title(f"{verb} {pretty_name(pkg['name'])}")
        dlg.geometry("640x420")
        dlg.configure(bg=SURFACE)
        dlg.transient(self)
        tk.Label(dlg, text=f"{verb} {pretty_name(pkg['name'])}",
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
            cmd = self.apt_command(action, pkg["name"])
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
            write("\nDone. " + (
                f"{pretty_name(pkg['name'])} is "
                f"{'installed' if action == 'install' else 'removed'}."
                if ok else
                "Something went wrong. Check the messages above."))
            close_btn.configure(text="Close", state="normal")
            if ok:
                self.show_detail(pkg)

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
