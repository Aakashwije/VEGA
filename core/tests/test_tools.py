"""Unit tests for VEGA local toolbox, schemas, and approval gating."""

from vega.tools import ESCALATE, Toolbox


def test_toolbox_registers_cloud_escalation_conditionally(tmp_memory):
    tb_local = Toolbox(tmp_memory, confirm=lambda *_: False, cloud_available=False)
    assert ESCALATE not in tb_local.tools

    tb_cloud = Toolbox(tmp_memory, confirm=lambda *_: False, cloud_available=True)
    assert ESCALATE in tb_cloud.tools
    schemas = tb_cloud.schemas()
    assert any(s["function"]["name"] == ESCALATE for s in schemas)


def test_safe_memory_and_note_tools(tmp_memory):
    tb = Toolbox(tmp_memory, confirm=lambda *_: False, cloud_available=False)

    assert "Saved" in tb.call("remember", {"fact": "Drinks black coffee"})
    assert len(tmp_memory.facts()) == 1

    res = tb.call("add_note", {"text": "Test note"})
    assert "#1" in res
    assert "Test note" in tb.call("list_notes", {})
    assert tb.call("complete_note", {"id": 1}) == "Marked done."
    assert tb.call("list_notes", {}) == "No open notes."


def test_datetime_and_system_status_tools(tmp_memory):
    tb = Toolbox(tmp_memory, confirm=lambda *_: False, cloud_available=False)
    assert len(tb.call("get_datetime", {})) > 8
    status = tb.call("system_status", {})
    assert "CPU" in status and "Memory" in status and "Disk" in status


def test_shell_tool_requires_confirmation(tmp_memory):
    seen = []

    def deny(tool, detail):
        seen.append((tool, detail))
        return False

    tb_deny = Toolbox(tmp_memory, confirm=deny, cloud_available=False)
    out = tb_deny.call("run_shell", {"command": "echo secret"})
    assert "declined" in out.lower()
    assert seen == [("run_shell", "command='echo secret'")]

    tb_allow = Toolbox(tmp_memory, confirm=lambda *_: True, cloud_available=False)
    out_ok = tb_allow.call("run_shell", {"command": "echo vega_ci_ok"})
    assert "exit 0" in out_ok
    assert "vega_ci_ok" in out_ok


def test_unknown_tool_returns_error(tmp_memory):
    tb = Toolbox(tmp_memory, confirm=lambda *_: False, cloud_available=False)
    assert "unknown tool" in tb.call("nonexistent_tool", {}).lower()
