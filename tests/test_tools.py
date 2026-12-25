import asyncio
import json
import shutil
import sqlite3
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import pytest

from maya.memory import Memory
from maya.tools.reminders import Reminders
from maya.tools.web import find_place

from conftest import FakeBrain


def run(env, tool, /, **args):
    return asyncio.run(env.maya.registry.execute(tool, args))


def test_memory_dedupes_and_refuses_secrets(env):
    run(env, "remember_fact", category="identity", fact_key="name", fact_value="A")
    run(env, "remember_fact", category="profile", fact_key="User Name", fact_value="B")
    assert [f["value"] for f in env.maya.memory.facts()] == ["B"]
    assert "error" in run(env, "remember_fact", category="x", fact_key="openai api key", fact_value="abc")
    assert "error" in run(env, "remember_fact", category="x", fact_key="note", fact_value="tvly-" + "a" * 20)


def test_private_mode(env):
    run(env, "set_private_mode", enabled=True)
    assert "skipped" in run(env, "log_interaction", topic="t", summary="s")
    assert run(env, "set_private_mode", enabled=False)["needs_confirmation"]


def test_old_database_opens(tmp_path):
    old = Path("/mnt/user-data/attachments")
    found = list(old.glob("*/*maya_memory.db"))
    if not found:
        pytest.skip("no old database here")
    shutil.copy(found[0], tmp_path / "old.db")
    before = sqlite3.connect(tmp_path / "old.db").execute("select count(*) from interactions").fetchone()[0]
    memory = Memory(tmp_path / "old.db")
    briefing = memory.briefing()
    assert "voice_session" not in briefing and "openrouter" not in briefing
    assert sqlite3.connect(tmp_path / "old.db").execute("select count(*) from interactions").fetchone()[0] == before


def test_reminders(env):
    now = [datetime(2026, 12, 25, 10, 0, tzinfo=timezone.utc)]
    r = Reminders(env.maya.memory, "Asia/Kolkata", now=lambda: now[0])
    r.set("water", in_minutes=5)
    r.set("football", at="19:00", repeat="daily")
    assert r.pop_due() == []
    now[0] = datetime(2026, 12, 25, 14, 0, tzinfo=timezone.utc)  # 19:30 IST
    assert sorted(r.pop_due()) == ["football", "water"]
    assert r.pop_due() == []
    assert [x["text"] for x in r.list()["reminders"]] == ["football"]
    assert "error" in r.set("x", at="25:00")
    assert "error" in r.set("x", at="01:00", date="2020-01-01")


def test_files_folders(env):
    (env.docs / "maths homework.pdf").write_text("x")
    (env.docs / "setup game.exe").write_text("x")
    assert "status" in run(env, "open_file_by_name", query="maths homework")
    assert run(env, "open_file_by_name", query="setup game")["blocked"]
    for bad in ("report.docm", "page.html", "help.chm"):
        (env.docs / bad).write_text("x")
    env.apps._indexed_at = 0
    for q in ("report", "page", "help"):
        assert run(env, "open_file_by_name", query=q)["blocked"]
    assert len(env.launched) == 1
    assert "status" in run(env, "create_folder_tool", path=str(env.docs / "new"))
    assert "error" in run(env, "create_folder_tool", path="/etc/maya-nope")
    assert "error" in run(env, "open_app", app_name="powershell -c bad")


def test_screen_click_maps_coordinates(env):
    from maya.tools import screen
    brain = FakeBrain([json.dumps({"found": True, "x": 500, "y": 1000, "confidence": 0.9})])
    tools = {t.name: t for t in screen.build(brain, env.maya.registry.tools["mouse_click"].handler.__self__,
                                              grab=lambda: (b"j", {"left": -1920, "top": 0, "width": 1920, "height": 1080}))}
    assert tools["click_target"].handler(target="Play")["at"] == [-960, 1079]
    assert tools["click_target"].risk({"target": "Send button"})[0] == "confirm"
    assert tools["click_target"].risk({"target": "Play"})[0] == "allow"


def test_weather_city_country():
    seen = []

    def fake(url):
        seen.append(url)
        return {"results": [{"name": "X", "country": "France"}, {"name": "X", "country": "India"}]}

    assert find_place("Ulwe, India", fake)["country"] == "India"
    assert "name=Ulwe&" in seen[0]


def test_skills_stay_inside(env):
    assert run(env, "load_skill", name="study-coach")["instructions"]
    assert "error" in run(env, "read_skill_file", name="study-coach", path="../../main.py")


def test_planner_loop(env):
    env.maya.brain.cfg = env.cfg
    from maya.brain import Brain
    brain = Brain(env.cfg)
    brain.generate = FakeBrain(['{"action":"get_time","args":{}}', '{"action":"FINISH","final_answer":"ok"}']).generate
    out = asyncio.run(brain.think(env.maya.registry, "what time"))
    assert out["answer"] == "ok" and out["steps"] == 2


def test_model_fallback(env):
    from maya.brain import Brain

    class Missing(Exception):
        code = 404

    class Models:
        def generate_content(self, model, contents, config):
            if model == "gone":
                raise Missing("not found")
            return type("R", (), {"text": "hi"})()

    brain = Brain(env.cfg, client_factory=lambda: type("C", (), {"models": Models()})())
    assert brain.generate(("gone", "ok"), "x") == ("hi", "ok")


def test_env_file_is_read_before_defaults(tmp_path, monkeypatch):
    from maya.config import load_config
    pytest.importorskip("dotenv")
    monkeypatch.delenv("MAYA_VISION_MODEL", raising=False)
    (tmp_path / ".env").write_text("MAYA_VISION_MODEL=my-model\n")
    assert load_config(tmp_path / ".env").vision_models[0] == "my-model"
    monkeypatch.delenv("MAYA_VISION_MODEL", raising=False)


def test_studio_and_artifacts(env):
    r = run(env, "render_artifact", title="Hi", kind="html", code="<h1>Hello</h1>", open_browser=False)
    url = r["url"]
    get = lambda p, **h: urllib.request.urlopen(urllib.request.Request(url + p, headers=h), timeout=5)
    assert json.load(get("/latest"))["title"] == "Hi"
    assert json.load(get("/artifact/" + r["id"]))["code"] == "<h1>Hello</h1>"
    for path, headers, code in [("/latest", {"Host": "evil.example"}, 403), ("/artifact/..%2F..%2Fm.db", {}, 404)]:
        with pytest.raises(urllib.error.HTTPError) as err:
            get(path, **headers)
        assert err.value.code == code
