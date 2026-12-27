"""Reminders and timers that Maya speaks out loud. Stored in the memory database."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from ..registry import I, N, S, Tool

REPEATS = {"none": None, "daily": timedelta(days=1), "weekly": timedelta(weeks=1)}


class Reminders:
    def __init__(self, memory, tz_name: str, now=lambda: datetime.now(timezone.utc)) -> None:
        self.memory, self.tz, self.now = memory, ZoneInfo(tz_name), now

    def set(self, text: str, in_minutes: float = 0, at: str = "", date: str = "", repeat: str = "none"):
        if repeat not in REPEATS:
            return {"error": "repeat must be none, daily or weekly"}
        now = self.now().astimezone(self.tz)
        if in_minutes and in_minutes > 0:
            due = now + timedelta(minutes=min(in_minutes, 525600))
        elif at:
            try:
                clock = datetime.strptime(at.strip(), "%H:%M")
                day = datetime.strptime(date, "%Y-%m-%d").date() if date else now.date()
            except ValueError:
                return {"error": "Use at='HH:MM' (24h) and date='YYYY-MM-DD'."}
            due = datetime.combine(day, clock.time(), self.tz)
            if due <= now:
                if date:
                    return {"error": "That time is already past."}
                due += timedelta(days=1)
        else:
            return {"error": "Give in_minutes, or at='HH:MM'."}
        with self.memory.db() as c:
            rid = c.execute("INSERT INTO reminders (text,due_at,repeat) VALUES (?,?,?)",
                            (text.strip(), due.astimezone(timezone.utc).isoformat(), repeat)).lastrowid
        return {"id": rid, "will_remind_at": due.strftime("%A %d %b, %I:%M %p"), "repeat": repeat}

    def list(self):
        with self.memory.db() as c:
            rows = c.execute("SELECT * FROM reminders WHERE done=0 ORDER BY due_at").fetchall()
        return {"reminders": [{"id": r["id"], "text": r["text"], "repeat": r["repeat"],
                               "due": datetime.fromisoformat(r["due_at"]).astimezone(self.tz).strftime("%a %d %b %I:%M %p")}
                              for r in rows]}

    def cancel(self, id: int):
        with self.memory.db() as c:
            n = c.execute("UPDATE reminders SET done=1 WHERE id=? AND done=0", (id,)).rowcount
        return {"cancelled": id} if n else {"error": f"No active reminder {id}."}

    def pop_due(self) -> list[str]:
        """Return texts that are due now; repeating ones move to their next future time."""
        now, out = self.now(), []
        with self.memory.db() as c:
            for r in c.execute("SELECT * FROM reminders WHERE done=0").fetchall():
                due = datetime.fromisoformat(r["due_at"])
                if due > now:
                    continue
                out.append(r["text"])
                step = REPEATS.get(r["repeat"])
                if step:
                    local = due.astimezone(self.tz)
                    while due <= now:
                        local += step  # same clock time, even across daylight saving
                        due = local.astimezone(timezone.utc)
                    c.execute("UPDATE reminders SET due_at=? WHERE id=?", (due.isoformat(), r["id"]))
                else:
                    c.execute("UPDATE reminders SET done=1 WHERE id=?", (r["id"],))
        return out


def build(reminders: Reminders) -> list[Tool]:
    return [
        Tool("set_reminder", "Set a reminder or timer that will be spoken. Use in_minutes OR at.", reminders.set,
             {"text": S(), "in_minutes": N(), "at": S("HH:MM 24-hour"), "date": S("YYYY-MM-DD"),
              "repeat": S("none, daily, weekly")}, ("text",)),
        Tool("list_reminders", "List upcoming reminders.", reminders.list, {}, planner=True),
        Tool("cancel_reminder", "Cancel a reminder by id.", reminders.cancel, {"id": I()}, ("id",)),
    ]
