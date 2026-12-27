"""One place where every tool is declared, validated, guarded and run.

Voice, the think_deep planner and confirmations all go through `execute`,
so no path can skip the safety rules.
"""
from __future__ import annotations

import asyncio
import inspect
import json
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from .safety import ALLOW, CONFIRM, DENY, STRICTNESS, ConfirmationGate

Verdict = tuple[str, str]
_TYPES = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "array": list, "object": dict}


@dataclass
class Tool:
    name: str
    description: str
    handler: Callable[..., Any]
    params: dict[str, dict]
    required: tuple[str, ...] = ()
    risk: Callable[[dict], Verdict] | None = None
    background: bool = False   # slow: may run while Maya keeps talking
    planner: bool = False      # read-only enough for the think_deep loop
    hands: bool = False        # touches the screen; frozen while an approval is waiting
    reads_outside: bool = False  # returns text someone else may have written
    persists: bool = False     # writes something that shapes future sessions
    window: Callable[[], str] | None = None  # acts on the focused window: check it again after a yes


def S(desc: str = "") -> dict:
    return {"type": "string", "description": desc}


def I(desc: str = "") -> dict:
    return {"type": "integer", "description": desc}


def N(desc: str = "") -> dict:
    return {"type": "number", "description": desc}


def B(desc: str = "") -> dict:
    return {"type": "boolean", "description": desc}


def A(desc: str = "", items: str = "string") -> dict:
    return {"type": "array", "description": desc, "items": {"type": items}}


class ToolRegistry:
    def __init__(self, gate: ConfirmationGate, log_path: Path | None = None) -> None:
        self.gate = gate
        self.tools: dict[str, Tool] = {}
        self.log_path = log_path
        self.notify: Callable[[str], None] = print
        self.focus_wait = 10.0  # seconds to click back into the target window after a yes
        self.unknown_wait = 5.0
        self._act_lock = asyncio.Lock()
        self._outside_read_at = float("-inf")
        self.add(Tool("confirm_action",
                      "Run an action that returned needs_confirmation. Call ONLY after the user has said yes.",
                      self._unused, {"confirmation_id": S()}, ("confirmation_id",)))

    async def _unused(self, **_):
        raise RuntimeError("handled by execute")

    def add(self, *tools: Tool) -> None:
        for t in tools:
            if t.name in self.tools:
                raise ValueError(f"duplicate tool name: {t.name}")
            self.tools[t.name] = t

    def _clean_args(self, tool: Tool, args: dict) -> tuple[dict, str]:
        clean = {}
        for key, value in (args or {}).items():
            spec = tool.params.get(key)
            if spec is None or value is None:
                continue
            want = spec["type"]
            if want == "integer" and isinstance(value, float) and value.is_integer():
                value = int(value)
            if not isinstance(value, _TYPES[want]) or (want in ("integer", "number") and isinstance(value, bool)):
                return {}, f"'{key}' must be of type {want}"
            clean[key] = value
        missing = [k for k in tool.required if k not in clean]
        return clean, f"missing argument(s): {', '.join(missing)}" if missing else ""

    def _log(self, name: str, args: dict, outcome: str) -> None:
        if not self.log_path:
            return
        # Never write typed text or code into the log.
        safe = {k: (f"<{len(str(v))} chars>" if k in ("text", "code", "fact_value", "summary", "topic", "steps", "notes", "query", "problem", "context") else v) for k, v in args.items()}
        try:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as fh:
                fh.write(f"{datetime.now().isoformat(timespec='seconds')} {name} "
                         f"{json.dumps(safe, ensure_ascii=False, default=str)[:300]} -> {outcome}\n")
        except OSError:
            pass

    async def execute(self, name: str, args: dict | None, *, planner: bool = False) -> dict:
        tool = self.tools.get(name)
        if not tool:
            return {"error": f"Unknown tool '{name}'"}
        if planner and not tool.planner:
            return {"error": f"'{name}' is not allowed inside planning. Finish and suggest it to the user."}
        clean, problem = self._clean_args(tool, args or {})
        if problem:
            return {"error": problem}
        if name == "confirm_action":
            pending, why = self.gate.consume(clean["confirmation_id"])
            if not pending:
                return {"error": why}
            return await self._run(self.tools[pending.tool], pending.args, approved=True,
                                   target=pending.window, typed=pending.decision == "yes")
        if tool.hands and self.gate.pending:
            return {"error": "An action is waiting for the user's yes or no. No screen or input control until then."}
        return await self._run(tool, clean, approved=False)

    async def _back_on_target(self, tool: Tool, target: str, typed: bool) -> bool:
        """Typing /yes leaves the console in front, so wait for the window the user approved."""
        if not target:  # window titles can't be read here
            if typed:
                self.notify(f"Click into the target window now. Running in {self.unknown_wait:g} seconds.")
                await asyncio.sleep(self.unknown_wait)
            return True
        if tool.window() == target:
            return True
        self.notify(printable(f"Click back into '{target}' to run the approved action."))
        end = time.monotonic() + self.focus_wait
        while time.monotonic() < end:
            await asyncio.sleep(0.2)
            if tool.window() == target:
                return True
        return False

    async def _run(self, tool: Tool, args: dict, approved: bool, target: str = "", typed: bool = False) -> dict:
        try:
            policy, reason = tool.risk(args) if tool.risk else (ALLOW, "")
            if tool.persists and policy == ALLOW and time.monotonic() - self._outside_read_at < 300:
                policy, reason = CONFIRM, f"Save to long-term memory after reading outside content: {json.dumps(args, ensure_ascii=False)[:300]}"
        except Exception as exc:  # a broken risk check must fail closed
            self._log(tool.name, args, f"risk-check-failed {exc}")
            return {"error": f"Safety check failed, action not run: {exc}"}
        if policy == DENY:
            self._log(tool.name, args, "blocked")
            return {"blocked": True, "reason": reason}
        if policy == CONFIRM and not approved:
            p = self.gate.request(tool.name, args, reason, tool.window() if tool.window else "")
            if not p:
                return {"error": "Another action is still waiting. Get the user's yes or no for that one first "
                                 "(call confirm_action either way)."}
            self._log(tool.name, args, "awaiting-confirmation")
            detail = args.get("code") or args.get("text") or ""
            self.notify(printable(f"\n[CONFIRM] {reason}" + (f"\n----\n{detail}\n----" if detail else "")
                                  + f"\n          Say 'haan / yes', or type  /yes {p.code}  or  /no"))
            return {"needs_confirmation": True, "confirmation_id": p.id, "what": reason,
                    "next": "Ask the user. After they say yes, call confirm_action with this confirmation_id."}
        try:
            if tool.background:
                result = await self._call(tool, args)
            else:  # keyboard, mouse and file actions happen one at a time
                async with self._act_lock:
                    if approved and tool.window and not await self._back_on_target(tool, target, typed):
                        result = {"error": f"Not run: '{target}' was not in front. Ask again if still wanted."}
                    else:
                        result = await self._call(tool, args)
        except Exception as exc:
            result = {"error": f"{tool.name} failed: {exc}"}
        if tool.reads_outside:
            self._outside_read_at = time.monotonic()
        if not isinstance(result, dict):
            result = {"status": result}
        self._log(tool.name, args, "error" if "error" in result else "ok")
        return result

    async def _call(self, tool: Tool, args: dict):
        if inspect.iscoroutinefunction(tool.handler):
            return await tool.handler(**args)
        return await asyncio.to_thread(tool.handler, **args)


def printable(text: str) -> str:
    """Stop control characters in model text from redrawing or hiding what the user reads."""
    return "".join(c if c.isprintable() or c in "\n\t" else repr(c)[1:-1] for c in text)


def stricter(a: Verdict, b: Verdict) -> Verdict:
    return a if STRICTNESS[a[0]] >= STRICTNESS[b[0]] else b
