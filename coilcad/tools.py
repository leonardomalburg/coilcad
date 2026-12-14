"""Tool definitions shared by the assistant app and the benchmark.

Quantities cross the tool boundary as {"value": x, "unit": "mm"}, so unit
handling is explicit and logged. Integers (turns) are plain numbers.
All tools work on the coil passed in; none of them changes it.
"""

import json

from .coil import Coil
from .design import direct_edit, inverse_design
from .inductance import estimate
from .units import to_mm, to_uh, UnitError

QTY = {
    "type": "object",
    "properties": {"value": {"type": "number"}, "unit": {"type": "string"}},
    "required": ["value", "unit"],
}
PARAMS = ["turns", "mean_dia", "wire_dia", "pitch", "insul_dia"]

COIL_SCHEMA = {
    "type": "object",
    "description": "lengths in mm",
    "properties": {
        "turns": {"type": "integer"}, "mean_dia": {"type": "number"},
        "wire_dia": {"type": "number"}, "pitch": {"type": "number"},
        "insul_dia": {"type": ["number", "null"]}},
}

SCHEMAS = [
    {"type": "function", "function": {
        "name": "get_design",
        "description": "Return the current coil parameters (mm) and its estimated inductance.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "direct_edit",
        "description": "Preview explicit parameter changes on the current coil. Unchanged "
                       "parameters keep their value. Does not change the design.",
        "parameters": {"type": "object", "properties": {
            "changes": {"type": "object", "properties": {
                "turns": {"type": "integer"},
                "mean_dia": QTY, "wire_dia": QTY, "pitch": QTY, "insul_dia": QTY}},
            "max_extent": QTY},
            "required": ["changes"]}}},
    {"type": "function", "function": {
        "name": "inverse_design",
        "description": "Search integer turns and/or pitch for a target inductance, all other "
                       "parameters fixed. Returns status ok (with a coil) or infeasible "
                       "(with the nearest coil). Does not change the design.",
        "parameters": {"type": "object", "properties": {
            "target": QTY,
            "tol_pct": {"type": "number"},
            "vary": {"type": "array", "items": {"enum": ["turns", "pitch"]}},
            "max_extent": QTY},
            "required": ["target", "tol_pct", "vary"]}}},
]


def _mm(q):
    """Optional length. None or {"value": null} both mean "not given"."""
    if q is None or (isinstance(q, dict) and q.get("value") is None):
        return None
    return to_mm(q)


def call(name: str, args: dict, coil: Coil) -> dict:
    """Run one tool on `coil`. Errors come back as data, never raise."""
    try:
        if name == "get_design":
            return {"coil": coil.to_dict(), "inductance": estimate(coil)}
        if name == "direct_edit":
            ch = {k: (v if k == "turns" else _mm(v)) for k, v in (args.get("changes") or {}).items()
                  if v is not None and not (k == "insul_dia" and _mm(v) is None)}
            return direct_edit(coil, ch, max_extent=_mm(args.get("max_extent")))
        if name == "inverse_design":
            return inverse_design(coil, to_uh(args["target"]), float(args["tol_pct"]),
                                  args.get("vary", []), max_extent=_mm(args.get("max_extent")))
        return {"status": "error", "errors": [{"code": "UNKNOWN_TOOL", "name": name}]}
    except (UnitError, KeyError, TypeError, ValueError) as e:
        return {"status": "error", "errors": [{"code": "BAD_ARGUMENTS", "message": str(e)}]}


def coil_from_args(d: dict | None, base: Coil) -> Coil:
    """Coil from a (possibly partial) dict; missing fields come from base."""
    merged = {**base.to_dict(), **(d or {})}
    merged.pop("derived", None)
    return Coil.from_dict(merged)


def dumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, default=str)
