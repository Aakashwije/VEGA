"""Unit tests for embeddings, relevant-fact retrieval, the schema migration and the routing report."""

import sqlite3
import types

import pytest
from vega import router_report, semantic
from vega.config import load_config
from vega.memory import Memory

VOCAB = ["coffee", "tea", "dog", "cat", "sister", "brother", "car", "bike", "python", "swift",
         "colombo", "kandy", "piano", "guitar", "cricket", "football", "vegan", "allergic", "gym", "sleep"]


class KeywordEmbedder:
    """Deterministic stand-in: one dimension per vocabulary word."""

    def __init__(self):
        self.calls = []

    def embed(self, texts, kind="document"):
        self.calls.append((kind, list(texts)))
        return [semantic.normalise([float(w in t.lower()) for w in VOCAB] + [0.01]) for t in texts]


def test_vectors_pack_rank_and_normalise():
    a = semantic.normalise([3.0, 4.0])
    assert [round(x, 3) for x in a] == [0.6, 0.8]
    assert semantic.unpack(semantic.pack(a)) == a
    items = [(1, semantic.normalise([1, 0])), (2, semantic.normalise([0, 1])), (3, semantic.normalise([1, 1]))]
    assert [i for _, i in semantic.rank(semantic.normalise([1, 0.1]), items, 2)] == [1, 3]
    assert semantic.rank(a, [(9, semantic.normalise([1, 0, 0]))], 3) == [], "skips other-model vectors"


def test_embedder_uses_nomic_task_prefixes():
    seen = []
    client = types.SimpleNamespace(embed=lambda **kw: seen.append(kw) or types.SimpleNamespace(
        embeddings=[[1.0, 0.0]] * len(kw["input"])))
    semantic.Embedder(client, "nomic-embed-text").embed(["likes tea"], kind="query")
    semantic.Embedder(client, "mxbai-embed-large").embed(["likes tea"])
    assert seen[0]["input"] == ["search_query: likes tea"]
    assert seen[1]["input"] == ["likes tea"]
    assert semantic.Embedder(client, "x").embed([]) == []


def test_old_database_is_migrated_in_place(tmp_path):
    db = tmp_path / "vega.db"
    con = sqlite3.connect(db)
    con.executescript("""
        CREATE TABLE messages (id INTEGER PRIMARY KEY, ts REAL NOT NULL, role TEXT NOT NULL,
                               content TEXT NOT NULL, route TEXT);
        CREATE TABLE facts (id INTEGER PRIMARY KEY, ts REAL NOT NULL, text TEXT NOT NULL);
        INSERT INTO facts (ts, text) VALUES (1, 'Prefers dark mode');
    """)
    con.commit()
    con.close()

    mem = Memory(db)
    assert mem.facts() == [{"id": 1, "ts": 1.0, "text": "Prefers dark mode", "pinned": 0}]
    assert mem.fact_vectors()[0]["embedding"] is None
    mem.add_message("assistant", "hi", route="local", reason="everyday request")
    assert mem.recent_messages()[0]["reason"] == "everyday request"
    Memory(db)  # reopening doesn't try to add the columns again


def test_editing_a_fact_drops_its_stale_embedding(tmp_memory):
    fid = tmp_memory.add_fact("Drinks coffee")
    tmp_memory.set_fact_embedding(fid, b"\x00" * 8)
    assert tmp_memory.set_fact_pinned(fid, True)
    tmp_memory.update_fact(fid, "Drinks tea")
    [f] = tmp_memory.fact_vectors()
    assert f["embedding"] is None and f["pinned"] == 1
    assert "embedding" not in tmp_memory.facts()[0], "API rows stay JSON-serialisable"
    assert not tmp_memory.set_fact_pinned(999, True)


@pytest.fixture
def brain(tmp_path, monkeypatch):
    from vega import brain as brain_mod

    monkeypatch.setenv("VEGA_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(brain_mod, "make_cloud", lambda cfg: None)
    b = brain_mod.Brain(load_config(), confirm=lambda *_: False)
    b.embedder = KeywordEmbedder()
    return b


FACTS = ["Drinks black coffee", "Has a dog called Rex", "Sister lives in Kandy", "Drives a red car",
         "Codes in Swift", "Plays the piano", "Supports the Sri Lanka cricket team", "Is vegan",
         "Allergic to peanuts", "Goes to the gym at 6am", "Sleeps around midnight", "Rides a bike to work",
         "Learning the guitar", "Lives in Colombo", "Brother plays football", "Drinks tea after lunch",
         "Has a cat called Milo", "Prefers dark mode", "Watches football on Sundays", "Wants to visit Kandy again",
         "Uses Python at work", "Has a sleep tracker"]
FILLER = [f"Has visited city number {i}" for i in range(30)]


def test_small_memory_goes_in_whole(brain):
    for f in FACTS + FILLER[:18]:
        brain.memory.add_fact(f)
    assert len(brain.relevant_facts("anything")) == 40
    assert brain.embedder.calls == [], "no embedding work while memory is small"


def test_large_memory_sends_pinned_safety_and_most_relevant(brain):
    for f in FACTS + FILLER:
        brain.memory.add_fact(f)
    pinned_id = brain.memory.facts()[14]["id"]  # "Brother plays football"
    brain.memory.set_fact_pinned(pinned_id, True)

    chosen = [f["text"] for f in brain.relevant_facts("what should I get my sister in Kandy, she loves the piano?")]
    assert chosen[:3] == ["Is vegan", "Allergic to peanuts", "Brother plays football"], \
        "pinned and safety facts always come first"
    assert {"Sister lives in Kandy", "Plays the piano"} <= set(chosen)
    assert len(chosen) == 3 + 15
    assert all(t.startswith("The user ") for _, ts in brain.embedder.calls[:1] for t in ts)

    # Embeddings are stored, so the next request only embeds the query.
    brain.embedder.calls.clear()
    brain.relevant_facts("coffee?")
    assert brain.embedder.calls == [("query", ["coffee?"])]


def test_falls_back_to_newest_facts_when_embedding_fails(brain):
    for f in FACTS + FILLER:
        brain.memory.add_fact(f)

    def broken(texts, kind="document"):
        raise ConnectionError("ollama down")

    brain.embedder.embed = broken
    assert [f["text"] for f in brain.relevant_facts("coffee")] == ["Is vegan", "Allergic to peanuts", *FILLER[-15:]]


def test_system_prompt_uses_the_query(brain):
    for f in FACTS + FILLER:
        brain.memory.add_fact(f)
    prompt = brain.system_prompt(local=True, query="how is my dog doing?")
    assert "Has a dog called Rex" in prompt and "Has visited city number 0" not in prompt


def test_router_report_pairs_turns_and_flags_router_misses(tmp_memory):
    log = [
        ("what time is it", "local", "everyday request"),
        ("help me plan my week around three deadlines", "cloud", "escalated by local brain"),
        ("refactor my parser so it runs much faster", "cloud", "escalated by local brain"),
        ("analyse this contract for risks", "local", "cloud fallback"),
    ]
    for text, rt, reason in log:
        tmp_memory.add_message("user", text)
        tmp_memory.add_message("assistant", "…", route=rt, reason=reason)
    tmp_memory.add_message("user", "unanswered")

    rows = router_report.turns(tmp_memory, days=30)
    assert [r["text"] for r in rows] == [t for t, _, _ in log]
    s = router_report.summarise(rows)
    assert s["total"] == 4 and s["local"] == 2 and s["cloud"] == 2 and s["fallbacks"] == 1
    assert s["escalated"] == [log[1][0], log[2][0]]
    assert s["missed_by_router"] == [log[1][0]], "'refactor' already routes to the cloud"


def test_address_is_separate_from_the_name(tmp_path, monkeypatch):
    from vega import brain as brain_mod

    monkeypatch.setenv("VEGA_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("VEGA_USER_NAME", "Aakash")
    monkeypatch.setenv("VEGA_ADDRESS", "sir")
    monkeypatch.setattr(brain_mod, "make_cloud", lambda cfg: None)
    b = brain_mod.Brain(load_config(), confirm=lambda *_: False)
    prompt = b.system_prompt(local=True, query="hi")
    assert "Aakash's personal AI assistant" in prompt and "Address the user as sir, the way a butler would, never by their first name" in prompt

    monkeypatch.delenv("VEGA_ADDRESS")
    assert load_config().address == "Aakash", "without VEGA_ADDRESS, VEGA uses the name"
    b = brain_mod.Brain(load_config(), confirm=lambda *_: False)
    assert "never by their first name" not in b.system_prompt(local=True, query="hi")
