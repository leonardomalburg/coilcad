"""Command line interface.

Examples:
  python -m coilcad estimate --coil examples/start_A.json
  python -m coilcad edit   --start examples/start_A.json --set turns=12 --set wire_dia=0.8mm --out out/edit
  python -m coilcad design --start examples/start_B.json --target 3uH --tol 5 --vary turns,pitch --max-extent 25mm --out out/design
  python -m coilcad verify --coil out/design.json --start examples/start_B.json --fixed mean_dia,wire_dia --max-extent 25mm --target 3uH --tol 5

Output is formatted tables; put --json before the command for raw JSON
(python -m coilcad --json design ...). Start the full-screen app with: python -m coilcad

Add --show to any command to open a 3D view, or --png file.png to save a picture.
"""

import argparse
import json
import sys
from pathlib import Path

from .coil import Coil
from .design import direct_edit, inverse_design
from .inductance import estimate
from .units import to_mm, to_uh
from .verify import verify

LENGTH_FIELDS = {"mean_dia", "wire_dia", "pitch", "insul_dia"}


def _load(path) -> Coil:
    return Coil.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))


def _print(obj):
    print(json.dumps(obj, indent=2))


def _out(a, obj, pretty):
    """Raw JSON with --json, otherwise the formatted view."""
    if a.json:
        _print(obj)
    else:
        pretty()


def _parse_set(items):
    changes = {}
    for item in items or []:
        key, _, val = item.partition("=")
        key = key.strip()
        if key == "turns":
            changes[key] = int(val)
        elif key in LENGTH_FIELDS:
            changes[key] = to_mm(val)
        else:
            changes[key] = val  # rejected later as UNKNOWN_PARAMETER
    return changes


def _view(coil_dict, a):
    """Draw the coil if the user asked for it (--show and/or --png)."""
    if getattr(a, "show", False) or getattr(a, "png", None):
        from . import cad
        cad.show(Coil.from_dict(coil_dict), png=a.png, interactive=a.show)


def _add_view_args(p):
    p.add_argument("--show", action="store_true", help="open a 3D view of the coil")
    p.add_argument("--png", help="save a picture of the coil to this file")


def _export(coil_dict, out):
    if out:
        from . import cad  # CadQuery import is slow; only load when needed
        return cad.export(Coil.from_dict(coil_dict), out)
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(prog="coilcad")
    ap.add_argument("--json", action="store_true", help="print raw JSON instead of tables")
    sub = ap.add_subparsers(dest="cmd")

    p = sub.add_parser("app", help="full-screen app with the Mistral assistant (default)")
    p.add_argument("--start", default=None, help="start coil .json (default: examples/start_B.json)")
    p.add_argument("--model", help="override MISTRAL_MODEL")
    p.add_argument("--offline", action="store_true", help="no LLM; slash commands only")

    p = sub.add_parser("estimate", help="inductance of a coil")
    p.add_argument("--coil", required=True)
    _add_view_args(p)

    p = sub.add_parser("edit", help="direct parameter edit")
    p.add_argument("--start", required=True)
    p.add_argument("--set", action="append", help="param=value[unit], repeatable")
    p.add_argument("--max-extent")
    p.add_argument("--out", help="output stem for .step/.json")
    _add_view_args(p)

    p = sub.add_parser("design", help="inverse design for a target inductance")
    p.add_argument("--start", required=True)
    p.add_argument("--target", required=True)
    p.add_argument("--tol", type=float, default=5.0, help="percent")
    p.add_argument("--vary", default="turns,pitch")
    p.add_argument("--max-extent")
    p.add_argument("--out")
    _add_view_args(p)

    p = sub.add_parser("verify", help="build the solid and check constraints")
    p.add_argument("--coil", required=True)
    p.add_argument("--start")
    p.add_argument("--fixed", default="")
    p.add_argument("--max-extent")
    p.add_argument("--target")
    p.add_argument("--tol", type=float, default=5.0)
    _add_view_args(p)

    a = ap.parse_args(argv)
    max_ext = to_mm(a.max_extent) if getattr(a, "max_extent", None) else None

    if a.cmd in (None, "app"):
        from .tui import run_tui
        return run_tui(getattr(a, "start", None), model=getattr(a, "model", None),
                       offline=getattr(a, "offline", False))

    from . import render

    if a.cmd == "estimate":
        c = _load(a.coil)
        ind = estimate(c)
        _out(a, {"coil": c.to_dict(), "inductance": ind}, lambda: render.show_estimate(c, ind))
        _view(c.to_dict(), a)

    elif a.cmd == "edit":
        start = _load(a.start)
        res = direct_edit(start, _parse_set(a.set), max_extent=max_ext)
        if res["status"] == "ok":
            res["files"] = _export(res["coil"], a.out)
        _out(a, res, lambda: render.show_edit(res, start))
        if res["status"] == "ok":
            _view(res["coil"], a)

    elif a.cmd == "design":
        vary = [v.strip() for v in a.vary.split(",") if v.strip()]
        start = _load(a.start)
        res = inverse_design(start, to_uh(a.target), a.tol, vary, max_ext)
        if res["status"] == "ok":
            res["files"] = _export(res["coil"], a.out)
        _out(a, res, lambda: render.show_design(res, start))
        if res["status"] == "ok":
            _view(res["coil"], a)

    elif a.cmd == "verify":
        req = {"fixed": [f for f in a.fixed.split(",") if f], "max_extent": max_ext}
        if a.target:
            req.update(target_uH=to_uh(a.target), tol_pct=a.tol)
        start = _load(a.start) if a.start else None
        coil = _load(a.coil)
        res = verify(coil, start, req)
        _out(a, res, lambda: render.show_verify(res))
        _view(coil.to_dict(), a)
        return 0 if res["ok"] else 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
