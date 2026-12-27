"""One test per fixed mistake."""
import asyncio
from datetime import datetime, timezone

from maya.live import LiveSession
from maya.tools import apps
from maya.tools.reminders import Reminders


def run(env, tool, /, **args):
    return asyncio.run(env.maya.registry.execute(tool, args))


def quiet(env):
    return LiveSession(env.maya, None, None, say=lambda *a, **k: None)


def held_then_approved(env):
    env.window.title = "Windows PowerShell"
    cid = run(env, "type_text", text="dir")["confirmation_id"]
    env.maya.gate.decide(True)
    env.window.title = "Maya console"
    return cid


def test_approved_typing_never_goes_to_another_window(env):
    env.maya.registry.focus_wait = 0.3
    cid = held_then_approved(env)
    assert "not in front" in run(env, "confirm_action", confirmation_id=cid)["error"]
    assert env.gui.calls == []


def test_approved_typing_runs_after_user_returns(env):
    cid = held_then_approved(env)

    def back(_):
        env.window.title = "Windows PowerShell"

    env.maya.registry.notify = back
    assert "status" in run(env, "confirm_action", confirmation_id=cid)
    assert env.gui.calls[-1][1] == ("dir",)


def test_unlisted_terminals_ask(env):
    for title in ("iTerm2", "user@laptop: ~", "app.py - Visual Studio Code", "user@pc: ~/notepad"):
        env.window.title, env.maya.gate._pending = title, None
        assert run(env, "type_text", text="rm x").get("needs_confirmation"), title
    assert env.gui.calls == []


def test_private_talk_is_not_recorded(env):
    live = quiet(env)
    env.maya.memory.private = True
    live.command("secret diary")
    env.maya.memory.private = False
    live.command("normal")
    assert "secret diary" not in "".join(live.transcript) and "normal" in "".join(live.transcript)


def test_pins_and_routine_secrets_are_refused(env):
    assert "error" in env.maya.memory.remember("x", "atm pin", "4821")
    assert "error" in env.maya.memory.save_workflow("login", ["password is hunter2"])
    assert "error" in env.maya.memory.save_workflow("api", ["use AIza" + "a" * 30])
    assert env.maya.memory.save_workflow("safe", ["open password manager"])["saved"]


def test_forget_covers_routines_and_has_no_wildcards(env):
    memory = env.maya.memory
    memory.remember("p", "food", "dosa")
    memory.save_workflow("study routine", ["maths"])
    Reminders(memory, "Asia/Kolkata").set("study routine time", in_minutes=5)
    assert not any(memory.forget("___").values()) and memory.facts()
    done = memory.forget("study routine")
    assert done["forgotten_routines"] == 1 and done["forgotten_reminders"] == 1 and memory.facts()


def test_one_full_folder_does_not_hide_the_others(env, monkeypatch):
    monkeypatch.setattr(apps, "MAX_ITEMS", 5)
    other = env.tmp / "Downloads"
    other.mkdir()
    for i in range(8):
        (env.docs / f"x{i}.txt").write_text("a")
    (other / "homework.pdf").write_text("a")
    env.apps.roots = [env.docs, other]
    assert "status" in env.apps.open_file("homework")


def test_daily_reminder_keeps_its_clock_time_across_dst(env):
    now = [datetime(2027, 3, 13, 12, 0, tzinfo=timezone.utc)]
    r = Reminders(env.maya.memory, "America/New_York", now=lambda: now[0])
    r.set("gym", at="19:00", repeat="daily")
    now[0] = datetime(2027, 3, 14, 1, 0, tzinfo=timezone.utc)
    assert r.pop_due() == ["gym"]
    assert r.list()["reminders"][0]["due"].endswith("07:00 PM")


def test_reminder_shows_while_disconnected(env):
    said = []
    live = LiveSession(env.maya, None, None, say=lambda t, **k: said.append(t))
    env.maya.reminders.pop_due = lambda: ["water"] if not said else []

    async def go():
        task = asyncio.create_task(live.reminder_loop())
        await asyncio.sleep(0.05)
        assert "water" in said[0] and live.outbox.empty()
        live.session = object()
        await asyncio.sleep(1.2)
        task.cancel()
        assert "water" in live.outbox.get_nowait()

    asyncio.run(go())
