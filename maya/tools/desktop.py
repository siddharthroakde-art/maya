"""Mouse and keyboard. Move the mouse into any screen corner to stop Maya (failsafe)."""
from __future__ import annotations

import asyncio
import platform
import re
import subprocess

from ..registry import A, I, S, Tool, stricter
from ..safety import ALLOW, CONFIRM, canonical_hotkey, normalize_key

SPECIAL_KEYS = {"enter", "space", "tab", "shift", "ctrl", "alt", "esc", "backspace", "delete", "up", "down",
                "left", "right", "caps_lock", "win", "home", "end", "page_up", "page_down",
                *(f"f{i}" for i in range(1, 13))}
TERMINAL_HINTS = ("command prompt", "cmd.exe", "powershell", "terminal", "windows terminal", "run", "bash", "konsole", "iterm")
SHELL_PROMPT = re.compile(r"[\w.-]+@[\w.-]+:")  # Linux terminals: "user@laptop: ~"
RISKY_HOTKEYS = {"alt+f4", "ctrl+w", "ctrl+q", "win+q", "win+r", "win+x", "shift+delete", "ctrl+shift+delete",
                 "ctrl+enter", "ctrl+shift+esc", "win+l"}
SAFE_PLAIN = {"ctrl+c", "ctrl+a", "ctrl+s", "ctrl+z", "ctrl+y", "ctrl+f", "ctrl+t", "ctrl+tab", "alt+tab",
              "ctrl+l", "ctrl+n", "win+d", "ctrl+shift+tab", "ctrl+shift+t"}


def active_window() -> str:
    try:
        system = platform.system()
        if system == "Windows":
            import ctypes
            hwnd = ctypes.windll.user32.GetForegroundWindow()
            buf = ctypes.create_unicode_buffer(ctypes.windll.user32.GetWindowTextLengthW(hwnd) + 1)
            ctypes.windll.user32.GetWindowTextW(hwnd, buf, len(buf))
            return buf.value
        if system == "Darwin":
            return subprocess.check_output(["osascript", "-e", 'tell application "System Events" to get name of '
                                            "first application process whose frontmost is true"], text=True, timeout=2).strip()
        return subprocess.check_output(["xdotool", "getactivewindow", "getwindowname"], text=True, timeout=2).strip()
    except Exception:
        return ""


# Here a click or Enter can send something.
CHAT_HINTS = ("whatsapp", "telegram", "discord", "slack", "teams", "instagram", "messenger", "gmail", "outlook",
              "mail", "messages", "signal", "snapchat")
# Only here is Enter allowed without asking. Anything unknown (Explorer, dialogs, Maya's console) asks.
ENTER_SAFE = ("notepad", "- word", "google chrome", "microsoft edge", "mozilla firefox", "brave")
ENTER_KEYS = {"enter", "ctrl+m", "ctrl+j"}


def in_chat(title: str) -> bool:
    return any(h in title.lower() for h in CHAT_HINTS)


def enter_is_risky(title: str) -> bool:
    return in_terminal(title) or in_chat(title) or not any(h in title.lower() for h in ENTER_SAFE)


def type_is_safe(title: str) -> bool:
    """Only known editors, browsers and chat apps take text without asking."""
    return not in_terminal(title) and any(h in title.lower() for h in (*ENTER_SAFE, *CHAT_HINTS, "textedit"))


def in_terminal(title: str) -> bool:
    """Unknown window counts as a terminal: better to ask than to run a command by accident."""
    t = title.lower().strip()
    if not t:
        return True
    return t in ("run", "search", "start") or bool(SHELL_PROMPT.search(t)) or any(h in t for h in TERMINAL_HINTS if h != "run")


class Desktop:
    """Thin wrapper over pyautogui/pynput. `gui` and `kb` are injectable for tests."""

    def __init__(self, gui=None, kb=None, window=active_window, clipboard=None) -> None:
        self._gui, self._kb, self.window, self._clip = gui, kb, window, clipboard

    @property
    def gui(self):
        if self._gui is None:
            import pyautogui
            pyautogui.FAILSAFE, pyautogui.PAUSE = True, 0.05
            self._gui = pyautogui
        return self._gui

    @property
    def clip(self):
        if self._clip is None:
            import pyperclip
            self._clip = pyperclip
        return self._clip

    def _guard(self) -> None:
        x, y = self.gui.position()
        w, h = self.gui.size()
        if (x in (0, w - 1)) and (y in (0, h - 1)):
            raise RuntimeError("Stopped: the mouse is in a screen corner (failsafe). Move it away to continue.")

    @staticmethod
    def _keyname(k: str) -> str:
        return {"page_up": "pageup", "page_down": "pagedown", "caps_lock": "capslock"}.get(k, k)

    def move(self, x=None, y=None, direction: str = "", distance: int = 100):
        self._guard()
        if x is None or y is None:
            d = max(1, min(distance, 2000))
            delta = {"left": (-d, 0), "right": (d, 0), "up": (0, -d), "down": (0, d)}.get(direction.lower())
            if not delta:
                return {"error": "Give x and y, or a direction (up/down/left/right)."}
            cx, cy = self.gui.position()
            x, y = cx + delta[0], cy + delta[1]
        self.gui.moveTo(int(x), int(y), duration=0.12)
        return {"status": f"Mouse at ({int(x)}, {int(y)})"}

    def click(self, button: str = "left", x=None, y=None):
        self._guard()
        kind = button.lower().replace("_click", "")
        if kind not in ("left", "right", "double"):
            return {"error": f"Invalid button '{button}'"}
        kwargs = {"button": "right" if kind == "right" else "left", "clicks": 2 if kind == "double" else 1,
                  "interval": 0.08}
        if x is not None and y is not None:
            kwargs.update(x=int(x), y=int(y))
        self.gui.click(**kwargs)
        return {"status": f"{kind} click done"}

    def scroll(self, direction: str, amount: int = 5):
        self._guard()
        if direction.lower() not in ("up", "down"):
            return {"error": "direction must be up or down"}
        step = max(1, min(amount, 50)) * (120 if platform.system() == "Windows" else 1)
        self.gui.scroll(step if direction.lower() == "up" else -step)
        return {"status": f"Scrolled {direction}"}

    async def type_text(self, text: str):
        def run():
            self._guard()
            if text.isascii():
                self.gui.write(text, interval=0.01)
                return
            # Hindi, emoji etc: paste, then give the clipboard back
            old = self.clip.paste()
            self.clip.copy(text)
            try:
                self.gui.hotkey("command" if platform.system() == "Darwin" else "ctrl", "v")
                self.gui.sleep(0.2)
            finally:
                self.clip.copy(old)
        await asyncio.to_thread(run)
        return {"status": f"Typed {len(text)} characters"}

    def press(self, key: str):
        self._guard()
        k = normalize_key(key)
        if k not in SPECIAL_KEYS and not (len(k) == 1 and k.isprintable()):
            return {"error": f"Invalid key '{key}'"}
        self.gui.press(self._keyname(k))
        return {"status": f"Pressed {k}"}

    def hotkey(self, keys: list):
        self._guard()
        parts = canonical_hotkey(keys).split("+")
        if not parts or any(p not in SPECIAL_KEYS and len(p) != 1 for p in parts):
            return {"error": f"Invalid hotkey {keys}"}
        self.gui.hotkey(*[self._keyname(p) for p in parts])
        return {"status": f"Pressed {'+'.join(parts)}"}

    def volume(self, action: str):
        key = {"up": "volumeup", "down": "volumedown", "mute": "volumemute"}.get(action.lower())
        if not key:
            return {"error": "action must be up, down or mute"}
        self.gui.press(key, presses=1 if action.lower() == "mute" else 4)
        return {"status": f"Volume {action}"}

    def swipe(self, direction: str, distance: int = 240):
        self._guard()
        w, h = self.gui.size()
        d = max(50, min(distance, min(w, h) // 3))
        dx, dy = {"up": (0, -d), "down": (0, d), "left": (-d, 0), "right": (d, 0)}.get(direction.lower(), (0, 0))
        if (dx, dy) == (0, 0):
            return {"error": "direction must be up, down, left or right"}
        self.gui.moveTo(w // 2 - dx // 2, h // 2 - dy // 2, duration=0.1)
        self.gui.dragRel(dx, dy, duration=0.4, button="left")
        return {"status": f"Swiped {direction}"}

    def observe(self):
        x, y = self.gui.position()
        w, h = self.gui.size()
        return {"active_window": self.window(), "cursor": [x, y], "screen": [w, h]}


def build(desktop: Desktop, memory) -> list[Tool]:
    def rule(scope, target):
        return memory.check_boundary(scope, target)

    def hotkey_risk(args):
        combo = canonical_hotkey(args["keys"])
        base = ALLOW, ""
        if combo in RISKY_HOTKEYS or (combo not in SAFE_PLAIN and "win" in combo.split("+")):
            base = CONFIRM, f"Press {combo}"
        parts = combo.split("+")
        pastes = combo.endswith("+v") or combo == "shift+insert"
        if (("enter" in parts or combo in ENTER_KEYS) and enter_is_risky(desktop.window())) or (pastes and in_terminal(desktop.window())):
            base = CONFIRM, f"Press {combo} in '{desktop.window() or 'unknown window'}'"
        return stricter(rule("hotkey", combo), base)

    def press_risk(args):
        key = normalize_key(args["key"])
        base = ALLOW, ""
        if key == "delete":
            base = CONFIRM, "Press Delete"
        elif (key == "enter" and enter_is_risky(desktop.window())) or (key == "space" and in_terminal(desktop.window())):
            base = CONFIRM, f"Press {key} in '{desktop.window() or 'unknown window'}'"
        return stricter(rule("hotkey", key), base)

    def type_risk(args):
        title = desktop.window()
        if not type_is_safe(title):
            return CONFIRM, f"Type into a terminal or unknown window ('{title or '?'}')"
        if "\n" in args["text"] or "\r" in args["text"]:
            return CONFIRM, f"Type text that presses Enter in '{title}'"
        return ALLOW, ""

    def click_risk(args):
        title, button = desktop.window(), args.get("button", "left").lower()
        if in_chat(title):
            return CONFIRM, f"Click inside '{title}' (this could send something)"
        if button.startswith("right") and in_terminal(title):
            return CONFIRM, f"Right-click in '{title or 'unknown window'}' (this can paste a command)"
        return ALLOW, ""

    return [
        Tool("observe_desktop", "Active window, cursor position and screen size.", desktop.observe, {}, planner=True),
        Tool("move_cursor", "Move the mouse to x,y or in a direction.", desktop.move,
             {"x": I(), "y": I(), "direction": S(), "distance": I()}, hands=True),
        Tool("mouse_click", "Click: left, right or double. Optional x,y.", desktop.click,
             {"button": S(), "x": I(), "y": I()}, risk=click_risk, hands=True, window=desktop.window),
        Tool("scroll_cursor", "Scroll up or down.", desktop.scroll, {"direction": S(), "amount": I()}, ("direction",), hands=True),
        Tool("type_text", "Type text into the focused window.", desktop.type_text, {"text": S()}, ("text",), risk=type_risk, hands=True, window=desktop.window),
        Tool("press_key", "Press one key, e.g. enter, esc, f5.", desktop.press, {"key": S()}, ("key",), risk=press_risk, hands=True, window=desktop.window),
        Tool("press_hotkey", "Press a key combination, e.g. ['ctrl','c'].", desktop.hotkey, {"keys": A()}, ("keys",),
             risk=hotkey_risk, hands=True, window=desktop.window),
        Tool("control_volume", "Volume up, down or mute.", desktop.volume, {"action": S()}, ("action",)),
        Tool("swipe_gesture", "Drag across the screen centre.", desktop.swipe, {"direction": S(), "distance": I()},
             ("direction",), risk=lambda a: rule("desktop", "swipe_gesture"), hands=True, window=desktop.window),
    ]
