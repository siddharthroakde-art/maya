from __future__ import annotations

import argparse
import asyncio
import importlib.util
import os
import sys

from .config import load_config


def doctor(cfg) -> int:
    print("Maya health check\n")
    ok = True
    for module, pip_name, needed in [
        ("google.genai", "google-genai", True), ("dotenv", "python-dotenv", True), ("pyaudio", "pyaudio", True),
        ("tavily", "tavily-python", False), ("pyautogui", "pyautogui", False), ("pyperclip", "pyperclip", False),
        ("mss", "mss", False), ("PIL", "Pillow", False), ("pygetwindow", "pygetwindow", False),
    ]:
        try:
            found = importlib.util.find_spec(module) is not None
        except ModuleNotFoundError:
            found = False
        ok &= found or not needed
        print(f"  [{'ok' if found else 'MISSING'}] {pip_name}" + ("" if found or needed else "  (optional feature)"))
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(cfg.timezone)
        print(f"  [ok] timezone {cfg.timezone}")
    except Exception:
        ok = False
        print("  [MISSING] timezone data: pip install tzdata")
    print(f"  [{'ok' if cfg.gemini_key else 'MISSING'}] GEMINI_API_KEY")
    print(f"  [{'ok' if cfg.tavily_key else 'MISSING'}] TAVILY_API_KEY (web search)")
    ok &= bool(cfg.gemini_key)
    print(f"  memory: {cfg.db_path} ({'found' if cfg.db_path.exists() else 'will be created'})")
    print(f"  voice models, in order: {', '.join(cfg.live_models)}")
    if "3.1" in cfg.live_models[0]:
        print("  note: your .env picks a 3.1 preview voice model that Google is retiring.\n"
              "        Set GEMINI_LIVE_MODEL=gemini-3.8-live")
    print("\nReady." if ok else "\nFix the MISSING lines: pip install -r requirements.txt")
    return 0 if ok else 1


def open_audio(mic_index, use_mic: bool):
    import pyaudio

    from .live import CHUNK, IN_RATE, OUT_RATE
    pa = pyaudio.PyAudio()
    speaker = pa.open(format=pyaudio.paInt16, channels=1, rate=OUT_RATE, output=True, frames_per_buffer=CHUNK)
    mic = None
    if use_mic:
        extra = {} if mic_index is None else {"input_device_index": mic_index}
        try:
            mic = pa.open(format=pyaudio.paInt16, channels=1, rate=IN_RATE, input=True, frames_per_buffer=CHUNK, **extra)
        except OSError as exc:
            print(f"No microphone ({exc}). Type to Maya instead.")
    return pa, mic, speaker


async def talk(cfg, args) -> None:
    from google import genai
    from google.genai import types

    from .app import build_maya
    from .live import LiveSession

    maya = build_maya(cfg)
    pa, mic, speaker = open_audio(cfg.mic_index if args.mic is None else args.mic, not args.no_mic)
    live = LiveSession(maya, genai.Client(api_key=cfg.gemini_key, http_options={"api_version": "v1beta"}), types, mic, speaker, args.headphones)
    print("Speak, or type and press Enter.  /yes CODE  /no  /mute  /quit")
    live.start_keyboard()
    try:
        await live.run()
    finally:
        for stream in (mic, speaker):
            if stream:
                stream.stop_stream()
                stream.close()
        pa.terminate()
        maya.studio.stop()
        live.summarize()


def main() -> None:
    parser = argparse.ArgumentParser(description="Maya, a Hinglish voice assistant")
    parser.add_argument("--doctor", action="store_true", help="check setup and exit")
    parser.add_argument("--list-devices", action="store_true", help="list microphones and exit")
    parser.add_argument("--mic", type=int, help="microphone number")
    parser.add_argument("--no-mic", action="store_true", help="type instead of talking")
    parser.add_argument("--headphones", action="store_true", help="keep the mic open so you can interrupt Maya")
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    if os.name == "nt":  # without this, clicks land in the wrong place on scaled screens
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass
    cfg = load_config()
    if args.doctor:
        sys.exit(doctor(cfg))
    if args.list_devices:
        import pyaudio
        pa = pyaudio.PyAudio()
        for i in range(pa.get_device_count()):
            info = pa.get_device_info_by_index(i)
            if info.get("maxInputChannels", 0) > 0:
                print(f"  [{i}] {info['name']}")
        pa.terminate()
        return
    if not cfg.gemini_key or cfg.gemini_key.startswith("your_"):
        sys.exit("Put your GEMINI_API_KEY in the .env file (copy .env.example).")
    try:
        asyncio.run(talk(cfg, args))
    except KeyboardInterrupt:
        print("\nBye!")
