"""CadQuery model: circular profile swept along a helix.

The helix starts at (R, 0, 0) and rises along +Z. The profile circle is
placed at the helix start in a plane normal to the helix tangent, so the
wire cross-section is a true circle perpendicular to the wire.
"""

import json
import math
from pathlib import Path

import cadquery as cq

from .coil import Coil


def helix_path(coil: Coil, turns: float | None = None, z0: float = 0.0) -> cq.Wire:
    n = coil.turns if turns is None else turns
    return cq.Wire.makeHelix(
        pitch=coil.pitch,
        height=n * coil.pitch,
        radius=coil.mean_dia / 2,
        center=cq.Vector(0, 0, z0),
    )


def _sweep(coil: Coil, path: cq.Wire, profile_dia: float) -> cq.Solid:
    start = path.startPoint()
    tangent = path.tangentAt(0)
    plane = cq.Plane(origin=start, xDir=cq.Vector(0, 0, 1).cross(tangent), normal=tangent)
    solid = (
        cq.Workplane(plane)
        .circle(profile_dia / 2)
        .sweep(cq.Workplane().add(path), isFrenet=True)
        .val()
    )
    return solid


def build(coil: Coil, use_insulation: bool = False) -> tuple[cq.Solid, cq.Wire]:
    """Return (solid, construction helix). Bare conductor by default."""
    path = helix_path(coil)
    dia = coil.outer_wire_dia if use_insulation else coil.wire_dia
    return _sweep(coil, path, dia), path


def turn_clearance(coil: Coil) -> float:
    """Minimum surface distance (mm) between two adjacent turns.

    Adjacent turns are joined end to end, so two full single-turn sweeps
    would always touch at the joint. Instead, a half-turn segment is swept
    and a copy shifted by one pitch is placed directly above it; by the
    screw symmetry of the helix this pair is a piece of two neighbouring
    turns away from any joint. Uses the insulated diameter.
    Returns about 0 if the turns touch or overlap.
    """
    seg = helix_path(coil, turns=0.5)
    a = _sweep(coil, seg, coil.outer_wire_dia)
    b = a.translate(cq.Vector(0, 0, coil.pitch))
    return a.distance(b)


def read_back(solid: cq.Solid, path: cq.Wire) -> dict:
    """Geometry measured on the generated shapes, not taken from the inputs."""
    bb = solid.BoundingBox()
    p0, p1 = path.startPoint(), path.endPoint()
    return {
        "is_valid": solid.isValid(),
        "n_solids": len(cq.Workplane().add(solid).solids().vals()),
        "volume_mm3": solid.Volume(),
        "bbox_mm": {
            "x": [bb.xmin, bb.xmax],
            "y": [bb.ymin, bb.ymax],
            "z": [bb.zmin, bb.zmax],
        },
        "axial_extent_mm": bb.zlen,
        "outer_dia_mm": max(bb.xlen, bb.ylen),
        "helix_rise_mm": p1.z - p0.z,
        "helix_radius_mm": math.hypot(p0.x, p0.y),
        "helix_length_mm": path.Length(),
    }


def export(coil: Coil, out_stem: str | Path, use_insulation: bool = False) -> dict:
    """Write <stem>.step and <stem>.json (editable parameters)."""
    out_stem = Path(out_stem)
    out_stem.parent.mkdir(parents=True, exist_ok=True)
    solid, _ = build(coil, use_insulation)
    step_path = out_stem.with_suffix(".step")
    cq.exporters.export(solid, str(step_path))
    params_path = out_stem.with_suffix(".json")
    params_path.write_text(json.dumps(coil.to_dict(), indent=2), encoding="utf-8")
    return {"step": str(step_path), "params": str(params_path)}


def show(coil: Coil, png: str | Path | None = None, interactive: bool = True,
         title: str = "coilcad") -> None:
    """Optional visual check. Opens a VTK window and/or saves a PNG.

    Uses CadQuery's built-in viewer (cadquery.vis, needs CadQuery >= 2.4).
    Rotate with the left mouse button, zoom with the wheel, close the
    window to continue.
    """
    from cadquery.vis import show as cq_show

    solid, _ = build(coil, use_insulation=False)
    cq_show(solid, title=title,
            screenshot=None if png is None else str(png),
            interact=interactive, roll=0, elevation=-70, azimuth=0)
