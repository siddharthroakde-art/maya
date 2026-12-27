"""Memory, boundaries, private mode."""
from __future__ import annotations

from ..registry import A, B, I, S, Tool
from ..safety import ALLOW, CONFIRM, STRICTNESS


def build(memory) -> list[Tool]:
    def boundary_risk(args):
        current, _ = memory.check_boundary(args["scope"].strip().lower(), args["target"])
        new = args["policy"].strip().lower()
        if STRICTNESS.get(new, 9) < STRICTNESS[current]:  # loosening a rule needs the user
            return CONFIRM, f"Relax the safety rule for {args['target']} from {current} to {new}"
        return ALLOW, ""

    def private_risk(args):
        if not args["enabled"] and memory.private:
            return CONFIRM, "Turn private mode off and start remembering again"
        return ALLOW, ""

    def private_mode(enabled: bool):
        memory.private = enabled
        return {"private_mode": enabled}

    return [
        Tool("remember_fact", "Save a lasting fact or preference about the user.", memory.remember,
             {"category": S("identity, preference, routine, work, location"), "fact_key": S(), "fact_value": S()},
             ("category", "fact_key", "fact_value"), persists=True),
        Tool("recall_memory", "Search saved facts, past talks, workflows and rules.", memory.recall,
             {"query": S(), "limit": I()}, planner=True),
        Tool("forget_memory", "Delete saved facts, past talks, routines and reminders matching some words, when the user asks.",
             memory.forget, {"query": S()}, ("query",),
             risk=lambda a: (CONFIRM, f"Permanently forget everything matching '{a['query']}'")),
        Tool("log_interaction", "Save a short summary of an important conversation.", memory.add_interaction,
             {"topic": S(), "summary": S(), "mood": S()}, ("topic", "summary"), persists=True),
        Tool("save_workflow", "Store a repeatable routine.", memory.save_workflow,
             {"name": S(), "steps": A(), "trigger_hint": S(), "notes": S()}, ("name", "steps"), persists=True),
        Tool("delete_workflow", "Delete a saved routine.", memory.delete_workflow, {"name": S()}, ("name",),
             risk=lambda a: (CONFIRM, f"Delete the workflow '{a['name']}'")),
        Tool("set_boundary", "Make a rule: allow, confirm or deny an app, hotkey or desktop action.",
             memory.set_boundary, {"scope": S("hotkey, app, desktop"), "target": S(), "policy": S(), "reason": S()},
             ("scope", "target", "policy"), risk=boundary_risk),
        Tool("set_private_mode", "Stop (true) or resume (false) saving anything to memory.", private_mode,
             {"enabled": B()}, ("enabled",), risk=private_risk),
    ]
