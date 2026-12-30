<p align="center">
  <img src="assets/logo.svg" width="96" alt="VEGA logo">
</p>

<h1 align="center">VEGA</h1>
<p align="center"><b>Voice-Enabled General Assistant</b><br>
A personal AI assistant that lives on your Mac, runs on a local model, and calls on a bigger model only when a task needs it.</p>

---

## How it works

```
You ─► Router ─┬─► Local brain  (Qwen 3.5 4B on Ollama, tools on your Mac)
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

### Dashboard

```bash
cd dashboard && npm install
npm run build      # VEGA Core then serves it at http://127.0.0.1:7777
npm run dev        # or: live-reload dev server at http://localhost:5173
```

The dashboard has live chat with streaming replies, local and cloud route badges, tool steps, and Allow/Deny approval cards. It also shows live Mac stats, today's routing split, conversation history, an editable long-term memory, and the list of skills.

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
| *"What does this error say?"* | `look_at_screen`: a screenshot read by Qwen itself (it supports images), so nothing leaves the Mac. Set `VEGA_VISION=cloud` to use the cloud model. macOS asks for Screen Recording once. |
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
| `POST /api/documents/path` | `{"path": "~/Documents/Contracts"}` indexes a file or folder on this Mac |
| `GET /api/documents/search?q=…` | Passages by meaning |
| `DELETE /api/documents/{id}` | Remove a document |
| `PATCH /api/facts/{id}` | `{"text": …}` and/or `{"pinned": true}` |

## Roadmap

- [x] **Phase 1: Core.** Router, local and cloud brains, tools, memory, API
- [x] **Phase 2: Dashboard.** React web UI (Home, Conversations, Memory, Skills)
- [x] **Phase 3: Voice.** "Hey Vega" wake word, Whisper speech-to-text, Kokoro text-to-speech, barge-in
- [x] **Phase 4: Mac app.** Native SwiftUI notch and menu-bar app, ⌥Space HUD, runs Core for you, first-run setup, `.dmg` installer
- [x] **Phase 5: Extended.** Web search, screen vision, document chat, calendar, briefings, memory search

## Project layout

```
core/vega/      Python backend (FastAPI)
  brain.py      routing + local tool loop + streaming events
  router.py     local vs cloud decision
  tools.py      what VEGA can do on your Mac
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
dashboard/      React + Vite web dashboard
mac/            native macOS app (SwiftUI + AppKit): notch, menu bar, Core supervisor, setup
assets/         logo, app icon, menu-bar template icon
```
