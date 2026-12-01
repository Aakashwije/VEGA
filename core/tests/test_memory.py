"""Unit tests for SQLite-backed long-term memory, messages, and notes."""


def test_messages_roundtrip_and_clear(tmp_memory):
    tmp_memory.add_message("user", "hi")
    tmp_memory.add_message("assistant", "hello", route="local")
    tmp_memory.add_message("user", "deep question")
    tmp_memory.add_message("assistant", "deep answer", route="cloud")

    recent = tmp_memory.recent_messages(limit=2)
    assert [m["content"] for m in recent] == ["deep question", "deep answer"]
    assert recent[1]["route"] == "cloud"

    tmp_memory.clear_messages()
    assert tmp_memory.recent_messages() == []


def test_facts_dedup_update_and_delete(tmp_memory):
    fid1 = tmp_memory.add_fact("Prefers dark mode")
    fid2 = tmp_memory.add_fact("prefers dark mode")
    assert fid1 == fid2
    assert len(tmp_memory.facts()) == 1

    assert tmp_memory.update_fact(fid1, "Prefers obsidian dark mode") is True
    assert tmp_memory.facts()[0]["text"] == "Prefers obsidian dark mode"
    assert tmp_memory.update_fact(fid1, "   ") is False

    assert tmp_memory.delete_fact(fid1) is True
    assert tmp_memory.delete_fact(9999) is False
    assert tmp_memory.facts() == []


def test_notes_lifecycle(tmp_memory):
    nid = tmp_memory.add_note("  Ship enterprise CI  ")
    open_notes = tmp_memory.notes(include_done=False)
    assert len(open_notes) == 1
    assert open_notes[0]["text"] == "Ship enterprise CI"
    assert open_notes[0]["done"] == 0

    assert tmp_memory.complete_note(nid) is True
    assert tmp_memory.notes(include_done=False) == []
    assert len(tmp_memory.notes(include_done=True)) == 1

    # Reopen note
    assert tmp_memory.set_note_done(nid, False) is True
    assert len(tmp_memory.notes(include_done=False)) == 1

    # Delete note
    assert tmp_memory.delete_note(nid) is True
    assert tmp_memory.delete_note(nid) is False
    assert tmp_memory.notes(include_done=True) == []
