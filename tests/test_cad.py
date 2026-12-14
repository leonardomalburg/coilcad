"""CAD checks. Slower (a few seconds): they build real solids."""
import pytest

cq = pytest.importorskip("cadquery")

from coilcad import cad
from coilcad.coil import Coil
from coilcad.verify import verify


def test_solid_valid_and_read_back():
    c = Coil(12, 16.0, 0.8, 1.6)
    solid, path = cad.build(c)
    rb = cad.read_back(solid, path)
    assert rb["is_valid"] and rb["n_solids"] == 1
    assert rb["helix_rise_mm"] == pytest.approx(19.2, abs=1e-6)
    assert rb["helix_radius_mm"] == pytest.approx(8.0, abs=1e-6)
    assert rb["axial_extent_mm"] == pytest.approx(c.axial_extent, abs=0.01)
    assert rb["outer_dia_mm"] == pytest.approx(16.8, abs=0.01)


@pytest.mark.parametrize("pitch", [1.6, 1.1, 0.9])
def test_clearance_matches_screening_rule(pitch):
    c = Coil(12, 16.0, 0.8, pitch)
    assert cad.turn_clearance(c) == pytest.approx(c.axial_gap, abs=0.002)


def test_clearance_zero_when_overlapping():
    assert cad.turn_clearance(Coil(12, 16.0, 0.8, 0.7)) < 1e-6


def test_step_export(tmp_path):
    files = cad.export(Coil(12, 16.0, 0.8, 1.6), tmp_path / "coil")
    text = open(files["step"]).read(2000)
    assert "ISO-10303-21" in text


def test_verifier_catches_changed_invariant():
    start = Coil(12, 16.0, 0.8, 1.6)
    moved = Coil(12, 18.0, 0.8, 1.6)
    res = verify(moved, start, {"fixed": ["mean_dia"]})
    assert not res["ok"]
    assert res["errors"][0]["code"] == "INVARIANT_CHANGED"


def test_verifier_target_missed_has_hint():
    res = verify(Coil(12, 16.0, 0.8, 1.6), None, {"target_uH": 3.0, "tol_pct": 5})
    err = [e for e in res["errors"] if e["code"] == "TARGET_MISSED"][0]
    assert "raise L" in err["hint"]
