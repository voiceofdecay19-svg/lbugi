# ◈ HEXED
### Your personal voice AI — hears, sees, and runs your computer

Hexed is a real-time voice assistant for Windows, macOS and Linux. Gemini Live handles the
conversation and tool-calling; free OpenRouter models (with Gemini as fallback) do the background thinking.
The UI uses the **NEXUS UI** look (holographic glass panels, gauges, hex status grid, scope-style waveform) rebuilt natively
in PyQt6, over a live, GPU-free port of the *Star Panel Tunnel* shader that speeds up when Hexed talks, shifts pink while
it thinks, and goes red when muted.

## Quick start

### Windows HEXED desktop app

1. Install Python 3.10 or newer and Git.
2. In PowerShell, run `git clone https://github.com/voiceofdecay19-svg/lbugi.git`, then `cd lbugi`.
3. Double-click `Run-HEXED.bat`. HEXED opens in its own desktop window; no browser or web server is needed.

In the **Conversation** tab, choose a provider, paste its API key into the key field, and click **SAVE KEY**. On Windows, keys are encrypted for your Windows account. The selected provider and key are remembered. Ollama does not require an API key.

This is the lightweight HEXED desktop interface. To start the existing voice-enabled desktop application instead, follow the setup instructions below.

```bash
cd hexed
pip install -r requirements.txt     # or: python setup.py (also installs the browser engine)
playwright install chromium
python main.py
```

First launch asks for a **Gemini API key** (required) and an **OpenRouter key** (optional). Python 3.11+.
Keys live in `config/api_keys.json`; never share that file.

## Screens

Switch with the tabs in the header or **F1 / F2 / F3** (or just ask: "show me the system monitor").

- **HUD** — the main view: glass-blob avatar over the tunnel, system gauges, log, mic monitor, command box with quick chips.
- **DATA** — drop a CSV / Excel / JSON file and say "analyse this". Hexed profiles it and opens animated KPI counters, a chart you can flip between histogram / trend / top values / share, column stats, auto-written insights, a correlation heat-map and a preview. Click a column or use the dropdown to re-chart it; hover charts for exact values.
- **SYSTEM** — live CPU / memory / network history, storage bars and the busiest processes.

## If Hexed doesn't answer when you talk

The **MIC INPUT** panel (right side) shows exactly what Hexed's microphone stream hears:

- **Green wave moves when you speak** → the mic is fine. If there's still no answer, the link is the problem: check the `LNK` hex / header (needs to be ONLINE).
- **Flat wave / "NO AUDIO" / "silent for 10s+"** → Hexed is listening to the wrong device. Pick your real mic in the dropdown (it applies instantly and is remembered).
- **Amber "HEXED IS TALKING"** → mic is intentionally paused while he speaks, to avoid hearing himself.
- Quiet mic? Add `"mic_gain": 3` to `config/api_keys.json`.
- No UI needed for a raw check: `python main.py --mic-test` lists inputs and shows a live level meter (`--mic-test 3` tests device 3).

## What Hexed can do

| Area | Tools |
|---|---|
| Voice & memory | real-time conversation, long-term memory (`memory/long_term.json`), say goodbye to quit |
| Computer | open apps, volume/brightness/windows/tabs/dark mode/lock/sleep, shutdown & restart (15 s, say "cancel shutdown") |
| Eyes | screen and webcam vision |
| Hands | mouse/keyboard control, find-and-click by description, browser automation (Playwright) |
| Files | list/move/copy/rename/read/find, delete → trash, desktop tidy-up, drag a file into the panel and say what to do |
| Code | write/edit/explain/run one file; `dev_agent` builds a whole project, installs deps, runs, self-fixes |
| Web | search + summary, product comparison, weather, flights, YouTube (play/summarize) |
| Life | reminders, WhatsApp/Telegram messages, Steam & Epic updates (scheduled too) |
| Agent | multi-step goals planned and executed across tools (`agent_task`) |

Everything Hexed creates goes in `Documents/Hexed/`.

## Make it yours

- **Personality:** edit `core/prompt.txt`. Hexed talks like Jarvis and calls you `sir`; set `"call_me": "boss"` (or `""` for no title) in `config/api_keys.json`.
- **Personality (cont.):** **Voice:** set `"voice": "Charon"` (any Gemini voice) in `config/api_keys.json`.
- **Models:** Google keeps retiring Live previews. Hexed tries `gemini-3.8-live`, then 3.1, then 2.5 native
  audio until one connects. Pin one with `"live_model": "..."`; change the text models with `"text_models": [...]`.
- **Fonts:** NEXUS uses Orbitron, JetBrains Mono and Exo 2. Drop their `.ttf` files into a `fonts/` folder next to `main.py` and Hexed loads them (otherwise it falls back to Segoe UI / Consolas).
- **Tunnel look:** constants at the top of `tunnel.py` (colours, speed, panel density). Internal render height is in `ui.py` (`TunnelAnimator(height=150)`); lower it if CPU use bothers you.
- **Add a tool:** write `actions/foo.py`, add a declaration in `actions/declarations.py` and a line in `actions/registry.py`.

## Notes

- Messaging drives the desktop app blindly (search → paste → enter). Hexed confirms ambiguous targets, but check important chats.
- Reminders fire while Hexed is running; missed ones fire at next launch.
- `agent_task`, `dev_agent` and `flight_finder` run in the background and Hexed announces the result.
- Windows: brightness works on laptop panels only. Linux: install `brightnessctl`, `wmctrl`, `xdotool`-style helpers for the matching features.

## Credits & license

Built on **MARK XXXIX-OR by FatihMakes** (Creative Commons BY-NC 4.0). The tunnel background is a Python port of
Originkit's *Star Panel Tunnel*. The interface styling is inspired by **NEXUS UI** by forcetrainer (PolyForm Noncommercial 1.0.0) and by **Liquid Glass Components** by Jaume Cortés Monzón (MIT); the avatar follows the *AI blob warp* idea. All of it is re-implemented natively in PyQt6 without their code. Because of the upstream licence, Hexed is **personal / non-commercial use only**.
