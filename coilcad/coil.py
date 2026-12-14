"""Coil schema and derived geometry.

All lengths in mm. Definitions (see docs/METHOD.md):

    turns        N, integer number of full turns
    mean_dia     D, diameter of the helix measured at the wire centreline
    wire_dia     d, bare conductor diameter
    insul_dia    d_o, insulated outer diameter (defaults to d: bare wire)
    pitch        p, axial centreline distance between adjacent turns

    helix_rise      = N * p           axial rise of the centreline helix
    winding_length  = N * p           length used in Wheeler's formula
    axial_extent    = N * p + d_o     overall solid length along the axis

winding_length equals helix_rise here by convention (current-sheet length
of N turns at pitch p). It is kept as a separate quantity because the two
mean different things and another estimator may use another convention.
Straight leads are not modelled.
"""

from dataclasses import dataclass, asdict, replace
import math

# Supported domain. Outside these ranges the tools refuse the design.
LIMITS = {
    "turns": (1, 60),
    "mean_dia": (2.0, 100.0),
    "wire_dia": (0.1, 5.0),
    "pitch": (0.1, 20.0),
}

MIN_GAP_MM = 0.05  # minimum surface-to-surface gap between adjacent turns


@dataclass(frozen=True)
class Coil:
    turns: int
    mean_dia: float
    wire_dia: float
    pitch: float
    insul_dia: float | None = None

    # --- derived quantities -------------------------------------------------
    @property
    def outer_wire_dia(self) -> float:
        return self.insul_dia if self.insul_dia is not None else self.wire_dia

    @property
    def helix_rise(self) -> float:
        return self.turns * self.pitch

    @property
    def winding_length(self) -> float:
        return self.turns * self.pitch

    @property
    def axial_extent(self) -> float:
        return self.helix_rise + self.outer_wire_dia

    @property
    def pitch_angle_rad(self) -> float:
        return math.atan(self.pitch / (math.pi * self.mean_dia))

    @property
    def axial_gap(self) -> float:
        """Screening estimate of the gap between adjacent turns.

        The swept circle is perpendicular to the helix, so its section in an
        axial plane is an ellipse of height d_o / cos(alpha). The gap along
        the axis is therefore p - d_o / cos(alpha). The true minimum surface
        distance is slightly smaller than this; the CAD check measures it.
        """
        return self.pitch - self.outer_wire_dia / math.cos(self.pitch_angle_rad)

    @property
    def wire_length(self) -> float:
        return self.turns * math.hypot(math.pi * self.mean_dia, self.pitch)

    def with_changes(self, **kw) -> "Coil":
        return replace(self, **kw)

    def to_dict(self) -> dict:
        d = asdict(self)
        d["derived"] = {
            "helix_rise_mm": round(self.helix_rise, 4),
            "winding_length_mm": round(self.winding_length, 4),
            "axial_extent_mm": round(self.axial_extent, 4),
            "axial_gap_mm": round(self.axial_gap, 4),
            "wire_length_mm": round(self.wire_length, 3),
        }
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Coil":
        return cls(
            turns=int(d["turns"]),
            mean_dia=float(d["mean_dia"]),
            wire_dia=float(d["wire_dia"]),
            pitch=float(d["pitch"]),
            insul_dia=None if d.get("insul_dia") is None else float(d["insul_dia"]),
        )


def check_schema(coil: Coil) -> list[dict]:
    """Return a list of machine-readable errors (empty list = OK)."""
    errors = []
    for name, (lo, hi) in LIMITS.items():
        v = getattr(coil, name)
        if not (lo <= v <= hi):
            errors.append({
                "code": "OUT_OF_RANGE",
                "field": name,
                "value": v,
                "allowed": [lo, hi],
            })
    if coil.insul_dia is not None and coil.insul_dia < coil.wire_dia:
        errors.append({
            "code": "INSULATION_SMALLER_THAN_WIRE",
            "field": "insul_dia",
            "value": coil.insul_dia,
            "allowed": [coil.wire_dia, None],
        })
    if coil.outer_wire_dia >= coil.mean_dia:
        errors.append({
            "code": "WIRE_TOO_THICK_FOR_DIAMETER",
            "field": "wire_dia",
            "value": coil.outer_wire_dia,
            "allowed": [None, coil.mean_dia],
        })
    if coil.axial_gap < MIN_GAP_MM:
        errors.append({
            "code": "TURNS_OVERLAP",
            "field": "pitch",
            "value": coil.pitch,
            "min_pitch_mm": round(min_pitch(coil.mean_dia, coil.outer_wire_dia), 4),
            "message": "pitch too small for the wire outer diameter",
        })
    return errors


def min_pitch(mean_dia: float, outer_wire_dia: float, gap: float = MIN_GAP_MM) -> float:
    """Smallest pitch that satisfies p - d_o/cos(alpha) >= gap (fixed-point)."""
    p = outer_wire_dia + gap
    for _ in range(20):
        alpha = math.atan(p / (math.pi * mean_dia))
        p = outer_wire_dia / math.cos(alpha) + gap
    return p
