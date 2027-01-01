<p align="center">
  <img src="assets/logo.svg" width="96" alt="VEGA logo">
</p>

<h1 align="center">VEGA</h1>
<p align="center"><b>Voice-Enabled General Assistant</b><br>
A personal AI assistant that lives on your Mac, Ubuntu PC or NVIDIA Jetson, runs on a local model, and calls on a bigger model only when a task needs it.</p>

---

## How it works

```
You ─► Router ─┬─► Local brain  (Qwen 3.5 4B on Ollama, tools on your computer)
               │        └─ can hand off ─┐
               └────────────────────────► Cloud brain (Claude / any OpenAI-compatible API)
```

- **Local first.** Everyday requests (time, apps, system status, notes, memory, shell commands) run on Qwen through Ollama, free and private.
- **Deep thinking on demand.** Long, coding or design-heavy requests go to the cloud model. The local model can also escalate on its own.
- **Override.** Start a message with `/think` to force the cloud model, or `/local` to keep it on Qwen.
- **Safe by default.** Shell commands always ask for approval first.
- **Long-term memory.** Facts about you, notes and conversation history are stored in SQLite under `data/`.

## Quick start

```bash
# 1. Local models (the second powers memory and document search, ~270 MB)
ollama pull qwen3.5:4b
ollama pull nomic-embed-text

# 2. Python env
python3 -m venv .venv
.venv/bin/pip install -r core/requirements.txt

# 3. Config
cp .env.example .env        # set your name, and a cloud provider when ready

# 4a. Chat in the terminal
cd core && ../.venv/bin/python -m vega chat

# 4b. …or run the API server (dashboard + Mac app connect here)
cd core && ../.venv/bin/python -m vega      # http://127.0.0.1:7777
```

### Mac app

```bash
cd mac && ./Scripts/make-dmg.sh      # → mac/build/VEGA-<version>.dmg
```

Open the disk image and drag **VEGA** to Applications. The first time, right-click VEGA → **Open**: the app is signed ad hoc, not notarized.

VEGA.app starts VEGA Core for you, restarts it if it crashes and stops it when you quit, so you no longer need a terminal. It runs Core from the repo it was built in (override with `VEGA_HOME`). On first launch a setup window checks each piece and offers a one-click fix:

| Check | Fix |
|---|---|
| VEGA folder | Choose the repo folder (needs `core/` and `.venv/`) |
| VEGA Core | Start / restart, open the log (`data/logs/core.log`) |
| Ollama | Start it, or link to the download |
| Local model | `ollama pull` the model from `.env` |
| Voice models | Runs `voice-setup` (~300 MB) |
| Microphone | Asks macOS for access |

Turn on **Open VEGA at login** there to have it always running. Reopen the window any time from the menu bar: **Setup & Status…** (⌘,).

Because Core runs as VEGA.app's child, macOS asks for microphone, screen and automation access in VEGA's name, once. If Core is already running (for example from a terminal), the app just connects to it.

### Ubuntu and NVIDIA Jetson

VEGA runs on Ubuntu 22.04 or newer (x86-64 or ARM64) and on NVIDIA Jetson boards with JetPack 6, including the Jetson Orin Nano Super. One script sets everything up:

```bash
git clone https://github.com/Aakashwije/VEGA.git && cd VEGA
./scripts/install-linux.sh             # add --kiosk to open VEGA full screen at login
```

It installs, skipping anything already there:

| Step | What |
|---|---|
| System packages | PortAudio, espeak-ng, playerctl, notify-send, xclip / wl-clipboard, gnome-screenshot (apt, asks first) |
| Python | A `.venv` on Python 3.12+. JetPack 6 ships 3.10, so it fetches 3.12 with `uv` |
| Ollama | From ollama.com. On a Jetson that's the CUDA build, so Qwen runs on the GPU. Then pulls the models in `.env` |
| Dashboard | Built with your Node 20+, or an official Node LTS downloaded into `data/tools` (checksum-checked) |
| Voice | `voice-setup` (Kokoro and Whisper models) |
| Start-up | A systemd user service that starts Core with your desktop and restarts it if it stops, plus a VEGA entry in the apps menu |

```bash
systemctl --user status vega          # is it running?
journalctl --user -u vega -f          # follow the log
./scripts/vega-kiosk.sh               # full-screen touch view (--window for the full dashboard)
./scripts/install-linux.sh --uninstall
```

**What works on Linux.** VEGA offers only the tools your computer can use, so the local model never tries one that can't work:

| macOS | Linux |
|---|---|
| Volume and mute | PipeWire (`wpctl`), PulseAudio (`pactl`) or ALSA (`amixer`) |
| Spotify | `playerctl`: Spotify if it's open, or whatever is playing (a browser tab, VLC). There's no Spotify app for ARM64, so on a Jetson "play …" opens the Spotify web player |
| Open / quit apps | The apps in your menu (`.desktop` entries), launched with `gtk-launch` |
| Notifications, clipboard, screenshots, lock, dark mode | `notify-send`, `wl-clipboard`/`xclip`, `grim`/`scrot`/`gnome-screenshot`, `loginctl`, `gsettings` |
| Apple Reminders | A to-do plus a timer that notifies you when it's due |
| Apple Calendar | Not yet: the briefing leaves the calendar out |
| `say` fallback voice | `espeak-ng` |

Without a display (`--headless`), the desktop tools are left out and Core starts at boot.

**Jetson Orin Nano Super.**
- **System card:** the dashboard and `system_status` show GPU load, CPU and GPU temperatures and the power mode.
- **Power mode:** `./scripts/install-linux.sh --max-power` switches to MAXN SUPER for the fastest replies.
- **Speed:** Qwen 3.5 4B and the embedding model run on the GPU. Whisper and Kokoro run on the 6 CPU cores. Speech recognition can move to the GPU with `VEGA_STT_DEVICE=cuda`, but only if CTranslate2 was built with CUDA (the pip wheels for ARM64 are CPU-only).

### Dashboard

```bash
cd dashboard && npm install
npm run build      # VEGA Core then serves it at http://127.0.0.1:7777
npm run dev        # or: live-reload dev server at http://localhost:5173
```

It adapts to its screen:
- **Phones** get a bottom tab bar.
- **Tablets and 7" touchscreens** get an icon rail.
- **Touch screens** get larger tap targets.
- **Kiosk view:** `http://127.0.0.1:7777/?kiosk=1` is a full-screen, touch-first view for a dedicated screen. It has a big orb (tap to talk, tap again to interrupt), the clock, live stats, approval cards and one-tap actions (briefing, weather, music, volume, "Hey Vega").

The dashboard has live chat with streaming replies, local and cloud route badges, tool steps, and Allow/Deny approval cards. It also shows live system stats (GPU and temperatures on a Jetson), today's routing split, conversation history, an editable long-term memory, and the list of skills.

### Voice

```bash
cd core && ../.venv/bin/python -m vega voice-setup   # one-time, ~270 MB of models
```

Restart Core, open the dashboard, and either:
- **click the mic** (push-to-talk) and speak a command, or
- **turn on "Hey Vega"** (top right) and say *"Hey Vega, what time is it?"*. If you say only *"Hey Vega"*, it chimes and waits for your command.

VEGA answers out loud in a British voice (Kokoro `bm_george`). It starts speaking as soon as the first sentence is ready. Talk over it to interrupt. After it finishes, you have a few seconds to reply without saying the wake word again.

macOS will ask for microphone access for your terminal the first time. Barge-in works best with headphones. On speakers, VEGA raises its threshold so it doesn't interrupt itself.

| Part | Engine | Runs |
|---|---|---|
| Wake word | Short speech bursts are transcribed and matched against "Vega" | local |
| Speech-to-text | faster-whisper `base.en` (int8) | local, ~0.4 s |
| Text-to-speech | Kokoro (int8 ONNX); macOS `say` as fallback | local |

### Knowledge and the web

| Ask | What happens |
|---|---|
| *"Who won last night?"*, *"latest news"* | `web_search`: no API key. Engines are tried in order (`VEGA_SEARCH`, default DuckDuckGo → Google → Yahoo). `read_webpage` pulls a page's main text and never fetches local or private addresses. |
| *"Will it rain?"*, *"What's on tomorrow?"* | `weather` (Open-Meteo, free; home city `VEGA_CITY`) and `calendar` (Apple Calendar via EventKit; macOS asks once). |
| *"Hey Vega, …"* first thing in the morning | VEGA gives the **briefing** first (weather, what's left on your calendar, to-dos), once a day before `VEGA_BRIEFING_UNTIL`. Also on the dashboard's **Today** card. |
| *"What does this error say?"* | `look_at_screen`: a screenshot read by Qwen itself (it supports images), so nothing leaves your computer. Set `VEGA_VISION=cloud` to use the cloud model. macOS asks for Screen Recording once. |
| *"What's the notice period in my lease?"* | Drop PDFs or text files (or a folder path) on the dashboard's **Documents** page. Passages that match a question go straight into VEGA's context. Everything stays local. |

**Memory that scales.** Up to 40 facts all go into the prompt. Beyond that, VEGA includes pinned facts (📌 on the Memory page), safety facts (allergies, diet, medication) and the 15 most relevant to what you asked.

**Routing report.** `python -m vega router-report` shows how requests were routed and lists those the local model had to escalate that the router still sends local. Add their key words to `DEEP_HINTS` in `router.py`.

### Adding the cloud brain

In `.env`:

```bash
VEGA_CLOUD_PROVIDER=anthropic
VEGA_CLOUD_MODEL=claude-sonnet-5-5
ANTHROPIC_API_KEY=sk-ant-...
```

Any OpenAI-compatible provider (OpenAI, Groq, OpenRouter) works with `VEGA_CLOUD_PROVIDER=openai`, `OPENAI_API_KEY`, and `VEGA_CLOUD_BASE_URL`.

## API

| Endpoint | |
|---|---|
| `WS /ws` | Live conversation. Send `{"type":"message","text":"…"}`. Receive `route`, `token`, `tool_call`, `tool_result`, `approval_request`, `state` and `done` events. Answer approvals with `{"type":"approval","id":"…","approved":true}` |
| `GET /api/status` | Models and current state |
| `GET /api/system` | CPU, memory, disk, battery |
| `GET /api/messages` | Conversation history |
| `GET/POST/DELETE /api/facts` | Long-term memory |
| `GET /api/notes` | Notes and to-dos |
| `GET /api/tools` | Available skills |
| `GET /api/voice` | Voice state |
| `POST /api/voice/listen` | Push-to-talk: listen for one command |
| `POST /api/voice/wake` | `{"enabled": true}` turns the "Hey Vega" wake word on |
| `POST /api/voice/stop` | Stop speaking |
| `GET /api/briefing` | Today's greeting, weather, calendar, to-dos and spoken text |
| `GET /api/documents` | Indexed documents and their status |
| `POST /api/documents?name=…` | Upload a file as the raw body; indexed in the background |
| `POST /api/documents/path` | `{"path": "~/Documents/Contracts"}` indexes a file or folder on this computer |
| `GET /api/documents/search?q=…` | Passages by meaning |
| `DELETE /api/documents/{id}` | Remove a document |
| `PATCH /api/facts/{id}` | `{"text": …}` and/or `{"pinned": true}` |

## Roadmap

- [x] **Phase 1: Core.** Router, local and cloud brains, tools, memory, API
- [x] **Phase 2: Dashboard.** React web UI (Home, Conversations, Memory, Skills)
- [x] **Phase 3: Voice.** "Hey Vega" wake word, Whisper speech-to-text, Kokoro text-to-speech, barge-in
- [x] **Phase 4: Mac app.** Native SwiftUI notch and menu-bar app, ⌥Space HUD, runs Core for you, first-run setup, `.dmg` installer
- [x] **Phase 5: Extended.** Web search, screen vision, document chat, calendar, briefings, memory search
- [x] **Phase 6: Linux.** Ubuntu and NVIDIA Jetson support, installer and service, responsive dashboard and kiosk view

## Project layout

```
core/vega/      Python backend (FastAPI)
  brain.py      routing + local tool loop + streaming events
  router.py     local vs cloud decision
  tools.py      what VEGA can do, offered per what the computer supports
  system/       the computer VEGA runs on: macos.py, linux.py, jetson.py
  llm_cloud.py  pluggable cloud providers
  memory.py     SQLite: messages, facts, notes
  server.py     REST + WebSocket API
  cli.py        terminal chat
  web.py        web search and page reading
  briefing.py   calendar, weather, morning briefing
  vision.py     screen capture → vision model
  semantic.py   embeddings and similarity search
  documents.py  document indexing and search
  voice/        mic + VAD, Whisper STT, Kokoro TTS, wake word & barge-in loop
dashboard/      React + Vite web dashboard (responsive, with a touch kiosk view)
mac/            native macOS app (SwiftUI + AppKit): notch, menu bar, Core supervisor, setup
scripts/        install-linux.sh, vega-kiosk.sh, ci.sh
assets/         logo, app icon, menu-bar template icon
```
