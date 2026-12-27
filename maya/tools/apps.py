"""Apps, windows, files and folders."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from difflib import SequenceMatcher
from pathlib import Path

from ..registry import I, S, Tool
from ..safety import ALLOW, CONFIRM

SKIP_DIRS = {".git", ".venv", "venv", "node_modules", "__pycache__", ".next", "dist", "build", "$RECYCLE.BIN"}
MAX_ITEMS = 20000
# Only these open by voice. Everything else (programs, scripts, macro files, web pages) stays closed.
SAFE_TYPES = {".pdf", ".txt", ".md", ".csv", ".rtf", ".docx", ".xlsx", ".pptx", ".odt", ".ods", ".odp", ".epub",
              ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".heic", ".mp3", ".wav", ".m4a", ".flac", ".ogg",
              ".mp4", ".mkv", ".avi", ".mov", ".webm"}

_WIN = {"notepad": "notepad.exe", "calculator": "calc.exe", "paint": "mspaint.exe", "command prompt": "cmd.exe",
        "terminal": "wt.exe", "control panel": "control.exe", "settings": "ms-settings:",
        "chrome": r"%ProgramFiles%\Google\Chrome\Application\chrome.exe",
        "edge": r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe",
        "vlc": r"%ProgramFiles%\VideoLAN\VLC\vlc.exe",
        "vs code": r"%LocalAppData%\Programs\Microsoft VS Code\Code.exe",
        "postman": r"%LocalAppData%\Programs\Postman\Postman.exe",
        "whatsapp": r"shell:AppsFolder\5319275A.WhatsAppDesktop_cv1g1gvanyjgm!App"}


def similarity(query: str, name: str) -> float:
    q, n = query.lower().strip(), name.lower().strip()
    stem = Path(n).stem
    if not q or not n:
        return 0.0
    if q in (n, stem):
        return 1.0
    words = q.split()
    if len(q) >= 3 and all(w in n for w in words):
        return 0.80 + 0.19 * min(1.0, len(q) / len(stem or n))
    return SequenceMatcher(None, q, stem).ratio()


def best_match(query: str, items, key=lambda x: x, threshold: float = 0.72):
    scored = max(((similarity(query, key(i)), n, i) for n, i in enumerate(items)), default=None,
                 key=lambda t: (t[0], -t[1]))
    return scored[2] if scored and scored[0] >= threshold else None


class Apps:
    def __init__(self, roots: list[Path], project: Path, gw=None, launcher=None) -> None:
        self.roots, self.project, self._gw = roots, project, gw
        self.launch = launcher or self._launch
        self._index: list[tuple[str, str, bool]] = []
        self._indexed_at = 0.0

    @property
    def gw(self):
        if self._gw is None:
            try:
                import pygetwindow
                self._gw = pygetwindow
            except Exception:
                self._gw = False
        return self._gw

    @staticmethod
    def _launch(target: str) -> None:
        if os.name == "nt":
            os.startfile(os.path.expandvars(target))  # type: ignore[attr-defined]
        elif sys.platform == "darwin":
            subprocess.Popen(["open", target])
        else:
            subprocess.Popen(["xdg-open", target])

    def installed_apps(self) -> dict[str, str]:
        apps: dict[str, str] = {}
        if os.name == "nt":
            # Everything in the Start Menu, so it isn't limited to a fixed list
            for base in (os.getenv("ProgramData"), os.getenv("AppData")):
                if base:
                    for lnk in Path(base, "Microsoft", "Windows", "Start Menu", "Programs").rglob("*.lnk"):
                        if not any(w in lnk.stem.lower() for w in ("uninstall", "remove", "readme", "help")):
                            apps[lnk.stem.lower()] = str(lnk)
            apps.update(_WIN)
        elif sys.platform == "darwin":
            for base in ("/Applications", "/System/Applications"):
                for app in Path(base).glob("*.app"):
                    apps[app.stem.lower()] = str(app)
        else:
            for name, exe in {"chrome": "google-chrome", "firefox": "firefox", "vs code": "code", "vlc": "vlc",
                              "calculator": "gnome-calculator", "terminal": "gnome-terminal"}.items():
                if shutil.which(exe):
                    apps[name] = shutil.which(exe)
        return apps

    def open_app(self, app_name: str):
        apps = self.installed_apps()
        name = best_match(app_name, apps)
        if not name:
            return {"error": f"I couldn't find an installed app called '{app_name}'."}
        if sys.platform.startswith("linux"):
            subprocess.Popen([apps[name]])  # xdg-open would not run a program
        else:
            self.launch(apps[name])
        return {"status": f"Opened {name}"}

    def _scan(self, force: bool = False):
        if not force and self._index and time.monotonic() - self._indexed_at < 120:
            return self._index
        out: list[tuple[str, str, bool]] = []
        for base in self.roots:
            found: list[tuple[str, str, bool]] = []  # each folder gets its own limit
            for root, dirs, files in os.walk(base):
                dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
                found += [(d, os.path.join(root, d), True) for d in dirs]
                found += [(f, os.path.join(root, f), False) for f in files if not f.startswith(("~$", "."))]
                if len(found) >= MAX_ITEMS:
                    break
            out += found[:MAX_ITEMS]
        self._index, self._indexed_at = out, time.monotonic()
        return self._index

    def _find(self, query: str, folder: bool):
        for force in (False, True):
            items = [i for i in self._scan(force) if i[2] == folder]
            hit = best_match(query, items, key=lambda i: i[0])
            if hit:
                return hit
        return None

    def open_file(self, query: str):
        hit = self._find(query, folder=False)
        if not hit:
            return {"error": f"No file matching '{query}' in Desktop, Documents or Downloads."}
        # check the real target too, so a link with a harmless name can't hide a program
        if not {Path(hit[1]).suffix.lower(), Path(os.path.realpath(hit[1])).suffix.lower()} <= SAFE_TYPES:
            return {"blocked": True, "reason": f"'{hit[0]}' isn't a plain document or media file. Open it yourself if you trust it."}
        self.launch(hit[1])
        return {"status": f"Opened {hit[0]}", "path": hit[1]}

    def open_folder(self, query: str):
        hit = self._find(query, folder=True)
        if not hit or hit[0].lower().endswith(".app"):
            return {"error": f"No folder matching '{query}'."}
        self.launch(hit[1])
        return {"status": f"Opened folder {hit[0]}"}

    def create_folder(self, path: str):
        target = Path(os.path.expandvars(os.path.expanduser(path)))
        if not target.is_absolute():
            target = Path.home() / "Documents" / target
        target = target.resolve()
        if not any(target.is_relative_to(r.resolve()) for r in [*self.roots, self.project]):
            return {"error": "Folders can only be made inside Desktop, Documents, Downloads or the Maya folder."}
        target.mkdir(parents=True, exist_ok=True)
        self._indexed_at = 0.0
        return {"status": f"Created {target}"}

    def _windows(self, keyword: str = ""):
        if not self.gw:
            raise RuntimeError("Window control needs pygetwindow (Windows).")
        needle = keyword.lower().strip()
        return [w for w in self.gw.getAllWindows() if (w.title or "").strip() and needle in w.title.lower()]

    def list_windows(self, limit: int = 25):
        return {"windows": list(dict.fromkeys(w.title for w in self._windows()))[: max(1, min(limit, 100))]}

    def focus(self, title_keyword: str):
        for w in self._windows(title_keyword):
            try:
                if w.isMinimized:
                    w.restore()
                w.activate()
                return {"status": f"Focused {w.title}"}
            except Exception:
                continue
        return {"error": "Window not found."}

    def close(self, title_keyword: str):
        if len(title_keyword.strip()) < 3:
            return {"error": "Give at least 3 letters of the window title."}
        found = self._windows(title_keyword)
        if not found:
            return {"error": "Window not found."}
        if len(found) > 1:
            return {"error": "More than one window matches; be more specific.", "matches": [w.title for w in found]}
        found[0].close()
        return {"status": f"Closed {found[0].title}"}


def build(apps: Apps, memory) -> list[Tool]:
    def app_risk(args):
        name = best_match(args["app_name"], apps.installed_apps()) or args["app_name"]
        return memory.check_boundary("app", name)

    def close_risk(args):
        policy, reason = memory.check_boundary("app", args["title_keyword"])
        if policy != ALLOW:
            return policy, reason
        return CONFIRM, f"Close the window matching '{args['title_keyword']}' (unsaved work may be lost)"

    return [
        Tool("open_app", "Open an installed app by name.", apps.open_app, {"app_name": S()}, ("app_name",), risk=app_risk),
        Tool("open_file_by_name", "Find and open a document by name.", apps.open_file, {"query": S()}, ("query",)),
        Tool("open_folder_by_name", "Find and open a folder by name.", apps.open_folder, {"query": S()}, ("query",)),
        Tool("create_folder_tool", "Create a folder.", apps.create_folder, {"path": S()}, ("path",)),
        Tool("list_open_windows_tool", "List open window titles.", apps.list_windows, {"limit": I()}, planner=True),
        Tool("focus_window_tool", "Bring a window to the front.", apps.focus, {"title_keyword": S()}, ("title_keyword",), hands=True),
        Tool("close_window_tool", "Close one window.", apps.close, {"title_keyword": S()}, ("title_keyword",), risk=close_risk),
    ]
