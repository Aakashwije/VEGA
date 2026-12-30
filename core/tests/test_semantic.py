"""Unit tests for embeddings, relevant-fact retrieval, the schema migration and the routing report."""

import json
import sqlite3
import types

import pytest
from vega import router_report, semantic
from vega.brain import HISTORY_KEEP, OPENER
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
        INSERT INTO messages (ts, role, content) VALUES (1, 'assistant', 'Done, sir.');
    """)
    con.commit()
    con.close()

    mem = Memory(db)
    assert mem.facts() == [{"id": 1, "ts": 1.0, "text": "Prefers dark mode", "pinned": 0}]
    assert mem.fact_vectors()[0]["embedding"] is None
    old = mem.recent_messages()[0]
    assert old["trace"] == "legacy", "replies from before tool calls were saved are marked"
    mem.add_message("assistant", "hi", route="local", reason="everyday request")
    new = mem.recent_messages()[-1]
    assert new["reason"] == "everyday request" and new["trace"] is None
    Memory(db)  # reopening doesn't try to add the columns again
    assert Memory(db).recent_messages()[-1]["trace"] is None, "and doesn't mark new messages legacy"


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
    note = brain.context_note("how is my dog doing?")
    assert "Has a dog called Rex" in note and "Has visited city number 0" not in note
    fixed = brain.system_prompt()
    assert "Is vegan" in fixed and "Allergic to peanuts" in fixed, "safety facts are always in the fixed part"
    assert "Has a dog called Rex" not in fixed
    assert "Is vegan" not in note, "and aren't repeated in the note"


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
    prompt = b.system_prompt()
    assert "Aakash's personal AI assistant" in prompt and "Address the user as sir, the way a butler would, never by their first name" in prompt

    monkeypatch.delenv("VEGA_ADDRESS")
    assert load_config().address == "Aakash", "without VEGA_ADDRESS, VEGA uses the name"
    b = brain_mod.Brain(load_config(), confirm=lambda *_: False)
    assert "never by their first name" not in b.system_prompt()


def test_prompt_only_grows_between_requests(brain):
    """Ollama reuses its reading of an unchanged prompt start; time and passages go at the end."""
    for f in FACTS:
        brain.memory.add_fact(f)
    for i in range(30):
        brain.memory.add_message("user" if i % 2 == 0 else "assistant", f"message {i}")
    first = brain.history()
    assert first[0] == {"role": "assistant", "content": OPENER}
    assert len(first) == 1 + HISTORY_KEEP, "after a restart, the last few recent messages"
    brain.memory.add_message("user", "message 30")
    second = brain.history()
    assert second[:len(first)] == first and len(second) == len(first) + 1, "the window grows, never shifts"
    assert brain.system_prompt() == brain.system_prompt() and "Now:" not in brain.system_prompt()
    msgs = brain.with_context(second)
    assert msgs[:-2] == second[:-1] and msgs[-1] == second[-1], "earlier messages and the new one untouched"
    assert msgs[-2]["role"] == "system" and msgs[-2]["content"].startswith("Now: ")


class _FakeOllama:
    def __init__(self):
        self.calls = []

    def chat(self, **kw):
        self.calls.append(kw)


def test_past_messages_are_replayed_exactly_as_sent(brain):
    mid = brain.memory.add_message("user", "set a timer for 2 minutes")
    sent = brain.with_context(brain.history(), mid)
    trace = [{"role": "assistant", "content": "", "tool_calls": [
                 {"function": {"name": "set_timer", "arguments": {"minutes": 2}}}]},
             {"role": "tool", "content": "Timer #1 set for 2 min.", "tool_name": "set_timer"}]
    brain.memory.add_message("assistant", "Done, sir.", trace=json.dumps(trace))
    brain.memory.add_message("user", "thanks")
    replay = brain.history()[1:]  # after the opener
    assert replay[:2] == sent[-2:], "the note is replayed before the message it came with"
    assert replay[2:4] == trace, "so are the tool calls, so the model sees 'Done' followed a real call"
    assert replay[4] == {"role": "assistant", "content": "Done, sir."} and replay[-1]["content"] == "thanks"
    assert brain.memory.recent_messages(3)[0]["content"] == "set a timer for 2 minutes", "the note isn't saved"


def test_for_cloud_keeps_only_user_and_assistant_turns():
    from vega.brain import for_cloud

    msgs = [{"role": "assistant", "content": "stray"},
            {"role": "system", "content": "Now: Sunday"}, {"role": "user", "content": "set a timer"},
            {"role": "assistant", "content": "", "tool_calls": [{"function": {"name": "set_timer"}}]},
            {"role": "tool", "content": "Timer set.", "tool_name": "set_timer"},
            {"role": "assistant", "content": "Done."}, {"role": "user", "content": "thanks"}]
    assert for_cloud(msgs) == [
        {"role": "user", "content": "<context>\nNow: Sunday\n</context>\n\nset a timer"},
        {"role": "assistant", "content": "Done."}, {"role": "user", "content": "thanks"}]


def test_old_chat_drops_out_of_history(brain):
    brain.memory.add_message("user", "yesterday's question")
    brain.memory._exec("UPDATE messages SET ts = ts - 86400")
    brain.memory.add_message("user", "today's question")
    assert [m["content"] for m in brain.history()] == [OPENER, "today's question"]


def test_prime_reads_both_modes_and_trims_only_when_long(brain, monkeypatch):
    from vega import brain as brain_mod

    brain.local = fake = _FakeOllama()
    assert brain.prime(force=True)
    assert [c["tools"] for c in fake.calls] == [brain.tools.schemas()]
    assert fake.calls[0]["messages"][-1] == {"role": "assistant", "content": OPENER}
    assert all(c["options"]["num_predict"] == 1 for c in fake.calls)

    brain.memory.add_message("user", "q")
    brain.memory.add_message("assistant", "a")
    assert not brain.prime(), "short history: the next request just extends the last one"

    before = brain.system_prompt()
    brain.memory.add_fact("Prefers tea")
    assert brain.system_prompt() == before, "the instructions stay frozen"
    assert "Prefers tea" in brain.context_note("what should I drink?"), "new facts ride in the note"

    monkeypatch.setattr(brain_mod, "HISTORY_BUDGET", 200)
    for turn in range(10):
        brain.memory.add_message("user", f"question {turn} " + "x" * 30)
        brain.memory.add_message("assistant", f"answer {turn}")
    old_base, calls = brain._history_base, len(fake.calls)
    assert brain.prime(), "long history: read a trimmed window ahead"
    assert brain._history_base > old_base and len(fake.calls) == calls + 1
    assert "Prefers tea" in brain.system_prompt(), "the trimmed window brings the facts up to date"
    primed = fake.calls[-1]["messages"]
    assert primed[1:] == brain.history() and len(brain.history()) <= 1 + HISTORY_KEEP
    brain.memory.add_message("user", "next question")
    assert brain.history()[:-1] == primed[1:], "the next request starts exactly as read ahead"


class _Chunk:
    def __init__(self, content="", tool_calls=None):
        self.message = types.SimpleNamespace(content=content, tool_calls=tool_calls)


def _call(name, **args):
    return types.SimpleNamespace(function=types.SimpleNamespace(name=name, arguments=args))


class _ScriptedOllama:
    """Streams scripted rounds: each a reply text, or a tool call."""

    def __init__(self, *rounds):
        self.rounds = list(rounds)
        self.requests = []

    def chat(self, **kw):
        self.requests.append([dict(m) for m in kw["messages"]])
        step = self.rounds.pop(0)
        if isinstance(step, str):
            words = step.split(" ")
            return iter([_Chunk(w if i == 0 else " " + w) for i, w in enumerate(words)])
        return iter([_Chunk(tool_calls=[step])])


def test_a_false_done_is_never_said_and_the_tool_gets_called(brain, monkeypatch):
    from vega import mac_control

    monkeypatch.setattr(mac_control.timers, "add", lambda secs, label="Timer": {"id": 1, "label": label})
    brain.local = fake = _ScriptedOllama("Done, sir. Timer set.", _call("set_timer", minutes=2), "Done, sir.")
    events = list(brain.respond("set a timer for 2 minutes"))
    said = "".join(e.get("text", "") for e in events if e["type"] == "token")
    assert "Timer set." not in said, "the made-up reply was held back, not shown or spoken"
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["set_timer"]
    assert said.strip() == "Done, sir."
    nudge = fake.requests[1][-1]
    assert nudge["role"] == "system" and "set_timer" in nudge["content"]
    assert "set_timer" in fake.requests[0][-2]["content"], "the note named the tool up front"
    saved = brain.memory.recent_messages(1)[0]
    assert saved["content"] == "Done, sir." and "set_timer" in saved["trace"]


def test_chat_streams_straight_away(brain):
    brain.local = _ScriptedOllama("Good evening, sir.")
    events = list(brain.respond("hello there"))
    assert [e["text"] for e in events if e["type"] == "token"] == ["Good", " evening,", " sir."]


def test_a_repeated_tool_call_isnt_done_twice(brain, monkeypatch):
    from vega import mac_control

    calls = []
    monkeypatch.setattr(mac_control, "adjust_volume", lambda delta: calls.append(delta) or "Volume now 60%.")
    again = _call("adjust_volume", delta=10)
    brain.local = _ScriptedOllama(again, again, again, "never reached")
    events = list(brain.respond("turn the volume up a bit"))
    assert calls == [10], "done once, however often the model asks"
    assert events[-1]["text"] == "Done. Volume now 60%."
