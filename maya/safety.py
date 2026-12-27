"""Confirmation gate and boundary helpers.

The model cannot approve its own action. Approval needs something only the human
can produce: a spoken "yes" heard AFTER Maya asked, or /yes typed in the console.
"""
from __future__ import annotations

import re
import secrets
import time
import unicodedata
from dataclasses import dataclass
from typing import Any

ALLOW, CONFIRM, DENY = "allow", "confirm", "deny"
STRICTNESS = {ALLOW: 0, CONFIRM: 1, DENY: 2}

_YES = {"yes", "yeah", "yep", "yup", "sure", "ok", "okay", "haan", "han", "haa", "hanji", "confirm", "confirmed",
        "proceed", "bilkul", "हाँ", "हां", "बिल्कुल", "ओके", "यस"}
_YES_PHRASES = ("go ahead", "do it", "kar do", "kardo", "kar de", "karde", "chala do", "theek hai", "thik hai",
                "कर दो", "कर दे", "चला दो", "ठीक है")
# Words that may accompany a yes. ANY other word means it is not an approval.
_FILLER = {"please", "ji", "maya", "karo", "kar", "do", "de", "dijiye", "it", "go", "ahead", "chala", "theek",
           "thik", "hai", "kardo", "karde", "जी", "करो", "कर", "दो", "दे", "चला", "ठीक", "है"}
_NO = {"no", "nope", "nah", "nahi", "nahin", "mat", "cancel", "stop", "dont", "don't", "not", "ruko", "rehne",
       "नहीं", "नही", "मत", "रुको", "रहने", "ना", "नो"}


def _words(text: str) -> list[str]:
    text = unicodedata.normalize("NFC", text.lower().replace("’", "'"))
    return [w for w in re.split(r"[^\w'\u0900-\u097F]+", text) if w]


def verdict(text: str) -> str | None:
    """'yes', 'no' or None. A yes must be a short reply made of approval words only."""
    words = _words(text)
    if not words or len(words) > 8:
        return None
    if _NO & set(words):
        return "no"
    joined = f" {' '.join(words)} "
    approves = bool(_YES & set(words)) or any(f" {p} " in joined for p in _YES_PHRASES)
    if approves and len(words) <= 5 and set(words) <= _YES | _FILLER:
        return "yes"
    return None


@dataclass
class Pending:
    id: str
    tool: str
    args: dict[str, Any]
    summary: str
    created: float
    heard: str = ""
    decision: str | None = None
    asked: bool = False   # Maya has spoken since the request
    armed: bool = False   # ...and finished, so what comes next is a reply
    code: str = ""        # shown only on the console, never given to the model
    window: str = ""      # focused window when the question was asked


class ConfirmationGate:
    """Holds at most ONE pending action, so a single 'yes' can never approve two."""

    TTL = 90.0

    def __init__(self, clock=time.monotonic) -> None:
        self._clock = clock
        self._pending: Pending | None = None

    @property
    def pending(self) -> Pending | None:
        if self._pending and self._clock() - self._pending.created > self.TTL:
            self._pending = None
        return self._pending

    def request(self, tool: str, args: dict[str, Any], summary: str, window: str = "") -> Pending | None:
        """None while another action is waiting, so a question can't be swapped under the user."""
        if self.pending:
            return None
        self._pending = Pending(secrets.token_hex(3), tool, dict(args), summary, self._clock(),
                                code=str(1000 + secrets.randbelow(9000)), window=window)
        return self._pending

    def hear(self, fragment: str) -> None:
        """Feed live transcription of the USER's speech (arrives in fragments)."""
        p = self.pending
        # Transcripts can arrive late: the user's original "... kar do" must not count as approval.
        if p and p.armed and p.decision is None:
            p.heard += fragment

    def maya_spoke(self) -> None:
        if self.pending:
            self.pending.asked = True

    def end_utterance(self) -> None:
        """Maya finished a turn. Replies count only after she has asked."""
        p = self.pending
        if not p:
            return
        if p.asked and not p.armed:
            p.armed = True
        elif p.armed and verdict(p.heard) is None:
            p.heard = ""

    def decide(self, yes: bool) -> bool:
        """Typed /yes or /no."""
        p = self.pending
        if not p:
            return False
        p.decision = "yes" if yes else "no"
        return True

    def consume(self, confirmation_id: str) -> tuple[Pending | None, str]:
        p = self.pending
        if not p or p.id != confirmation_id:
            return None, "No such pending action (it may have expired). Call the original tool again."
        answer = p.decision or verdict(p.heard)
        if answer == "no":
            self._pending = None
            return None, "The user said no. Action cancelled."
        if answer != "yes":
            p.heard = ""
            return None, "I have not heard a clear yes from the user yet. Ask them, then wait for their reply."
        self._pending = None
        return p, ""


_KEY_ALIASES = {"control": "ctrl", "del": "delete", "escape": "esc", "return": "enter", "windows": "win",
                "cmd": "win", "super": "win", "meta": "win", "option": "alt", "pgup": "page_up", "pgdn": "page_down"}
_MODIFIERS = ["ctrl", "alt", "shift", "win"]


def normalize_key(key: str) -> str:
    k = str(key).lower().strip()
    return _KEY_ALIASES.get(k, k)


def canonical_hotkey(keys) -> str:
    """['Delete','Alt','Control'] and 'ctrl+alt+del' both become 'ctrl+alt+delete'."""
    if isinstance(keys, str):
        keys = keys.split("+")
    parts = {normalize_key(k) for k in keys if str(k).strip()}
    mods = [m for m in _MODIFIERS if m in parts]
    return "+".join(mods + sorted(parts - set(_MODIFIERS)))
