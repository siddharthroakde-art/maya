# Maya

A Hinglish voice assistant for your PC, built on Gemini Live.

## Start

1. Install: `pip install -r requirements.txt`
2. Copy your old `.env` into this folder (or copy `.env.example` to `.env` and fill it in).
   Set `GEMINI_LIVE_MODEL=gemini-3.8-live`.
3. To keep her memory, copy your old `maya_memory.db` here. Back it up first.
   Old `skills/` and `artifacts_store/` folders can be copied in too.
4. Check the setup: `python main.py --doctor`
5. Run: `python main.py`

| Option | What it does |
|---|---|
| `--headphones` | Mic stays open, so you can interrupt her. Use only with headphones. |
| `--no-mic` | Type instead of talking. |
| `--list-devices`, `--mic N` | Pick a microphone. |

While she runs you can type a message, `/yes CODE`, `/no`, `/mute` or `/quit`.

## Things to say

- "20 minute baad paani yaad dila dena"
- "Meri screen dekh ke batao ye error kya hai"
- "Ek bouncing ball ka game banao"
- "Ye baat yaad mat rakhna" (private mode)
- "hindi study routine delete kar do"

## Safety

- Before risky actions (running code, closing windows, typing in a terminal, pressing Enter in most windows, clicking in chat apps,
  forgetting memory) she asks. She needs a short "haan/yes" said **after** her question, or `/yes` plus the 4-digit code shown on screen.
- After a yes, if another window is in front (typing `/yes` leaves the console there), click back into
  the target window within 10 seconds, or the action is cancelled.
- Move the mouse into a screen corner to stop mouse and keyboard control.
- These checks reduce accidents. They are not a sandbox: approved Python runs with your full rights,
  and clicks outside chat apps are only checked by their description, if at all. Read the code on screen before saying yes.
- Screenshots go to Google only when you ask her to look or click.
- Never share `.env`. It holds your keys.

## Layout

```
maya/app.py        wires everything together
maya/live.py       voice session, audio, reconnect, reminders
maya/registry.py   every tool goes through here
maya/safety.py     confirmation gate
maya/memory.py     SQLite memory
maya/brain.py      planning and vision models
maya/tools/        one file per ability
maya/studio/       artifact preview page (this computer only)
skills/            add a folder with SKILL.md to teach her something
tests/             pip install pytest && pytest
```
