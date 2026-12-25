# Maya: Hinglish Voice Assistant for Your PC

Maya is a voice assistant built on Google's **Gemini Live**. You talk in Hinglish, Hindi or English, she answers
out loud, and she can act on your computer: open apps, type, search the web, set reminders, look at your screen,
build small web pages and more.

> **Status:** the automated tests pass using stand-ins for Gemini, the microphone and the desktop.
> She has not yet been run against the real Gemini service or a real Windows PC.

## Contents

1. [Requirements](#1-requirements)
2. [Installation](#2-installation)
3. [Settings](#3-settings-env)
4. [Running Maya](#4-running-maya)
5. [Features](#5-features)
6. [Safety](#6-safety)
7. [Privacy](#7-privacy)
8. [How it works](#8-how-it-works)
9. [Project layout](#9-project-layout)
10. [Adding skills and tools](#10-adding-skills-and-tools)
11. [Testing](#11-testing)
12. [Troubleshooting](#12-troubleshooting)
13. [Moving from the old Maya](#13-moving-from-the-old-maya)
14. [Known limits](#14-known-limits)

---

## 1. Requirements

- **Windows 10 or 11** (recommended). The code has paths for macOS and Linux, but window control needs Windows.
- **Python 3.10 or newer**
- A microphone and speakers (headphones are better)
- Internet connection
- A **Gemini API key** from Google AI Studio (required)
- A **Tavily API key** (only for web search)

## 2. Installation

Open a terminal in the `maya_v2` folder:

```bash
python -m venv .venv
.venv\Scripts\activate            # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # macOS/Linux: cp .env.example .env
```

Put your keys in `.env`, then check everything:

```bash
python main.py --doctor
```

The doctor lists anything missing. Fix the lines marked `MISSING`. Items marked *optional* only affect one feature.

On macOS and Linux, `pyaudio` also needs the PortAudio library installed on the system.

## 3. Settings (`.env`)

| Setting | Meaning | Default |
|---|---|---|
| `GEMINI_API_KEY` | Your Gemini key | required |
| `TAVILY_API_KEY` | Key for web search | empty |
| `GEMINI_LIVE_MODEL` | Voice model | `gemini-3.8-live` |
| `MAYA_VOICE_NAME` | Her voice | `Aoede` |
| `MIC_DEVICE_INDEX` | Which microphone | system default |
| `MAYA_TIMEZONE` | Time zone for time and reminders | `Asia/Kolkata` |
| `MAYA_LOCATION` | Default weather place | `Ulwe, India` |
| `MAYA_NORMAL_REASONING_MODEL` | Model for planning and summaries | `gemini-3.8-flash` |
| `MAYA_DEEP_REASONING_MODEL` | Model for very hard problems | `gemini-4-hydrogen` |
| `MAYA_VISION_MODEL` | Model that reads screenshots | `gemini-3.8-flash` |
| `MAYA_MEMORY_DB` | Memory database file | `maya_memory.db` |
| `MAYA_DATA_DIR` | Logs folder | `data` |
| `MAYA_ARTIFACTS_DIR` | Saved creations | `artifacts_store` |
| `MAYA_SKILLS_DIR` | Skills folder | `skills` |
| `MAYA_ARTIFACTS_PORT` | Port for the preview page | `8765` |

If a model is unavailable, Maya tries a backup model.

## 4. Running Maya

```bash
python main.py
```

| Option | What it does |
|---|---|
| `--doctor` | Check the setup and exit |
| `--list-devices` | Show your microphones and exit |
| `--mic N` | Use microphone number N |
| `--no-mic` | Type instead of talking (she still speaks) |
| `--headphones` | Keep the mic open so you can interrupt her. Use only with headphones. |

Without `--headphones`, the mic closes while she talks, so she does not hear herself.

**While she is running**, you can type in the terminal:

| Type | Result |
|---|---|
| any sentence | Sends it to Maya |
| `/yes CODE` | Approves the waiting action, using the 4-digit code on screen |
| `/no` | Rejects the waiting action |
| `/mute` | Turns the mic off or on |
| `/quit` | Stops Maya |

## 5. Features

"Asks first" means Maya needs your approval before doing it.

### 5.1 Conversation
- Natural Hinglish voice chat, in a friendly tone
- Voice and typing together
- Reconnects and resumes the chat when the connection drops
- Compresses old context so long chats can continue

### 5.2 Web, weather and time
| Say something like | Tool |
|---|---|
| "Aaj ki tech news batao" | `web_search` |
| "Mumbai ka weather kaisa hai?" (now plus today and tomorrow) | `get_weather` |
| "New York mein kitne baje hain?" | `get_time` |

### 5.3 Reminders and timers
| Say something like | Tool |
|---|---|
| "20 minute baad paani yaad dila dena" | `set_reminder` |
| "Roz shaam 7 baje football yaad dilana" (once, daily or weekly) | `set_reminder` |
| "Mere reminders batao" | `list_reminders` |
| "Football wala reminder hata do" | `cancel_reminder` |

Reminders are saved. They are spoken only while Maya is running; missed ones are spoken at the next start.

### 5.4 Memory
| Feature | Tool | Asks first? |
|---|---|---|
| Remember facts and preferences | `remember_fact` | Only after reading outside content |
| Search memory | `recall_memory` | No |
| Save a note about a chat | `log_interaction` | Only after reading outside content |
| Save a routine | `save_workflow` | Only after reading outside content |
| Delete a routine | `delete_workflow` | Yes |
| Forget matching facts and chats | `forget_memory` | Yes |
| "Ye yaad mat rakhna" (private mode) | `set_private_mode` | Only to switch it off |
| Add your own safety rule | `set_boundary` | Only to make a rule weaker |

- "Outside content" means a web search, a screenshot, a saved creation or a skill file read in the last 5 minutes.
- Maya refuses to store things that look like passwords, API keys or card numbers.
- After a chat where you said at least three things, she saves a one-line summary.
- Private mode stops memory saving. Reminders you ask for are still saved, and it ends when Maya closes.

### 5.5 Mouse and keyboard
| Feature | Tool | Asks first? |
|---|---|---|
| See active window, mouse position, screen size | `observe_desktop` | No |
| Move the mouse | `move_cursor` | No |
| Left, right or double click | `mouse_click` | In chat apps; right-click in a terminal |
| Scroll | `scroll_cursor` | No |
| Type text, including Hindi and emoji | `type_text` | In a terminal or unknown window, or if the text presses Enter |
| Press one key | `press_key` | Delete; Enter in most windows; Space in a terminal |
| Key combinations | `press_hotkey` | Risky ones such as Alt+F4 or Win+R |
| Volume up, down, mute | `control_volume` | No |
| Drag across the screen | `swipe_gesture` | Yes (default rule) |

Enter needs no approval only in Notepad, Word, Chrome, Edge, Firefox and Brave, and never counts as safe in a chat
or mail page. `Ctrl+Alt+Delete` is blocked.

### 5.6 Apps, files and windows
| Feature | Tool | Asks first? |
|---|---|---|
| Open an installed app (Start Menu on Windows) | `open_app` | Only if you set a rule |
| Open a document or media file by name | `open_file_by_name` | No |
| Open a folder by name | `open_folder_by_name` | No |
| Create a folder | `create_folder_tool` | No |
| List open windows | `list_open_windows_tool` | No |
| Bring a window to the front | `focus_window_tool` | No |
| Close one window | `close_window_tool` | Yes |

- Files and folders are searched in Desktop, Documents and Downloads, including the OneDrive copies.
- Only ordinary documents, pictures, audio and video open by voice. Programs, scripts, macro files and web pages do not.
- Folders can only be created inside those folders or Maya's own folder.

### 5.7 Screen vision
| Say something like | Tool | Asks first? |
|---|---|---|
| "Screen dekh ke batao ye error kya hai" | `look_at_screen` | No |
| "Play button dabao" | `click_target` | In chat apps, or for words like Send, Delete, Pay |
| "Search box mein cricket likho" | `type_at_target` | If it presses Enter or targets a terminal; also risky targets |

Vision looks at the main monitor only.

### 5.8 Creating and coding
| Feature | Tool | Asks first? |
|---|---|---|
| Build a live HTML, React, SVG or Markdown page | `render_artifact` | No |
| Run Python code (30 seconds at most) | `run_artifact_code` | Always |
| List saved creations | `list_artifacts` | No |
| Read a saved creation | `read_artifact` | No |
| Open its folder | `open_artifact_folder` | No |

**Artifacts Studio** is a preview page at `http://127.0.0.1:8765` that opens when Maya builds something. It has
history, preview, split and code views, a mobile size, copy, download and a console for errors. If port 8765 is
busy, another port is used.

### 5.9 Skills
| Tool | Purpose |
|---|---|
| `search_skills` | Find a skill by keyword |
| `load_skill` | Read its instructions |
| `read_skill_file` | Read a file that belongs to it |

Included skills: **study-coach** (study timer and revision questions), **code-buddy** (learn and build code) and
**morning-brief** (time, weather, reminders and one headline).

### 5.10 Deep thinking
`think_deep` works through planning, debugging or comparisons in up to five steps. While thinking it can only use
read-only tools, so it cannot click, type or change anything.

## 6. Safety

**How approval works**
1. Maya holds the action and the terminal shows `[CONFIRM]` with what will happen (and the full code or text).
2. You say a short "haan" or "yes" **after** she asks, or type `/yes` with the code. "Nahi" cancels.
3. Only one action can wait at a time. It expires after 90 seconds.
4. While it waits, she cannot click, type, switch windows or look at the screen.

**Other protections**
- Move the mouse into any screen corner to stop mouse and keyboard control.
- The preview page is reachable only from your computer, and pages in it can load scripts and styles only from
  three common code libraries (unpkg, cdnjs, jsDelivr).
- Actions are logged in `data/actions.log`, with typed text, code and memory contents hidden.

**These checks reduce accidents. They are not a sandbox.** Approved Python runs with your full rights. Clicks
outside chat apps are only checked by their description, if at all. Always read what you are approving.

## 7. Privacy

| Data | Where it goes |
|---|---|
| Your voice and typed messages | Google (Gemini) |
| Saved memory summary | Google, at the start of each session |
| Screenshots | Google, when she looks at or clicks on the screen |
| Web searches | Tavily |
| Weather place name | Open-Meteo |
| Memory, reminders, creations, logs | Stored on your computer |

Never share `.env` (your keys) or `maya_memory.db` (your personal memory).

## 8. How it works

```
 Your voice / typing
        |
        v
     live.py  <------>  Gemini Live (Google)
        |                 picks the reply or the tool
        v
   registry.py            checks every tool request
        |
   safety rules --> risky? ask you first
        |
        v
      tools/              does the work
```

Example, "Chrome band kar do": your voice goes to Gemini, which asks for `close_window_tool`. The registry sees it
is risky and holds it. Maya asks, you say "haan", the window closes, and she tells you.

## 9. Project layout

```
main.py              starts Maya
maya/__main__.py     command options, health check, audio setup
maya/config.py       reads .env
maya/app.py          connects everything; Maya's personality
maya/live.py         voice session, mic, speaker, typing, reconnect
maya/registry.py     every tool call goes through here
maya/safety.py       approval and hotkey rules
maya/memory.py       SQLite memory
maya/brain.py        planning, vision and summaries
maya/tools/          web, desktop, apps, screen, artifacts, skills, memory, reminders
maya/studio/         preview server and page
skills/              one folder per skill
tests/               automated tests
```

## 10. Adding skills and tools

**A new skill** needs no coding. Create `skills/my-skill/SKILL.md`:

```markdown
---
name: my-skill
description: When Maya should use this
---
1. First step
2. Second step
```

**A new tool** is one function and one registration. In a file under `maya/tools/`:

```python
from ..registry import S, Tool

def greet(name: str):
    return {"status": f"Hello {name}"}

def build():
    return [Tool("greet", "Greet someone by name.", greet, {"name": S()}, ("name",))]
```

Then add `*yourfile.build()` to `registry.add(...)` in `maya/app.py`. Give a risky tool a `risk=` function that
returns `(CONFIRM, "what will happen")`, and set `hands=True` if it controls the screen or keyboard.

## 11. Testing

```bash
pip install pytest
pytest
```

The tests need no keys, internet or microphone. They cover the approval rules, tools, memory, the preview server
and the voice loop with a fake Gemini. They do not prove the real Gemini connection or real desktop control.

## 12. Troubleshooting

| Problem | What to try |
|---|---|
| Something is missing | `python main.py --doctor`, then `pip install -r requirements.txt` |
| `pyaudio` will not install | Use a recent 64-bit Python; on macOS/Linux install PortAudio first |
| "Giving up" after connection errors | Check internet, API key and `GEMINI_LIVE_MODEL` |
| She does not hear you | `--list-devices`, then `--mic N` |
| She interrupts herself | Remove `--headphones` |
| You cannot interrupt her | Use headphones and `--headphones` |
| Web search fails | Check `TAVILY_API_KEY` |
| Clicks land in the wrong place | Use the main monitor and check Windows display scaling |
| "An action is waiting" | Say "nahi" or type `/no` |
| Voice approval not accepted | Say only "haan" or "yes", after her question, or use `/yes CODE` |

## 13. Moving from the old Maya

1. Back up your old folder.
2. Copy `.env` and `maya_memory.db` into `maya_v2`. The database format is compatible.
3. Set `GEMINI_LIVE_MODEL=gemini-3.8-live`, because the 3.1 preview model is being retired.
4. Copy old `skills/` and `artifacts_store/` folders if you want them.

What changed: screen capture tools became `look_at_screen`, `click_target` and `type_at_target`; the old stale-screen
check and trace files were replaced by the single approval system and `data/actions.log`.

## 14. Known limits

- Not yet tested with the real Gemini service or a real desktop.
- No wake word: the mic listens whenever Maya is running and not speaking.
- Window detection uses window titles, so an unusual title may be judged wrongly.
- Vision can misread the screen.
- Reminders do not ring when Maya is closed.
