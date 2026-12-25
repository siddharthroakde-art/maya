import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from maya.app import build_maya
from maya.config import load_config
from maya.tools.apps import Apps
from maya.tools.desktop import Desktop


class FakeGui:
    def __init__(self):
        self.calls, self.pos = [], (500, 500)

    def position(self):
        return self.pos

    def size(self):
        return (1920, 1080)

    def __getattr__(self, name):
        return lambda *a, **k: self.calls.append((name, a, k))


class Window:
    title = "Notepad"

    def __call__(self):
        return self.title


class FakeBrain:
    def __init__(self, replies=()):
        self.replies, self.prompts = list(replies), []

    def look(self, jpeg, question, as_json=False):
        return self.replies.pop(0)

    def generate(self, models, prompt, system="", as_json=False):
        return self.replies.pop(0), models[0]


@pytest.fixture
def env(tmp_path, monkeypatch):
    for key in ("GEMINI_API_KEY", "TAVILY_API_KEY", "GEMINI_LIVE_MODEL", "MAYA_MEMORY_DB", "MAYA_DATA_DIR",
                "MAYA_ARTIFACTS_DIR", "MAYA_SKILLS_DIR"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("MAYA_MEMORY_DB", str(tmp_path / "m.db"))
    monkeypatch.setenv("MAYA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MAYA_ARTIFACTS_DIR", str(tmp_path / "art"))
    monkeypatch.setenv("MAYA_ARTIFACTS_PORT", "0")
    cfg = load_config(tmp_path / "none.env")
    gui, window, launched = FakeGui(), Window(), []
    docs = tmp_path / "Documents"
    docs.mkdir()
    apps = Apps([docs], tmp_path, gw=False, launcher=launched.append)
    apps.installed_apps = lambda: {"notepad": "notepad.exe", "chrome": "chrome.exe"}
    maya = build_maya(cfg, desk=Desktop(gui=gui, window=window), app_control=apps, brain=FakeBrain())
    maya.registry.notify = lambda _: None
    yield SimpleNamespace(maya=maya, cfg=cfg, gui=gui, window=window, apps=apps, launched=launched, docs=docs, tmp=tmp_path)
    maya.studio.stop()
