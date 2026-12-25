"""All settings, read once. .env is loaded BEFORE anything looks at the environment."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Config:
    gemini_key: str
    tavily_key: str
    live_models: tuple[str, ...]
    fast_models: tuple[str, ...]
    deep_models: tuple[str, ...]
    vision_models: tuple[str, ...]
    voice: str
    mic_index: int | None
    timezone: str
    location: str
    db_path: Path
    data_dir: Path
    artifacts_dir: Path
    skills_dir: Path
    studio_port: int


def _chain(*names: str) -> tuple[str, ...]:
    """Preferred model first, then fallbacks, without blanks or repeats."""
    return tuple(dict.fromkeys(n.strip() for n in names if n and n.strip()))


def _path(name: str, default: str) -> Path:
    p = Path(os.getenv(name) or default).expanduser()
    return p if p.is_absolute() else ROOT / p


def load_config(env_file: Path | None = None) -> Config:
    try:
        from dotenv import load_dotenv
        load_dotenv(env_file or ROOT / ".env")
    except ImportError:
        pass
    env = lambda k, d="": (os.getenv(k) or d).strip()
    mic = env("MIC_DEVICE_INDEX")
    fast = env("MAYA_NORMAL_REASONING_MODEL")
    return Config(
        gemini_key=env("GEMINI_API_KEY"),
        tavily_key=env("TAVILY_API_KEY"),
        live_models=_chain(env("GEMINI_LIVE_MODEL"), "gemini-3.8-live"),
        fast_models=_chain(fast, "gemini-3.8-flash", "gemini-3.6-flash"),
        deep_models=_chain(env("MAYA_DEEP_REASONING_MODEL"), "gemini-4-hydrogen",
                           "gemini-4-argon", "gemini-3.8-flash"),
        vision_models=_chain(env("MAYA_VISION_MODEL"), "gemini-3.8-flash", "gemini-3.6-flash"),
        voice=env("MAYA_VOICE_NAME", "Aoede"),
        mic_index=int(mic) if mic.isdigit() else None,
        timezone=env("MAYA_TIMEZONE", "Asia/Kolkata"),
        location=env("MAYA_LOCATION", "Ulwe, India"),
        db_path=_path("MAYA_MEMORY_DB", "maya_memory.db"),
        data_dir=_path("MAYA_DATA_DIR", "data"),
        artifacts_dir=_path("MAYA_ARTIFACTS_DIR", "artifacts_store"),
        skills_dir=_path("MAYA_SKILLS_DIR", "skills"),
        studio_port=int(env("MAYA_ARTIFACTS_PORT", "8765")),
    )
