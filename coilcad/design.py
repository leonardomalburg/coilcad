"""Direct edit and inverse design.

Both tools work on the analytical model only (no CAD). The verifier is a
separate step that builds the solid and checks the result.
"""

import math

from .coil import Coil, LIMITS, check_schema, min_pitch
from .inductance import estimate, wheeler_uH, MM_PER_INCH

EDITABLE = ("turns", "mean_dia", "wire_dia", "pitch", "insul_dia")
SEARCHABLE = ("turns", "pitch")


# --------------------------------------------------------------------------
# Direct edit
# --------------------------------------------------------------------------
def direct_edit(start: Coil, changes: dict, max_extent: float | None = None) -> dict:
    unknown = [k for k in changes if k not in EDITABLE]
    if unknown:
        return {"status": "error", "errors": [{"code": "UNKNOWN_PARAMETER", "field": k} for k in unknown]}
    if "turns" in changes and float(changes["turns"]) != int(float(changes["turns"])):
        return {"status": "error", "errors": [{"code": "TURNS_NOT_INTEGER", "field": "turns", "value": changes["turns"]}]}

    coil = start.with_changes(**changes)
    errors = check_schema(coil)
    if max_extent is not None and coil.axial_extent > max_extent:
        errors.append({
            "code": "EXTENT_EXCEEDED",
            "field": "axial_extent",
            "value": round(coil.axial_extent, 4),
            "limit": max_extent,
        })
    return {
        "status": "ok" if not errors else "error",
        "coil": coil.to_dict(),
        "changed": sorted(changes),
        "inductance": estimate(coil),
        "errors": errors,
    }


# --------------------------------------------------------------------------
# Inverse design
# --------------------------------------------------------------------------
def _pitch_for_L(coil_n: int, mean_dia: float, L_uH: float) -> float:
    """Invert Wheeler for pitch at fixed N and D. L decreases with pitch."""
    r = mean_dia / 2 / MM_PER_INCH
    l_in = (r * r * coil_n * coil_n / L_uH - 9 * r) / 10
    return l_in * MM_PER_INCH / coil_n


def _score(start: Coil, c: Coil) -> tuple:
    """Objective: fewest changed parameters, then normalized distance."""
    changed = int(c.turns != start.turns) + int(abs(c.pitch - start.pitch) > 1e-9)
    dist = abs(c.turns - start.turns) / start.turns + abs(c.pitch - start.pitch) / start.pitch
    return (changed, round(dist, 9), c.turns)  # last item: deterministic tie-break


def inverse_design(
    start: Coil,
    target_uH: float,
    tol_pct: float,
    adjustable=("turns", "pitch"),
    max_extent: float | None = None,
    turns_range: tuple[int, int] | None = None,
    require_formula_range: bool = True,
    design_margin: float = 0.5,
) -> dict:
    """Find N (integer) and pitch with L in the band, other dimensions fixed.

    For each allowed N the set of valid pitches is an interval:
      lower: turn clearance, Wheeler range (l > 0.8 r), schema limit
      upper: axial extent limit, schema limit
    and since Wheeler's L falls monotonically with pitch, the pitches that
    put L in the band are also an interval, found in closed form. The
    search is therefore exhaustive over the supported domain, not a grid.

    design_margin: the search aims inside +/- tol * design_margin so the
    chosen design does not sit on the edge of the band (rounding, or a
    later change of estimator, would push it out). The verifier still
    accepts the full +/- tol. If nothing fits the inner band, the full
    band is tried before declaring the request infeasible.
    """
    adjustable = tuple(adjustable)
    bad = [a for a in adjustable if a not in SEARCHABLE]
    if bad:
        return {"status": "error", "errors": [{"code": "NOT_SEARCHABLE", "field": f, "searchable": list(SEARCHABLE)} for f in bad]}
    if not adjustable:
        return {"status": "error", "errors": [{"code": "NOTHING_TO_ADJUST"}]}

    out = _search(start, target_uH, tol_pct * design_margin, adjustable,
                  max_extent, turns_range, require_formula_range)
    if out["status"] == "infeasible" and design_margin < 1:
        out = _search(start, target_uH, tol_pct, adjustable,
                      max_extent, turns_range, require_formula_range)
        if out["status"] == "ok":
            out["note"] = "fits only near the edge of the tolerance band"
    out["target_band_uH"] = [round(target_uH * (1 - tol_pct / 100), 5),
                             round(target_uH * (1 + tol_pct / 100), 5)]
    out["search_band_uH"] = out.pop("_band")
    return out


def _search(start, target_uH, tol_pct, adjustable, max_extent, turns_range,
            require_formula_range):
    L_lo = target_uH * (1 - tol_pct / 100)
    L_hi = target_uH * (1 + tol_pct / 100)
    D, d_o = start.mean_dia, start.outer_wire_dia

    if "turns" in adjustable:
        n_lo, n_hi = turns_range or LIMITS["turns"]
    else:
        n_lo = n_hi = start.turns

    candidates, nearest = [], None
    for n in range(n_lo, n_hi + 1):
        p_min = max(min_pitch(D, d_o), LIMITS["pitch"][0])
        if require_formula_range:
            p_min = max(p_min, 0.4 * D / n * 1.000001)  # N p > 0.8 r = 0.4 D
        p_max = LIMITS["pitch"][1]
        if max_extent is not None:
            p_max = min(p_max, (max_extent - d_o) / n)
        p_min = math.ceil(round(p_min * 1000, 6)) / 1000  # 1 um pitch resolution
        p_max = math.floor(round(p_max * 1000, 6)) / 1000
        if "pitch" not in adjustable:
            if not (p_min <= start.pitch <= p_max):
                continue
            p_min = p_max = start.pitch
        if p_min > p_max:
            continue

        # track the closest achievable L, for reporting when nothing fits
        for p in (p_min, p_max):
            c = start.with_changes(turns=n, pitch=p)
            err = abs(wheeler_uH(c) - target_uH)
            if nearest is None or err < nearest[0]:
                nearest = (err, c)

        p_band_lo = _pitch_for_L(n, D, L_hi)
        p_band_hi = _pitch_for_L(n, D, L_lo)
        lo, hi = max(p_min, p_band_lo), min(p_max, p_band_hi)
        if lo > hi:
            continue
        # keep the starting pitch if allowed, otherwise the closest one,
        # rounded inward to 1 um so it stays inside the interval
        p = min(max(start.pitch, lo), hi)
        p_r = round(p, 3)
        if p_r < lo:
            p_r = math.ceil(lo * 1000) / 1000
        if p_r > hi:
            p_r = math.floor(hi * 1000) / 1000
        if not (lo <= p_r <= hi):
            p_r = p
        candidates.append(start.with_changes(turns=n, pitch=p_r))

    domain = {
        "turns": [n_lo, n_hi],
        "adjustable": list(adjustable),
        "max_extent_mm": max_extent,
        "require_wheeler_range": require_formula_range,
    }
    band = [round(L_lo, 5), round(L_hi, 5)]

    if not candidates:
        out = {
            "status": "infeasible",
            "_band": band,
            "domain": domain,
            "proof": "exhaustive: every allowed integer N was checked and the "
                     "feasible pitch interval computed in closed form; none "
                     "reaches the band under the Wheeler model",
        }
        if nearest:
            c = nearest[1]
            out["nearest"] = {"coil": c.to_dict(), "inductance": estimate(c)}
        return out

    best = min(candidates, key=lambda c: _score(start, c))
    return {
        "status": "ok",
        "_band": band,
        "domain": domain,
        "coil": best.to_dict(),
        "inductance": estimate(best),
        "changed": [k for k in ("turns", "pitch") if getattr(best, k) != getattr(start, k)],
        "n_feasible_turn_counts": len(candidates),
        "objective": "fewest changed of (turns, pitch); then |dN|/N0 + |dp|/p0; then smaller N",
    }
