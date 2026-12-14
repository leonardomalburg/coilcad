import math
import pytest

from coilcad.coil import Coil, check_schema, min_pitch
from coilcad.inductance import wheeler_uH, ring_sum_uH, wheeler_applicable
from coilcad.units import to_mm, to_uh, UnitError
from coilcad.design import direct_edit, inverse_design


# ---- units ------------------------------------------------------------------
@pytest.mark.parametrize("q,mm", [
    ("0.8 mm", 0.8), ("0.08cm", 0.8), ("31.5 mil", 0.8001), (0.8, 0.8),
    ({"value": 1, "unit": "in"}, 25.4),
])
def test_length_units(q, mm):
    assert to_mm(q) == pytest.approx(mm, rel=1e-3)


def test_inductance_units():
    assert to_uh("3 uH") == 3
    assert to_uh("3000nH") == pytest.approx(3)
    assert to_uh("3 µH") == 3


def test_bad_unit():
    with pytest.raises(UnitError):
        to_mm("3 furlongs")


# ---- geometry ---------------------------------------------------------------
def test_derived_lengths():
    c = Coil(turns=10, mean_dia=16, wire_dia=1.0, pitch=1.6, insul_dia=1.1)
    assert c.helix_rise == pytest.approx(16.0)
    assert c.winding_length == pytest.approx(16.0)
    assert c.axial_extent == pytest.approx(17.1)  # uses insulated diameter


def test_overlap_detected():
    c = Coil(turns=10, mean_dia=16, wire_dia=1.0, pitch=0.9)
    codes = [e["code"] for e in check_schema(c)]
    assert "TURNS_OVERLAP" in codes


def test_min_pitch_is_tight():
    p = min_pitch(16, 1.0)
    assert Coil(10, 16, 1.0, p).axial_gap == pytest.approx(0.05, abs=1e-6)


# ---- inductance -------------------------------------------------------------
def test_wheeler_hand_calculation():
    # r = 0.5 in, l = 1 in, N = 20  ->  0.25*400/(4.5+10) = 6.8966 uH
    c = Coil(turns=20, mean_dia=25.4, wire_dia=0.5, pitch=25.4 / 20)
    assert wheeler_uH(c) == pytest.approx(100 / 14.5, rel=1e-9)


def test_ring_sum_against_rosa_1906():
    """Rosa, Bull. Bureau of Standards 2(2), 1906, worked example:
    10 turns, radius 25 cm, length 1 cm (pitch 0.1 cm), bare wire 0.08 cm.
    Published value: L = 4*pi*a*473.8582 cm = 148.866 uH (1 cm = 1 nH)."""
    c = Coil(turns=10, mean_dia=500.0, wire_dia=0.8, pitch=1.0)
    rosa_uH = 4 * math.pi * 25 * 473.8582 * 1e-3
    assert ring_sum_uH(c) == pytest.approx(rosa_uH, rel=1e-4)
    assert not wheeler_applicable(c)  # short coil: Wheeler is out of range


def test_wheeler_and_ring_sum_agree_for_close_wound_long_coil():
    # long, close wound coil: current-sheet assumption is good
    c = Coil(turns=40, mean_dia=10, wire_dia=0.5, pitch=0.55)
    assert wheeler_uH(c) == pytest.approx(ring_sum_uH(c), rel=0.03)


# ---- design tools -----------------------------------------------------------
START_A = Coil(10, 16.0, 1.0, 1.6)
START_B = Coil(12, 16.0, 0.8, 1.6)


def test_direct_edit_example():
    r = direct_edit(START_A, {"turns": 12, "wire_dia": 0.8})
    assert r["status"] == "ok"
    assert r["coil"]["mean_dia"] == 16.0 and r["coil"]["pitch"] == 1.6
    assert r["inductance"]["L_uH"] == pytest.approx(1.374, abs=1e-3)


def test_direct_edit_rejects_fractional_turns():
    r = direct_edit(START_A, {"turns": 12.5})
    assert r["errors"][0]["code"] == "TURNS_NOT_INTEGER"


def test_direct_edit_extent_conflict():
    r = direct_edit(START_A, {"turns": 20}, max_extent=25)
    assert any(e["code"] == "EXTENT_EXCEEDED" for e in r["errors"])


def test_inverse_3uH():
    r = inverse_design(START_B, 3.0, 5.0, ("turns", "pitch"), max_extent=25)
    assert r["status"] == "ok"
    c = Coil.from_dict(r["coil"])
    assert c.mean_dia == START_B.mean_dia and c.wire_dia == START_B.wire_dia
    assert 2.85 <= wheeler_uH(c) <= 3.15
    assert c.axial_extent <= 25
    assert check_schema(c) == []


def test_inverse_pitch_only_infeasible():
    r = inverse_design(START_B, 3.0, 5.0, ("pitch",), max_extent=25)
    assert r["status"] == "infeasible"
    assert "nearest" in r


def test_inverse_turns_only_keeps_pitch():
    r = inverse_design(START_B, 1.8, 5.0, ("turns",), max_extent=25)
    assert r["status"] == "ok"
    assert r["coil"]["pitch"] == START_B.pitch
    assert r["changed"] == ["turns"]


def test_inverse_unreachable_target():
    r = inverse_design(START_B, 8.0, 5.0, ("turns", "pitch"), max_extent=25)
    assert r["status"] == "infeasible"


def test_tool_treats_null_quantity_as_absent():
    """Found in the first Mistral run: the model sent max_extent={"value": null}."""
    from coilcad import tools
    r = tools.call("inverse_design", {"target": {"value": 1.5, "unit": "uH"}, "tol_pct": 5,
                                      "vary": ["turns"], "max_extent": {"value": None, "unit": "mm"}},
                   START_A)
    assert r["status"] == "ok" and r["domain"]["max_extent_mm"] is None
