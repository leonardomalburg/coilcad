"""Benchmark tool set: the shared tools plus a final `submit` action."""

from coilcad.tools import SCHEMAS as _SHARED, COIL_SCHEMA, PARAMS, call as _call, dumps  # noqa: F401

SUBMIT = {"type": "function", "function": {
    "name": "submit",
    "description": "Final answer. action=design with the coil, or action=clarify with a "
                   "question, or action=infeasible with a reason. Declare which parameters "
                   "the request keeps fixed and any limits, so the result can be checked.",
    "parameters": {"type": "object", "properties": {
        "action": {"enum": ["design", "clarify", "infeasible"]},
        "coil": COIL_SCHEMA,
        "fixed": {"type": "array", "items": {"enum": PARAMS},
                  "description": "parameters that must stay at their CURRENT value. Do not list the parameters the request asks to change."},
        "max_extent_mm": {"type": "number"},
        "target_uH": {"type": "number"},
        "tol_pct": {"type": "number"},
        "message": {"type": "string", "description": "question or reason"}},
        "required": ["action"]}}}

SCHEMAS = _SHARED + [SUBMIT]


def call(name, args, start):
    return _call(name, args, start)
