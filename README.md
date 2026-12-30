# Porag Store

A native Linux app store with the full apt catalogue — search tens of thousands of real Linux apps and install them with one click.

![Porag Store home](screenshots/home.png)

## Features

- **Huge real catalogue** — reads your system's apt repositories (90,000+ packages on a typical Ubuntu/Zorin install), loaded in the background and cached so the app stays fast.
- **Popular apps** — VLC, Firefox, LibreOffice, GIMP, OBS, Blender and more, shown only when they exist in your repos.
- **Categories** — Games, Internet, Office, Graphics, Audio & Video, Development, Education, Utilities, System.
- **Live search** with smart ranking.
- **One-click install / remove** through the system password prompt (pkexec). The app never sees or stores your password.
- **Installed detection** — see what is already on your PC.
- **Porag Apps section** — all Porag apps and games in one place.
- Native desktop app (Python + Tkinter), English UI, light enough for older PCs.

## Install

Download the `.deb` from the [latest release](https://github.com/poragme/porag-store/releases/latest), then double-click it, or run:

```sh
sudo apt install ./porag-store_1.0.0_amd64.deb
```

Then open **Porag Store** from your app menu. Works on Ubuntu, Zorin OS and other Debian-based Linux (amd64).

## Screenshots

![Search](screenshots/search.png)
![App detail](screenshots/detail.png)

## Source

The whole app is one Python file: [`src/porag_store.py`](src/porag_store.py). Run it with `python3 src/porag_store.py` (needs `python3-tk`, `apt`, `pkexec`).

Made by [Porag Apps](https://porag.me) in Bangladesh. Free and open source.
