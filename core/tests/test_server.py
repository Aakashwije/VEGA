"""Integration tests for VEGA FastAPI REST & WebSocket endpoints."""

import importlib
import os
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from conftest import install_voice_stub


@pytest.fixture
def client(tmp_path, monkeypatch):
    install_voice_stub()
    monkeypatch.setenv("VEGA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VEGA_CLOUD_PROVIDER", "none")
    monkeypatch.setenv("VEGA_WAKE_WORD_ON_START", "off")

    # Reload server with isolated temp data dir
    sys.modules.pop("vega.server", None)
    server = importlib.import_module("vega.server")
    monkeypatch.setattr(server, "_safe_warm_up", lambda: None)

    with TestClient(server.app) as c:
        yield c

    sys.modules.pop("vega.server", None)
    assert os.path.isdir(tmp_path)


def test_status_and_system_endpoints(client):
    r = client.get("/api/status")
    assert r.status_code == 200
    body = r.json()
    assert "local_model" in body and body["state"] == "idle"

    sys_r = client.get("/api/system")
    assert sys_r.status_code == 200
    s = sys_r.json()
    assert "cpu" in s and "memory" in s and "disk" in s


def test_tools_include_params_schema(client):
    r = client.get("/api/tools")
    assert r.status_code == 200
    tools = {t["name"]: t for t in r.json()}
    assert "run_shell" in tools
    assert tools["run_shell"]["needs_confirm"] is True
    assert "command" in tools["run_shell"]["params"]


def test_facts_crud(client):
    r = client.post("/api/facts", json={"text": "Builds VEGA on Mac"})
    assert r.status_code == 200
    fid = r.json()["id"]

    assert len(client.get("/api/facts").json()) == 1

    r_patch = client.patch(f"/api/facts/{fid}", json={"text": "Builds VEGA with CI"})
    assert r_patch.status_code == 200
    assert client.get("/api/facts").json()[0]["text"] == "Builds VEGA with CI"

    assert client.delete(f"/api/facts/{fid}").status_code == 200
    assert client.delete(f"/api/facts/{fid}").status_code == 404


def test_notes_crud(client):
    r = client.post("/api/notes", json={"text": "Verify PR checks"})
    assert r.status_code == 200
    nid = r.json()["id"]

    assert len(client.get("/api/notes").json()) == 1

    assert client.patch(f"/api/notes/{nid}", json={"done": True}).status_code == 200
    assert client.get("/api/notes").json() == []
    assert len(client.get("/api/notes?include_done=true").json()) == 1

    assert client.delete(f"/api/notes/{nid}").status_code == 200
    assert client.delete(f"/api/notes/{nid}").status_code == 404


def test_websocket_hello_handshake(client):
    with client.websocket_connect("/ws") as ws:
        hello = ws.receive_json()
        assert hello["type"] == "hello"
        assert hello["state"] == "idle"
        voice = ws.receive_json()
        assert voice["type"] == "voice"


def test_briefing_endpoint_never_prompts_for_calendar(client, monkeypatch):
    server = sys.modules["vega.server"]
    seen = {}

    def fake_compose(user, city, memory, request_calendar=False, calendar=True):
        seen["request_calendar"] = request_calendar
        return {"greeting": f"Good morning, {user}.", "date": "x", "text": "Good morning.", "notes": []}

    monkeypatch.setattr(server.briefing, "compose", fake_compose)
    r = client.get("/api/briefing")
    assert r.status_code == 200 and r.json()["text"] == "Good morning."
    assert seen["request_calendar"] is False


def test_system_endpoint_reports_the_host(client, fake_host):
    fake_host.stats = lambda: {"battery": None, "gpu": 12.5, "temps": {"cpu": 50.0}, "power_mode": "MAXN_SUPER"}
    data = client.get("/api/system").json()
    assert data["gpu"] == 12.5 and data["temps"] == {"cpu": 50.0} and data["power_mode"] == "MAXN_SUPER"
    assert data["host"]["kind"] == "mac" and "audio" in data["host"]["capabilities"]


def test_first_voice_turn_of_the_morning_gets_the_briefing(client, monkeypatch):
    import asyncio

    server = sys.modules["vega.server"]
    prefaces = []

    def fake_respond(text, preface=""):
        prefaces.append(preface)
        yield {"type": "done", "route": "local", "text": "ok"}

    monkeypatch.setattr(server.brain, "respond", fake_respond)
    monkeypatch.setattr(server.briefing, "compose", lambda *a, **k: {"text": "Good morning, sir."})
    monkeypatch.setattr(server.schedule, "due", lambda: not prefaces or not prefaces[-1])
    marked = []
    monkeypatch.setattr(server.schedule, "mark_done", lambda: marked.append(1))

    asyncio.run(server.run_turn("what time is it", source="text"))
    asyncio.run(server.run_turn("what time is it", source="voice"))
    asyncio.run(server.run_turn("and the date?", source="voice"))
    assert prefaces == ["", "Good morning, sir.", ""]
    assert marked == [1]


def test_pin_a_fact(client):
    fid = client.post("/api/facts", json={"text": "Allergic to peanuts"}).json()["id"]
    assert client.patch(f"/api/facts/{fid}", json={"pinned": True}).status_code == 200
    assert client.get("/api/facts").json()[0]["pinned"] == 1
    assert client.patch(f"/api/facts/{fid}", json={}).status_code == 400
    assert client.patch("/api/facts/999", json={"pinned": True}).status_code == 404


def test_documents_upload_search_and_delete(client, monkeypatch):
    import time

    from test_semantic import KeywordEmbedder

    server = sys.modules["vega.server"]
    server.brain.embedder = server.brain.docs.embedder = KeywordEmbedder()

    r = client.post("/api/documents?name=lease.txt", content=b"One small cat or dog is allowed.")
    assert r.status_code == 200 and r.json()["status"] == "indexing"
    for _ in range(100):
        docs = client.get("/api/documents").json()
        if docs and docs[0]["status"] != "indexing":
            break
        time.sleep(0.02)
    assert docs[0]["status"] == "ready" and docs[0]["name"] == "lease.txt"

    hits = client.get("/api/documents/search", params={"q": "cat"}).json()
    assert hits[0]["name"] == "lease.txt"

    stored = server.brain.docs.files_dir / "lease.txt"
    assert stored.exists()
    assert client.delete(f"/api/documents/{docs[0]['id']}").status_code == 200
    assert not stored.exists(), "uploaded copies are removed with the document"
    assert client.get("/api/documents").json() == []

    assert client.post("/api/documents?name=photo.heic", content=b"x").status_code == 415
    assert client.post("/api/documents?name=a.txt", content=b"").status_code == 413
    missing = str(Path.home() / "vega-test-definitely-missing")
    assert client.post("/api/documents/path", json={"path": missing}).status_code == 404
    assert client.post("/api/documents/path", json={"path": "/etc"}).status_code == 403
    assert client.post("/api/documents/path", json={"path": "~/../../etc"}).status_code == 403
    assert client.post("/api/documents/path", json={"path": "/media/../etc"}).status_code == 403
    for drive in ("/Volumes/USB/x.pdf", "/media/sir/USB/x.pdf", "/run/media/sir/USB/x.pdf", "/mnt/usb/x.pdf"):
        assert server._readable_path(drive) == Path(drive), drive
    assert client.delete("/api/documents/999").status_code == 404
