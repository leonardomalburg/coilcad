"""Runner plumbing with a scripted fake model (no network)."""
import json
import pytest

pytest.importorskip("cadquery")

from bench import run_llm
from coilcad.llm import LLMConfig
from bench.common import load_fixtures, load_labels
from bench.grade import grade


def _tc(i, name, args):
    return {"id": f"c{i}", "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}


def _script(steps):
    it = iter(steps)
    return lambda *a, **k: {"role": "assistant", "content": None, "tool_calls": [next(it)]}


TASK = {"id": "i01", "start": "B",
        "request": "Reach 3 µH within 5%. Keep mean diameter and wire diameter fixed, "
                   "stay under 25 mm overall, and vary turns or pitch."}
WRONG = {"action": "design", "coil": {"turns": 12, "pitch": 1.6}, "fixed": ["mean_dia", "wire_dia"],
         "max_extent_mm": 25, "target_uH": 3.0, "tol_pct": 5}
RIGHT = {**WRONG, "coil": {"turns": 16, "pitch": 0.928}}


def _cfg(feedback):
    cfg = LLMConfig(model="fake", api_key="test")
    cfg.feedback = feedback
    return cfg


def test_feedback_allows_recovery(monkeypatch):
    monkeypatch.setattr(run_llm, "chat", _script([_tc(1, "submit", WRONG), _tc(2, "submit", RIGHT)]))
    start = load_fixtures()["B"]
    _, log, submits, _ = run_llm.run_task(TASK, start, _cfg(True))
    assert log[0]["result"]["verifier"]["errors"][0]["code"] == "TARGET_MISSED"
    label = load_labels()["i01"]
    assert not grade(submits[0], label, start)["pass"]
    assert grade(submits[-1], label, start)["pass"]


def test_no_feedback_stops_at_first_submit(monkeypatch):
    monkeypatch.setattr(run_llm, "chat", _script([_tc(1, "submit", WRONG), _tc(2, "submit", RIGHT)]))
    _, log, submits, _ = run_llm.run_task(TASK, load_fixtures()["B"], _cfg(False))
    assert len(submits) == 1 and log[0]["result"] == {"received": True}


def test_tool_unit_conversion(monkeypatch):
    monkeypatch.setattr(run_llm, "chat", _script([
        _tc(1, "direct_edit", {"changes": {"wire_dia": {"value": 40, "unit": "mil"}}}),
        _tc(2, "submit", {"action": "clarify", "message": "?"})]))
    _, log, _, _ = run_llm.run_task(TASK, load_fixtures()["B"], _cfg(True))
    assert log[0]["result"]["coil"]["wire_dia"] == pytest.approx(1.016)
