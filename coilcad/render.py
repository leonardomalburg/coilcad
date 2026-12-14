"""Terminal rendering with rich: panels and tables instead of raw JSON.

Everything here only formats results; no calculation happens in this file.
"""

from rich import box
from rich.columns import Columns
from rich.console import Console, Group
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from .coil import Coil

console = Console(highlight=False)

ACCENT = "cyan"
OK = "green"
BAD = "red"
WARN = "yellow"

ROWS = [  # (label, getter, unit, decimals)
    ("Turns", lambda c: c.turns, "", 0),
    ("Mean diameter", lambda c: c.mean_dia, "mm", 3),
    ("Wire diameter", lambda c: c.wire_dia, "mm", 3),
    ("Insulated dia.", lambda c: c.insul_dia, "mm", 3),
    ("Pitch", lambda c: c.pitch, "mm", 3),
    ("Helix rise", lambda c: c.helix_rise, "mm", 2),
    ("Axial extent", lambda c: c.axial_extent, "mm", 2),
    ("Turn gap", lambda c: c.axial_gap, "mm", 3),
]


def _fmt(v, dec):
    if v is None:
        return "bare"
    return f"{v:.{dec}f}" if dec else str(v)


def _coil(c) -> Coil:
    if isinstance(c, Coil):
        return c
    d = dict(c)
    d.pop("derived", None)
    return Coil.from_dict(d)


def panel(body, title, style=ACCENT):
    return Panel(body, title=f"[bold]{title}[/]", title_align="left",
                 border_style=style, box=box.ROUNDED, padding=(0, 1), expand=False)


# --------------------------------------------------------------------------
# building blocks
# --------------------------------------------------------------------------
def coil_table(coil, before=None) -> Table:
    coil = _coil(coil)
    before = _coil(before) if before is not None else None
    t = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False)
    t.add_column("Parameter", style="bold")
    if before is not None:
        t.add_column("Before", justify="right", style="dim")
    t.add_column("Value" if before is None else "After", justify="right")
    t.add_column("", style="dim")
    for label, get, unit, dec in ROWS:
        new = get(coil)
        if before is None:
            t.add_row(label, _fmt(new, dec), unit)
            continue
        old = get(before)
        changed = _fmt(old, dec) != _fmt(new, dec)
        t.add_row(label, _fmt(old, dec),
                  Text(_fmt(new, dec), style=f"bold {ACCENT}" if changed else ""), unit)
    return t


def inductance_table(ind: dict, target_band=None) -> Table:
    t = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False)
    t.add_column("Estimate", style="bold")
    t.add_column("L", justify="right")
    t.add_column("", style="dim")
    t.add_row("Wheeler (1928)", Text(f"{ind['L_uH']:.3f}", style=f"bold {ACCENT}"), "µH")
    t.add_row("Ring sum (check)", f"{ind['L_ring_sum_uH']:.3f}", "µH")
    t.add_row("Difference", f"{ind['wheeler_vs_ring_sum_pct']:+.1f}", "%")
    if target_band:
        t.add_row("Target band", f"{target_band[0]:.3f}–{target_band[1]:.3f}", "µH")
    if "error_vs_target_pct" in ind:
        e = ind["error_vs_target_pct"]
        t.add_row("Error vs target", f"{e:+.2f}", "%")
    rng = Text("in range", style=OK) if ind["wheeler_in_range"] else Text("l < 0.8 r: outside 1 % range", style=WARN)
    t.add_row("Wheeler validity", rng, "")
    return t


def errors_table(errors: list, title="Errors", style=BAD) -> Table:
    t = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False)
    t.add_column(title, style=f"bold {style}")
    t.add_column("Details")
    for e in errors:
        details = ", ".join(f"{k}={v}" for k, v in e.items() if k != "code")
        t.add_row(e["code"], details)
    return t


def status_line(ok: bool, text_ok="OK", text_bad="FAILED"):
    return Text(f" {text_ok} " if ok else f" {text_bad} ",
                style=f"bold black on {OK if ok else BAD}")


# --------------------------------------------------------------------------
# full views for the CLI commands
# --------------------------------------------------------------------------
def show_estimate(coil, ind):
    console.print(Columns([panel(coil_table(coil), "Coil"),
                           panel(inductance_table(ind), "Inductance")]))


def show_edit(res, start):
    ok = res["status"] == "ok"
    head = Text.assemble(status_line(ok), "  direct edit, changed: ",
                         (", ".join(res.get("changed", [])) or "nothing", "bold"))
    console.print(head)
    if "coil" in res:
        console.print(Columns([panel(coil_table(res["coil"], before=start), "Geometry"),
                               panel(inductance_table(res["inductance"]), "Inductance")]))
    if res.get("errors"):
        console.print(panel(errors_table(res["errors"]), "Problems", BAD))
    _files(res)


def show_design(res, start):
    if res["status"] == "error":
        console.print(status_line(False), " inverse design")
        console.print(panel(errors_table(res["errors"]), "Problems", BAD))
        return
    ok = res["status"] == "ok"
    band = res["target_band_uH"]
    head = Text.assemble(status_line(ok, "FOUND", "INFEASIBLE"),
                         f"  target {band[0]:.3f}–{band[1]:.3f} µH, vary ",
                         (", ".join(res["domain"]["adjustable"]), "bold"),
                         f", max extent {res['domain']['max_extent_mm'] or '-'} mm")
    console.print(head)
    if ok:
        console.print(Columns([panel(coil_table(res["coil"], before=start), "Geometry"),
                               panel(inductance_table(res["inductance"], band), "Inductance")]))
        note = f"{res['n_feasible_turn_counts']} feasible turn counts. Picked by: {res['objective']}"
        if res.get("note"):
            note += f"\n[{WARN}]{res['note']}[/]"
        console.print(Text.from_markup(f"[dim]{note}[/]"))
    else:
        console.print(panel(Text(res["proof"]), "Why", BAD))
        if "nearest" in res:
            n = res["nearest"]
            console.print(Columns([panel(coil_table(n["coil"], before=start), "Closest possible"),
                                   panel(inductance_table(n["inductance"], band), "Inductance")]))
    _files(res)


def verify_table(res) -> Table:
    g = res.get("geometry", {})
    codes = {e["code"] for e in res["errors"]}
    checks = [
        ("Schema and ranges", not codes & {"OUT_OF_RANGE", "TURNS_OVERLAP", "WIRE_TOO_THICK_FOR_DIAMETER",
                                           "INSULATION_SMALLER_THAN_WIRE"}, ""),
        ("Valid single solid", not codes & {"SOLID_INVALID", "NOT_SINGLE_SOLID"},
         "OCC shape check" if g else ""),
        ("Volume matches", "VOLUME_MISMATCH" not in codes,
         f"rel. error {g['volume_rel_error']:+.1e}" if g else ""),
        ("Read-back N, D, p, d", "READBACK_MISMATCH" not in codes,
         " ".join(f"{k}={v:g}" for k, v in g.get("recovered", {}).items())),
        ("Turn clearance", "CLEARANCE" not in codes,
         f"{g['turn_clearance_mm']:.3f} mm on the solid" if g else ""),
        ("Axial extent", "EXTENT_EXCEEDED" not in codes,
         f"{g['axial_extent_mm']:.2f} mm (bounding box)" if g else ""),
        ("Fixed parameters kept", "INVARIANT_CHANGED" not in codes, ""),
        ("Requested values applied", "PARAM_MISMATCH" not in codes, ""),
        ("Inductance in band", "TARGET_MISSED" not in codes, "same formula as the search"),
    ]
    t = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False)
    t.add_column("Check", style="bold")
    t.add_column("Result")
    t.add_column("Measured / note", style="dim")
    for name, passed, note in checks:
        t.add_row(name, Text("pass", style=OK) if passed else Text("FAIL", style=f"bold {BAD}"), note)
    return t


def show_verify(res):
    console.print(Text.assemble(status_line(res["ok"], "VERIFIED", "REJECTED"), "  verifier"))
    parts = [panel(verify_table(res), "Checks", OK if res["ok"] else BAD)]
    if "inductance" in res:
        parts.append(panel(inductance_table(res["inductance"]), "Inductance (from read-back)"))
    console.print(Columns(parts))
    if res["errors"]:
        console.print(panel(errors_table(res["errors"]), "Errors", BAD))
    if res.get("warnings"):
        console.print(panel(errors_table(res["warnings"], "Warning", WARN), "Warnings", WARN))


def _files(res):
    f = res.get("files")
    if f:
        console.print(Text.from_markup(f"[dim]saved  {f['step']}   {f['params']}[/]"))
