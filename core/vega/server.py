"""VEGA Core API: REST for state, one WebSocket for live conversation.

Every connected client (dashboard, Mac app, menu bar) gets every event, so
all surfaces stay in sync. Risky tools broadcast an approval request that
any client can answer.
"""

import asyncio
import os
import threading
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

import psutil
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import briefing, documents, system
from .brain import Brain
from .config import ROOT, load_config
from .voice import VoiceLoop

APPROVAL_TIMEOUT = 180


class Hub:
    def __init__(self):
        self.clients: set[WebSocket] = set()
        self.pending: dict[str, asyncio.Future] = {}
        self.loop: asyncio.AbstractEventLoop | None = None
        self.turn_lock = asyncio.Lock()
        self.state = "idle"  # idle | thinking | deep
        self.listeners: list = []  # in-process subscribers, e.g. the voice loop

    async def broadcast(self, event: dict) -> None:
        for fn in self.listeners:
            try:
                fn(event)
            except Exception:
                pass
        for ws in list(self.clients):
            try:
                await ws.send_json(event)
            except Exception:
                self.clients.discard(ws)

    async def set_state(self, state: str) -> None:
        self.state = state
        await self.broadcast({"type": "state", "state": state})

    # Called from the brain's worker thread.
    def confirm(self, tool: str, detail: str) -> bool:
        if not self.clients:
            return False
        fut = asyncio.run_coroutine_threadsafe(self._ask(tool, detail), self.loop)
        try:
            return fut.result(timeout=APPROVAL_TIMEOUT)
        except Exception:
            return False

    async def _ask(self, tool: str, detail: str) -> bool:
        rid = uuid.uuid4().hex
        fut = self.loop.create_future()
        self.pending[rid] = fut
        await self.broadcast({
            "type": "approval_request",
            "id": rid,
            "tool": tool,
            "detail": detail,
            "timeout": APPROVAL_TIMEOUT,
        })
        try:
            return await fut
        finally:
            self.pending.pop(rid, None)
            await self.broadcast({"type": "approval_closed", "id": rid})

    def resolve(self, rid: str, approved: bool) -> None:
        fut = self.pending.get(rid)
        if fut and not fut.done():
            fut.set_result(bool(approved))


cfg = load_config()
hub = Hub()
brain = Brain(cfg, confirm=hub.confirm)
voice: VoiceLoop | None = None
schedule = briefing.BriefingSchedule(cfg.data_dir / "briefing.txt", cfg.briefing_until)


def _from_thread(coro) -> None:
    asyncio.run_coroutine_threadsafe(coro, hub.loop)


@asynccontextmanager
async def lifespan(_: FastAPI):
    global voice
    hub.loop = asyncio.get_running_loop()
    threading.Thread(target=_safe_warm_up, daemon=True).start()
    voice = VoiceLoop(
        cfg,
        submit=lambda text: _from_thread(run_turn(text, source="voice")),
        on_state=lambda ev: _from_thread(hub.broadcast(ev)),
    )
    hub.listeners.append(voice.on_event)
    if cfg.wake_on_start:
        voice.start()
    yield
    voice.stop()


def _safe_warm_up():
    try:
        brain.warm_up()
    except Exception:
        pass  # Ollama may not be up yet; the first request will report it


app = FastAPI(title="VEGA Core", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"^(https?://(localhost|127\.0\.0\.1)(:\d+)?|tauri://localhost)$",
    allow_methods=["*"],
    allow_headers=["*"],
)


async def run_turn(text: str, source: str = "text") -> None:
    async with hub.turn_lock:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue = asyncio.Queue()

        def work():
            try:
                preface = ""
                # First thing you say to VEGA in the morning gets the briefing first.
                if source == "voice" and cfg.briefing and schedule.due():
                    schedule.mark_done()
                    preface = briefing.compose(cfg.address, cfg.city, brain.memory,
                                               calendar=system.host.has(system.CALENDAR))["text"]
                for ev in brain.respond(text, preface=preface):
                    loop.call_soon_threadsafe(queue.put_nowait, ev)
            except Exception as e:
                loop.call_soon_threadsafe(queue.put_nowait, {"type": "error", "message": str(e)})
            finally:
                loop.call_soon_threadsafe(queue.put_nowait, None)

        await hub.broadcast({"type": "user", "text": text, "source": source, "ts": time.time()})
        await hub.set_state("thinking")
        loop.run_in_executor(None, work)
        while (ev := await queue.get()) is not None:
            if ev["type"] == "route":
                await hub.set_state("deep" if ev["target"] == "cloud" else "thinking")
            await hub.broadcast(ev)
        await hub.set_state("idle")


# ---- WebSocket -------------------------------------------------------------
@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    hub.clients.add(ws)
    await ws.send_json({"type": "hello", **brain.status(), "state": hub.state})
    if voice:
        await ws.send_json(voice.status())
    try:
        while True:
            msg = await ws.receive_json()
            if msg.get("type") == "message" and str(msg.get("text", "")).strip():
                asyncio.create_task(run_turn(str(msg["text"])))
            elif msg.get("type") == "approval":
                hub.resolve(str(msg.get("id")), bool(msg.get("approved")))
    except WebSocketDisconnect:
        pass
    finally:
        hub.clients.discard(ws)


# ---- REST ------------------------------------------------------------------
class FactIn(BaseModel):
    text: str


class FactPatch(BaseModel):
    text: str | None = None
    pinned: bool | None = None


class PathIn(BaseModel):
    path: str


class NoteIn(BaseModel):
    text: str


class NotePatch(BaseModel):
    done: bool


class WakeIn(BaseModel):
    enabled: bool


class AudioIn(BaseModel):
    muted: bool | None = None
    volume: int | None = None
    delta: int | None = None


class SpotifyIn(BaseModel):
    action: str | None = None
    query: str | None = None


@app.get("/api/status")
def status():
    return {**brain.status(), "state": hub.state, "clients": len(hub.clients)}


@app.get("/api/system")
def system_info():
    vm = psutil.virtual_memory()
    disk = psutil.disk_usage("/")
    extra = system.host.stats()
    return {
        "cpu": psutil.cpu_percent(interval=None),
        "memory": {"used": vm.used, "total": vm.total},
        "disk": {"free": disk.free, "total": disk.total},
        "battery": extra.get("battery"),
        "gpu": extra.get("gpu"),
        "temps": extra.get("temps") or {},
        "power_mode": extra.get("power_mode"),
        "host": system.host.info(),
    }


@app.get("/api/messages")
def messages(limit: int = 50):
    return brain.memory.recent_messages(limit)


@app.delete("/api/messages")
def clear_messages():
    brain.memory.clear_messages()
    return {"ok": True}


@app.get("/api/facts")
def facts():
    return brain.memory.facts()


@app.post("/api/facts")
def add_fact(fact: FactIn):
    return {"id": brain.memory.add_fact(fact.text)}


@app.patch("/api/facts/{fact_id}")
def update_fact(fact_id: int, patch: FactPatch):
    """Edit a fact's text and/or pin it (pinned facts are always in the prompt)."""
    if patch.text is None and patch.pinned is None:
        raise HTTPException(400, "Provide text or pinned")
    if patch.text is not None and not brain.memory.update_fact(fact_id, patch.text):
        raise HTTPException(404)
    if patch.pinned is not None and not brain.memory.set_fact_pinned(fact_id, patch.pinned):
        raise HTTPException(404)
    return {"ok": True}


@app.delete("/api/facts/{fact_id}")
def delete_fact(fact_id: int):
    if not brain.memory.delete_fact(fact_id):
        raise HTTPException(404)
    return {"ok": True}


@app.get("/api/documents")
def list_documents():
    return brain.memory.documents()


def _index_in_background(fn, *args) -> None:
    def run():
        try:
            fn(*args)
        except Exception:
            pass  # the failure is recorded on the document row
    threading.Thread(target=run, daemon=True).start()


@app.post("/api/documents")
async def upload_document(request: Request, name: str):
    """Upload one file as the raw request body (?name=lease.pdf); it is indexed in the background."""
    if not brain.embedder:
        raise HTTPException(400, "Document search needs VEGA_EMBED_MODEL")
    if Path(name).suffix.lower() not in documents.SUPPORTED:
        raise HTTPException(415, "PDF or text files only")
    data = await request.body()
    if not data or len(data) > documents.MAX_FILE_BYTES:
        raise HTTPException(413, f"Files must be between 1 byte and {documents.MAX_FILE_BYTES >> 20} MB")
    dest = brain.docs.save_upload(name, data)
    _index_in_background(brain.docs.add_file, dest, Path(name).name)
    return {"status": "indexing", "name": Path(name).name}


def _readable_path(raw: str) -> Path:
    """Resolve a path the dashboard sent; only the home folder and mounted drives may be read."""
    full = os.path.realpath(os.path.expanduser(raw))
    if full.startswith(os.path.realpath(Path.home()) + os.sep):
        return Path(full)
    if full.startswith("/Volumes/"):  # macOS drives
        return Path(full)
    if full.startswith("/media/") or full.startswith("/run/media/") or full.startswith("/mnt/"):  # Linux drives
        return Path(full)
    raise HTTPException(403, "Only files in your home folder or on a mounted drive can be indexed")


@app.post("/api/documents/path")
def add_document_path(body: PathIn):
    """Index a file or folder already on this computer, in the background."""
    if not brain.embedder:
        raise HTTPException(400, "Document search needs VEGA_EMBED_MODEL")
    target = _readable_path(body.path)
    if target.is_dir():
        _index_in_background(brain.docs.add_folder, target)
    elif target.is_file():
        _index_in_background(brain.docs.add_file, target)
    else:
        raise HTTPException(404, f"{body.path} not found")
    return {"status": "indexing", "name": target.name}


@app.get("/api/documents/search")
def search_documents(q: str, k: int = 5):
    return brain.docs.search(q, k=max(1, min(k, 20)))


@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: int):
    doc = brain.memory.document(doc_id)
    if not doc or not brain.memory.delete_document(doc_id):
        raise HTTPException(404)
    # Uploaded copies live in data/documents; files indexed in place are left alone.
    path = Path(doc["path"])
    if path.parent == brain.docs.files_dir.resolve() and path.is_file():
        path.unlink()
    return {"ok": True}


@app.get("/api/notes")
def notes(include_done: bool = False):
    return brain.memory.notes(include_done)


@app.post("/api/notes")
def add_note(note: NoteIn):
    if not note.text.strip():
        raise HTTPException(400, "Note text required")
    return {"id": brain.memory.add_note(note.text)}


@app.patch("/api/notes/{note_id}")
def update_note(note_id: int, patch: NotePatch):
    if not brain.memory.set_note_done(note_id, patch.done):
        raise HTTPException(404)
    return {"ok": True}


@app.delete("/api/notes/{note_id}")
def delete_note(note_id: int):
    if not brain.memory.delete_note(note_id):
        raise HTTPException(404)
    return {"ok": True}


@app.get("/api/tools")
def tools():
    return [
        {
            "name": t.name,
            "description": t.description,
            "needs_confirm": t.needs_confirm,
            "params": {k: {"type": typ, "description": desc} for k, (typ, desc) in t.params.items()},
        }
        for t in brain.tools.tools.values()
    ]


@app.get("/api/briefing")
def get_briefing():
    """Today's briefing: greeting, weather, calendar, to-dos and the spoken text."""
    # Never triggers the macOS calendar prompt; asking VEGA about the calendar does.
    return briefing.compose(cfg.address, cfg.city, brain.memory, calendar=system.host.has(system.CALENDAR))


@app.get("/api/voice")
def voice_status():
    return voice.status()


@app.post("/api/voice/listen")
def voice_listen():
    """Push-to-talk: listen for one command now."""
    voice.push_to_talk()
    return voice.status()


@app.post("/api/voice/wake")
def voice_wake(body: WakeIn):
    voice.set_wake(body.enabled)
    return voice.status()


@app.post("/api/voice/stop")
def voice_stop():
    """Stop talking now."""
    voice.stop_speaking()
    return voice.status()


@app.get("/api/media")
def media_status():
    """Live audio, music playback, and active timer snapshot."""
    return system.media_snapshot()


@app.post("/api/media/audio")
def media_audio(body: AudioIn):
    msg = ""
    if body.muted is not None:
        msg = system.host.set_mute(body.muted)
    elif body.volume is not None:
        msg = system.host.set_volume(body.volume)
    elif body.delta is not None:
        msg = system.host.adjust_volume(body.delta)
    return {"message": msg, **system.media_snapshot()}


@app.post("/api/media/spotify")
def media_spotify(body: SpotifyIn):
    if body.query:
        msg = system.host.media_play(body.query)
    elif body.action:
        msg = system.host.media_control(body.action)
    else:
        raise HTTPException(400, "Provide action or query")
    return {"message": msg, **system.media_snapshot()}


# Built dashboard, served from the same origin when present.
_dist = ROOT / "dashboard" / "dist"
if _dist.is_dir():
    app.mount("/", StaticFiles(directory=_dist, html=True), name="dashboard")


def main():
    import uvicorn

    url = f"http://{cfg.host}:{cfg.port}"
    print("\n  ✦ VEGA Core is running\n")
    print(f"    Dashboard   {url}" + ("" if _dist.is_dir() else "  (not built: cd dashboard && npm run build)"))
    print(f"    Computer    {system.host.os_name} ({system.host.kind})")
    print(f"    Local       {cfg.local_model}")
    print(f"    Cloud       {brain.cloud.label if brain.cloud else 'off'}")
    print(f"    Voice       wake word {'on' if cfg.wake_on_start else 'off'} · \"Hey {cfg.wake_word.title()}\"\n")
    print("  Press Ctrl+C to stop.\n")
    uvicorn.run(app, host=cfg.host, port=cfg.port, log_level="warning")
