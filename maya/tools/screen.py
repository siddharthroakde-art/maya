"""Let Maya actually SEE the screen: describe it, or find something and click it."""
from __future__ import annotations

import asyncio
import io
import re

from ..brain import parse_json
from ..registry import B, S, Tool
from ..safety import ALLOW, CONFIRM
from .desktop import in_chat, type_is_safe

DANGEROUS = re.compile(r"\b(delete|remove|send|submit|pay|buy|order|purchase|format|shut ?down|restart|"
                       r"uninstall|reset|post|publish|share|transfer|confirm|allow|accept|install|run|yes|ok)\b|"
                       r"भेज|हटा|खरीद", re.I)


def grab_screen() -> tuple[bytes, dict]:
    """JPEG of the primary monitor plus where that monitor sits on the desktop."""
    import mss
    from PIL import Image
    with mss.mss() as sct:
        mon = sct.monitors[1 if len(sct.monitors) > 1 else 0]
        raw = sct.grab(mon)
    img = Image.frombytes("RGB", raw.size, raw.bgra, "raw", "BGRX")
    img.thumbnail((1600, 1600))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=78)
    return buf.getvalue(), dict(mon)


def build(brain, desktop, grab=grab_screen) -> list[Tool]:
    def look_at_screen(question: str = ""):
        jpeg, _ = grab()
        return {"seen": brain.look(jpeg, question or "Describe briefly what is on this screen.")[:3000]}

    def locate(target: str) -> dict:
        jpeg, mon = grab()
        data = parse_json(brain.look(
            jpeg, f"Find this UI element: {target}\nReturn JSON "
                  '{"found":bool,"x":0-1000,"y":0-1000,"confidence":0-1} for its centre, normalised to the image.',
            as_json=True))
        if not data.get("found") or float(data.get("confidence", 0)) < 0.5:
            return {"error": f"I can't clearly see '{target}' on screen."}
        nx, ny = float(data["x"]), float(data["y"])
        if not (0 <= nx <= 1000 and 0 <= ny <= 1000):
            return {"error": "The located point was off screen."}
        return {"x": mon["left"] + round(nx / 1000 * (mon["width"] - 1)),
                "y": mon["top"] + round(ny / 1000 * (mon["height"] - 1))}

    def click_target(target: str, button: str = "left"):
        spot = locate(target)
        if "error" in spot:
            return spot
        return {**desktop.click(button, spot["x"], spot["y"]), "target": target, "at": [spot["x"], spot["y"]]}

    async def type_at_target(target: str, text: str, press_enter: bool = False):
        spot = await asyncio.to_thread(locate, target)
        if "error" in spot:
            return spot
        clicked = desktop.click("left", spot["x"], spot["y"])
        if "error" in clicked:
            return clicked
        # now the real window is known: don't type into a terminal the user never agreed to
        if type_risk({"target": target, "text": text, "press_enter": press_enter})[0] == ALLOW \
                and not type_is_safe(desktop.window()):
            return {"error": "That window may be a terminal. Use type_text, which asks the user first."}
        await desktop.type_text(text)
        if press_enter:
            desktop.press("enter")
        return {"status": f"Typed into {target}" + (" and pressed Enter" if press_enter else "")}

    def click_risk(args):
        if in_chat(desktop.window()):
            return CONFIRM, f"Click '{args['target']}' inside '{desktop.window()}'"
        if DANGEROUS.search(args["target"]):
            return CONFIRM, f"Click '{args['target']}'"
        return ALLOW, ""

    def type_risk(args):
        # where the text lands is only known after the click, so Enter and terminals always ask
        if args.get("press_enter") or "\n" in args["text"] or "\r" in args["text"]:
            return CONFIRM, f"Type into '{args['target']}' and press Enter"
        if re.search(r"terminal|command|powershell|\brun\b|console|shell", args["target"], re.I):
            return CONFIRM, f"Type into '{args['target']}'"
        return click_risk(args)

    return [
        Tool("look_at_screen", "Take a screenshot and answer a question about it. Only when the user asks you to look.",
             look_at_screen, {"question": S()}, background=True, hands=True, reads_outside=True),
        Tool("click_target", "Find a button or item on screen by description and click it.", click_target,
             {"target": S(), "button": S()}, ("target",), risk=click_risk, hands=True, window=desktop.window),
        Tool("type_at_target", "Find an input box on screen, click it and type.", type_at_target,
             {"target": S(), "text": S(), "press_enter": B()}, ("target", "text"), risk=type_risk, hands=True, window=desktop.window),
    ]
