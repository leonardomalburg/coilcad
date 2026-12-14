"""Verifier: builds the solid, reads geometry back and checks the request.

The verifier does not trust the design tool. It takes the proposed coil,
builds it in CadQuery, recovers N, D, pitch and wire diameter from the
generated helix and solid, and recomputes inductance from those
recovered values.

Independence, stated plainly:
  - geometry checks (validity, extent, clearance, read-back) are
    independent of the design tool: they are measured on the CAD solid;
  - the inductance acceptance uses the same Wheeler formula as the
    search, so it checks implementation and constraint handling, not
    physical accuracy. The ring-sum value is reported as a second opinion
    and flagged if it disagrees by more than RING_SUM_WARN_PCT.
"""

import math

from . import cad
from .coil import Coil, MIN_GAP_MM, check_schema
from .inductance import estimate

LEN_TOL_MM = 1e-3
VOLUME_TOL = 0.005
RING_SUM_WARN_PCT = 5.0


def _recover(rb: dict) -> dict:
    """N, D, p, d from the generated helix and solid volume."""
    R = rb["helix_radius_mm"]
    h = rb["helix_rise_mm"]
    s = rb["helix_length_mm"]
    n = math.sqrt(max(s * s - h * h, 0.0)) / (2 * math.pi * R)
    d = 2 * math.sqrt(rb["volume_mm3"] / (math.pi * s))
    return {"turns": n, "mean_dia": 2 * R, "pitch": h / n if n else float("nan"), "wire_dia": d}


def verify(coil: Coil, start: Coil | None = None, request: dict | None = None) -> dict:
    """request may contain:
         fixed:        list of parameter names that must equal start
         expect:       {param: value} for direct edits
         max_extent:   mm
         target_uH, tol_pct
    """
    request = request or {}
    errors, warnings = [], []

    errors += check_schema(coil)
    if errors:
        return {"ok": False, "errors": errors, "warnings": warnings}

    # --- CAD build and read-back -------------------------------------------
    solid, path = cad.build(coil, use_insulation=True)
    rb = cad.read_back(solid, path)
    if not rb["is_valid"]:
        errors.append({"code": "SOLID_INVALID"})
    if rb["n_solids"] != 1:
        errors.append({"code": "NOT_SINGLE_SOLID", "value": rb["n_solids"]})

    expected_vol = math.pi * (coil.outer_wire_dia / 2) ** 2 * coil.wire_length
    vol_err = (rb["volume_mm3"] - expected_vol) / expected_vol
    if abs(vol_err) > VOLUME_TOL:
        errors.append({"code": "VOLUME_MISMATCH", "rel_error": round(vol_err, 5)})

    rec = _recover(rb)
    if abs(rec["turns"] - round(rec["turns"])) > 1e-3 or round(rec["turns"]) != coil.turns:
        errors.append({"code": "READBACK_MISMATCH", "field": "turns", "value": rec["turns"], "expected": coil.turns})
    for f, want in (("mean_dia", coil.mean_dia), ("pitch", coil.pitch), ("wire_dia", coil.outer_wire_dia)):
        if abs(rec[f] - want) > max(LEN_TOL_MM, 1e-3 * want):
            errors.append({"code": "READBACK_MISMATCH", "field": f, "value": round(rec[f], 5), "expected": want})

    clearance = cad.turn_clearance(coil)
    if clearance < MIN_GAP_MM:
        errors.append({"code": "CLEARANCE", "value_mm": round(clearance, 4), "min_mm": MIN_GAP_MM})

    extent = rb["axial_extent_mm"]
    if request.get("max_extent") is not None and extent > request["max_extent"] + LEN_TOL_MM:
        errors.append({"code": "EXTENT_EXCEEDED", "value_mm": round(extent, 4), "limit_mm": request["max_extent"]})

    # --- request constraints -------------------------------------------------
    if start is not None:
        for f in request.get("fixed", []):
            if getattr(coil, f) != getattr(start, f):
                errors.append({"code": "INVARIANT_CHANGED", "field": f,
                               "value": getattr(coil, f), "expected": getattr(start, f),
                               "hint": f"'{f}' was declared fixed but differs from the current "
                                       f"design; if the user asked to change it, remove it "
                                       f"from 'fixed'"})
    for f, want in request.get("expect", {}).items():
        got = getattr(coil, f)
        if (want is None) != (got is None) or (want is not None and abs(got - want) > 5e-4):
            errors.append({"code": "PARAM_MISMATCH", "field": f, "value": got, "expected": want})

    # --- inductance from recovered geometry ---------------------------------
    rec_coil = Coil(turns=round(rec["turns"]), mean_dia=rec["mean_dia"],
                    wire_dia=coil.wire_dia, pitch=rec["pitch"], insul_dia=coil.insul_dia)
    ind = estimate(rec_coil)
    if request.get("target_uH") is not None:
        t, tol = request["target_uH"], request.get("tol_pct", 5.0)
        err_pct = 100 * (ind["L_uH"] - t) / t
        ind["error_vs_target_pct"] = round(err_pct, 3)
        if abs(err_pct) > tol + 1e-9:
            errors.append({"code": "TARGET_MISSED", "L_uH": ind["L_uH"], "target_uH": t,
                           "tol_pct": tol, "error_pct": round(err_pct, 3),
                           "hint": "more turns or smaller pitch raise L" if err_pct < 0
                                   else "fewer turns or larger pitch lower L"})

    if not ind["wheeler_in_range"]:
        warnings.append({"code": "WHEELER_OUT_OF_RANGE", "message": "winding length < 0.8 r; Wheeler error may exceed 1 %"})
    if abs(ind["wheeler_vs_ring_sum_pct"]) > RING_SUM_WARN_PCT:
        warnings.append({"code": "ESTIMATORS_DISAGREE", "pct": ind["wheeler_vs_ring_sum_pct"]})

    return {
        "ok": not errors,
        "errors": errors,
        "warnings": warnings,
        "geometry": {
            "recovered": {k: round(v, 5) for k, v in rec.items()},
            "axial_extent_mm": round(extent, 4),
            "outer_dia_mm": round(rb["outer_dia_mm"], 4),
            "turn_clearance_mm": round(clearance, 4),
            "volume_rel_error": round(vol_err, 6),
            "solid_valid": rb["is_valid"],
        },
        "inductance": ind,
    }
