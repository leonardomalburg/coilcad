"""Unit handling at the tool boundary.

Internally lengths are in millimetres and inductance in microhenries.
The tool interface accepts {"value": x, "unit": "..."} or a plain number
(which is then assumed to already be in mm / uH).
"""

LENGTH_TO_MM = {
    "mm": 1.0,
    "cm": 10.0,
    "m": 1000.0,
    "um": 1e-3,
    "in": 25.4,
    "inch": 25.4,
    "mil": 0.0254,
    "thou": 0.0254,
}

INDUCTANCE_TO_UH = {
    "uh": 1.0,
    "µh": 1.0,
    "nh": 1e-3,
    "mh": 1e3,
    "h": 1e6,
}


class UnitError(ValueError):
    pass


def _split(q):
    if isinstance(q, (int, float)):
        return float(q), None
    if isinstance(q, dict):
        return float(q["value"]), q.get("unit")
    if isinstance(q, str):
        s = q.strip().replace(" ", "")
        i = len(s)
        while i > 0 and not (s[i - 1].isdigit() or s[i - 1] == "."):
            i -= 1
        return float(s[:i]), (s[i:] or None)
    raise UnitError(f"cannot read quantity {q!r}")


def to_mm(q):
    value, unit = _split(q)
    if unit is None:
        return value
    key = unit.lower()
    if key not in LENGTH_TO_MM:
        raise UnitError(f"unknown length unit '{unit}'")
    return value * LENGTH_TO_MM[key]


def to_uh(q):
    value, unit = _split(q)
    if unit is None:
        return value
    key = unit.lower().replace("μ", "µ")
    if key not in INDUCTANCE_TO_UH:
        raise UnitError(f"unknown inductance unit '{unit}'")
    return value * INDUCTANCE_TO_UH[key]
