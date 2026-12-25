"""Artifacts (HTML, React, SVG, Markdown) and running Python."""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
import time
from pathlib import Path

from ..registry import B, I, S, Tool
from ..safety import CONFIRM, DENY

FILES = {"html": "index.html", "react": "artifact.jsx", "svg": "diagram.svg", "markdown": "README.md",
         "python": "script.py"}
ID_RE = re.compile(r"^(art|run)_[\w-]+$")


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{threading.get_ident()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


class Store:
    """Same folder layout as the old Maya, so existing artifacts still show up."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.lock = threading.Lock()

    def folder(self, artifact_id: str) -> Path | None:
        if not ID_RE.match(artifact_id or ""):
            return None
        base = self.root / "sandbox" if artifact_id.startswith("run_") else self.root
        path = base / artifact_id
        return path if path.is_dir() else None

    def save(self, artifact_id: str, title: str, kind: str, code: str, **extra) -> Path:
        base = self.root / "sandbox" if kind == "python" else self.root
        folder = base / artifact_id
        meta = {"id": artifact_id, "title": title, "kind": kind, "file": FILES[kind], "updated_at": time.time(), **extra}
        _write(folder / FILES[kind], code)
        _write(folder / "meta.json", json.dumps(meta, indent=2, ensure_ascii=False))
        with self.lock:
            index = [e for e in _read_json(self.root / "index.json", []) if e.get("id") != artifact_id]
            _write(self.root / "index.json", json.dumps([meta, *index][:300], indent=2, ensure_ascii=False))
        return folder

    def list(self, limit: int = 15) -> dict:
        items = _read_json(self.root / "index.json", [])[: max(1, min(limit, 200))]
        return {"count": len(items), "artifacts": items}

    def read(self, artifact_id: str) -> dict:
        folder = self.folder(artifact_id)
        if not folder:
            return {"error": f"Artifact '{artifact_id}' not found."}
        meta = _read_json(folder / "meta.json", {})
        for name in [meta.get("file"), *FILES.values()]:
            if name in FILES.values() and (folder / name).is_file():
                return {"id": artifact_id, "title": meta.get("title", artifact_id), "kind": meta.get("kind", "html"),
                        "code": (folder / name).read_text(encoding="utf-8", errors="replace")[:200000]}
        return {"error": "Artifact has no code file."}

    def latest(self) -> dict:
        return _read_json(self.root / "latest.json", {})


def run_python(store: Store, code: str, timeout: int = 8) -> dict:
    """NOT a security sandbox: the code has the same rights as you. That is why it always asks first."""
    run_id = f"run_{int(time.time() * 1000)}"
    folder = store.save(run_id, f"Python run {run_id[-6:]}", "python", code)
    env = {k: v for k, v in os.environ.items()
           if k.upper() in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE", "LANG", "PATHEXT", "COMSPEC")}
    env.update(PYTHONIOENCODING="utf-8", PYTHONDONTWRITEBYTECODE="1")
    seconds = max(1, min(timeout, 30))
    try:
        proc = subprocess.run([sys.executable, "-I", "script.py"], cwd=folder, env=env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=seconds, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired:
        return {"error": f"Stopped after {seconds}s.", "run_id": run_id}
    files = [p.name for p in folder.iterdir() if p.is_file() and p.name not in ("script.py", "meta.json")]
    return {"run_id": run_id, "exit_code": proc.returncode, "stdout": proc.stdout[:6000],
            "stderr": proc.stderr[:3000], "generated_files": files[:30]}


def build(store: Store, studio, opener) -> list[Tool]:
    def render_artifact(title: str, kind: str, code: str, open_browser: bool = True):
        kind = kind.strip().lower()
        if kind not in ("html", "react", "svg", "markdown"):
            return {"error": "kind must be html, react, svg or markdown"}
        slug = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:32] or "artifact"
        artifact_id = f"art_{int(time.time() * 1000)}_{slug}"
        store.save(artifact_id, title, kind, code)
        payload = {"id": artifact_id, "title": title, "kind": kind, "code": code}
        _write(store.root / "latest.json", json.dumps(payload, ensure_ascii=False))
        return {"status": "rendered", "id": artifact_id, "url": studio.publish(payload, open_browser)}

    def open_folder(target: str = "latest"):
        if target in ("", "store", "root"):
            folder = store.root
        elif target == "sandbox":
            folder = store.root / "sandbox"
        else:
            folder = store.folder(store.latest().get("id", "") if target == "latest" else target)
        if not folder or not folder.is_dir():
            return {"error": "No such artifact folder."}
        opener(str(folder))
        return {"status": f"Opened {folder.name}"}

    return [
        Tool("render_artifact", "Show a live HTML, React, SVG or Markdown page and save it.", render_artifact,
             {"title": S(), "kind": S("html, react, svg, markdown"), "code": S(), "open_browser": B()},
             ("title", "kind", "code")),
        Tool("run_artifact_code", "Run Python code on this computer. The user is asked first.",
             lambda code, timeout=8: run_python(store, code, timeout), {"code": S(), "timeout": I("seconds, max 30")},
             ("code",), risk=lambda a: (DENY, "Code is too long to review. Keep it under 6000 characters.") if len(a["code"]) > 6000
             else (CONFIRM, "Run this Python code on your computer"), background=True),
        Tool("list_artifacts", "List saved artifacts.", store.list, {"limit": I()}, planner=True),
        Tool("read_artifact", "Read a saved artifact's code.", store.read, {"artifact_id": S()}, ("artifact_id",),
             planner=True, reads_outside=True),
        Tool("open_artifact_folder", "Open an artifact folder ('latest', 'sandbox' or an id).", open_folder,
             {"target": S()}),
    ]
