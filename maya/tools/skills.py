"""Skills: folders with a SKILL.md, loaded only when needed."""
from __future__ import annotations

import re
from pathlib import Path

from ..registry import S, Tool

_FRONT = re.compile(r"^---\s*\n(.*?)\n---\s*\n(.*)$", re.DOTALL)


class Skills:
    def __init__(self, root: Path) -> None:
        self.root = root

    def catalog(self) -> dict[str, dict]:
        found = {}
        for md in sorted(self.root.glob("*/SKILL.md")):
            raw = md.read_text(encoding="utf-8-sig", errors="replace").replace("\r\n", "\n")
            m = _FRONT.match(raw)
            meta = {}
            if m:
                for line in m.group(1).splitlines():
                    k, sep, v = line.partition(":")
                    if sep:
                        meta[k.strip().lower()] = v.strip().strip("\"'")
            body = (m.group(2) if m else raw).strip()
            name = (meta.get("name") or md.parent.name).lower()
            desc = meta.get("description", "")
            if desc in ("", ">", "|", ">-", "|-"):
                desc = next((ln.strip("# ").strip() for ln in body.splitlines() if ln.strip()), "")
            found[name] = {"description": desc[:200], "body": body, "dir": md.parent}
        return found

    def index(self) -> str:
        cat = self.catalog()
        return "SKILLS (load_skill when one fits):\n" + "\n".join(
            f"- {n}: {s['description']}" for n, s in cat.items()) if cat else ""

    def search(self, query: str):
        terms = [t for t in re.split(r"\W+", query.lower()) if t]
        scored = sorted(((sum(5 * (t in n) + 2 * (t in s["description"].lower()) for t in terms), n, s["description"])
                         for n, s in self.catalog().items()), key=lambda x: (-x[0], x[1]))
        return {"skills": [{"name": n, "description": d} for score, n, d in scored if score][:5]}

    def load(self, name: str):
        cat = self.catalog()
        s = cat.get(name.strip().lower())
        if not s:
            return {"error": f"Skill '{name}' not found.", "available": sorted(cat)}
        files = sorted(p.relative_to(s["dir"]).as_posix() for p in s["dir"].rglob("*")
                       if p.is_file() and p.name != "SKILL.md")
        return {"instructions": s["body"][:20000], "resources": files[:100]}

    def read_file(self, name: str, path: str):
        s = self.catalog().get(name.strip().lower())
        if not s:
            return {"error": "Skill not found."}
        target = (s["dir"] / path).resolve()
        if not target.is_relative_to(s["dir"].resolve()) or not target.is_file():
            return {"error": "No such file in that skill."}
        return {"content": target.read_text(encoding="utf-8", errors="replace")[:20000]}


def build(skills: Skills) -> list[Tool]:
    return [
        Tool("search_skills", "Find a skill by keywords.", skills.search, {"query": S()}, ("query",), planner=True),
        Tool("load_skill", "Load a skill's instructions.", skills.load, {"name": S()}, ("name",), planner=True),
        Tool("read_skill_file", "Read a resource file that belongs to a skill.", skills.read_file,
             {"name": S(), "path": S()}, ("name", "path"), planner=True, reads_outside=True),
    ]
