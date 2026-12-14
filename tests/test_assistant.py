"""Assistant engine with a scripted fake model (no network)."""
import json

import pytest

pytest.importorskip("cadquery")

from coilcad import assistant, llm
from coilcad.coil import Coil


def _tc(i, name, args):
    return {"id": f"c{i}", "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}


def _script(replies):
    it = iter(replies)
    return lambda *a, **k: next(it)


@pytest.fixture
def session(tmp_path, monkeypatch):
    monkeypatch.setattr(assistant, "PROJECT_DIR", tmp_path)
    return assistant.Session(Coil(12, 16.0, 0.8, 1.6), llm.LLMConfig(model="fake", api_key="test"))


def _run(session, text):
    events = []
    assistant.run_turn(session, text, lambda kind, **d: events.append((kind, d)))
    return events


def test_inverse_then_apply(session, monkeypatch):
    monkeypatch.setattr(llm, "chat", _script([
        {"role": "assistant", "content": "", "tool_calls": [_tc(1, "inverse_design", {
            "target": {"value": 3, "unit": "uH"}, "tol_pct": 5, "vary": ["turns", "pitch"],
            "max_extent": {"value": 25, "unit": "mm"}})]},
        {"role": "assistant", "content": "", "tool_calls": [_tc(2, "apply_design", {
            "coil": {"turns": 16, "pitch": 0.928}, "fixed": ["mean_dia", "wire_dia"],
            "max_extent_mm": 25, "target_uH": 3, "tol_pct": 5})]},
        {"role": "assistant", "content": "Done: 16 turns at 0.928 mm, 2.93 uH."},
    ]))
    events = _run(session, "make it 3 uH within 5 %, keep diameters, max 25 mm")
    kinds = [k for k, _ in events]
    assert kinds == ["step", "result", "step", "verify", "design", "text"]
    assert session.coil.turns == 16 and session.coil.pitch == 0.928
    assert (session.dir / "design_01.step").exists()


def test_rejected_apply_keeps_design(session, monkeypatch):
    monkeypatch.setattr(llm, "chat", _script([
        {"role": "assistant", "content": "", "tool_calls": [_tc(1, "apply_design", {
            "coil": {"turns": 20}, "fixed": ["pitch"], "max_extent_mm": 25})]},
        {"role": "assistant", "content": "That does not fit in 25 mm."},
    ]))
    events = _run(session, "20 turns, keep pitch, max 25 mm")
    assert session.coil.turns == 12
    assert not dict(events)["verify"]["result"]["ok"]
    tool_msgs = [m for m in session.messages if m["role"] == "tool"]
    assert "EXTENT_EXCEEDED" in tool_msgs[0]["content"]
    assert tool_msgs[0]["name"] == "apply_design"  # Mistral wants the tool name


def test_llm_error_is_reported(session, monkeypatch):
    def boom(*a, **k):
        raise llm.LLMError("HTTP 401 from https://api.mistral.ai/v1: Unauthorized")
    monkeypatch.setattr(llm, "chat", boom)
    events = _run(session, "hello")
    assert events[0][0] == "error" and "401" in events[0][1]["text"]
    assert [m["role"] for m in session.messages] == ["system"]
