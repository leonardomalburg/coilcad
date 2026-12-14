# Method

## 1. Coil definition

All CAD and tool values are in millimetres. Inductance is in µH.

| Symbol | Field | Meaning | Range |
|---|---|---|---|
| N | `turns` | number of full turns, integer | 1–60 |
| D | `mean_dia` | helix diameter at the wire centreline | 2–100 mm |
| d | `wire_dia` | bare conductor diameter | 0.1–5 mm |
| d_o | `insul_dia` | insulated outer diameter; `null` means bare (d_o = d) | ≥ d |
| p | `pitch` | axial centre-to-centre distance between turns | 0.1–20 mm |

Three lengths that are easy to mix up are kept apart:

| Quantity | Definition | Used for |
|---|---|---|
| helix rise | N·p | CAD path height |
| winding length l | N·p | Wheeler's formula |
| axial extent | N·p + d_o | the "overall length" limit in requests |

The helix rise and winding length are equal here by convention (a current
sheet of N turns at pitch p has length N·p). They are separate fields
because another estimator may define length differently, e.g. (N−1)·p + d.
Leads are not modelled.

**Clearance.** The profile circle is swept perpendicular to the helix, so
its section in an axial plane is an ellipse of height d_o / cos α, with
α = atan(p / πD). The screening rule is

    gap = p − d_o / cos α ≥ 0.05 mm

The verifier also measures the gap on the solids: it sweeps a half-turn,
copies it one pitch higher and takes the minimum distance between the two
bodies (`cad.turn_clearance`). On the tested pitches the two agree to
within 1 µm. (Two full single-turn sweeps would touch at their shared end
face, which is why a half-turn is used.)

## 2. Inductance

**Primary: Wheeler (1928).**

    L [µH] = r² N² / (9 r + 10 l),  r = D/2 and l in inches

Converted from mm at the function boundary. Wheeler quotes about 1 %
for l > 0.8 r. It is a current-sheet approximation: it does not see the
wire diameter or the gaps between turns. The inverse search only accepts
designs inside l > 0.8 r (switchable with `require_formula_range`).

**Second opinion: ring sum.** Each turn is replaced by a closed circular
ring of round wire at z = k·p:

    L = N · L_ring + Σ_{i≠j} M(|z_i − z_j|)
    L_ring = μ0 a (ln(8a/ρ) − 7/4)          uniform current, a = D/2, ρ = d/2
    M = μ0 a [(2/k − k) K(k) − (2/k) E(k)],  k² = 4a² / (4a² + z²)

M is Maxwell's formula for coaxial circles; K and E are complete elliptic
integrals (SciPy, parameter m = k²). The −7/4 includes the internal
inductance for uniform (DC) current.

What the two share and where they differ:

| | Wheeler | Ring sum |
|---|---|---|
| Low frequency, no leads, no capacitance | yes | yes |
| Ignores pitch angle (turns as closed rings / sheet) | yes | yes |
| Sees wire diameter and spacing | no | yes |
| Valid for short coils | no (l > 0.8 r) | yes |

On the fixtures the ring sum is 1–4 % lower than Wheeler. That is the
expected size of Rosa's round-wire correction: a real winding of round
wire has less inductance than the ideal current sheet. So the ring sum is
not "the truth" either; it removes one known approximation and keeps the
others. The ring-sum code reproduces Rosa's 1906 worked example
(148.867 µH vs 148.866 µH published), which checks the implementation.

| Coil | l / r | Wheeler µH | Ring sum µH | diff |
|---|---|---|---|---|
| A: N10 D16 d1.0 p1.6 | 2.0 | 1.086 | 1.050 | +3.4 % |
| B: N12 D16 d0.8 p1.6 | 2.4 | 1.374 | 1.359 | +1.1 % |
| C: N8 D20 d1.0 p2.0 | 1.6 | 1.008 | 0.995 | +1.3 % |
| Inverse result N16 D16 d0.8 p0.928 | 1.9 | 2.926 | 2.814 | +4.0 % |
| Rosa 1906 example (N10, a = 250 mm) | 0.04 | 104.7 | 148.87 | out of Wheeler range |

Note the inverse result: under the ring sum it would sit at 2.81 µH, just
below the 2.85 µH band edge. Which estimator is the acceptance criterion
is a real design decision; for the first milestone it is Wheeler, and the
ring sum is reported next to it.

## 3. Tools

**Direct edit.** Apply exactly the requested changes, keep everything
else, return the coil, both inductance values and any schema errors
(overlap, out of range, extent exceeded). It does not silently fix
anything.

**Inverse design.** Inputs: target, tolerance, which of {turns, pitch} may
change, optional maximum axial extent. Everything else is fixed.

For each allowed integer N:

1. valid pitch interval: lower bound from clearance, Wheeler range and
   schema; upper bound from the extent limit and schema;
2. Wheeler's L falls monotonically with pitch, so the pitches that put L in
   the band form an interval with closed-form ends;
3. intersect the two; if non-empty, pick the pitch closest to the starting
   pitch, on a 1 µm grid.

Because every N is checked and each interval is exact, "infeasible" means
infeasible over the supported domain under the Wheeler model, not "not
found on a grid". When nothing fits, the closest achievable design is
returned as `nearest`.

The search aims inside ±tol/2 first (`design_margin = 0.5`) so the answer
does not land exactly on the band edge; if that fails it retries with the
full band and says so.

**Objective**, in order:

1. fewest changed parameters among (turns, pitch);
2. smallest |ΔN|/N0 + |Δp|/p0;
3. smaller N (deterministic tie-break).

## 4. Verifier

`verify(coil, start, request)` builds the solid (insulated diameter, so
the extent is the physical envelope) and checks:

| Check | Error code | Independent of the design tool? |
|---|---|---|
| parameters in range, wire fits | `OUT_OF_RANGE`, `WIRE_TOO_THICK_FOR_DIAMETER`, `TURNS_OVERLAP` | rules only |
| solid valid, one solid | `SOLID_INVALID`, `NOT_SINGLE_SOLID` | yes, OCC shape check |
| volume = π(d_o/2)² × wire length | `VOLUME_MISMATCH` | yes, measured |
| N, D, p, d recovered from helix and volume | `READBACK_MISMATCH` | yes, measured |
| gap between adjacent turns on the solid | `CLEARANCE` | yes, measured |
| bounding-box axial extent ≤ limit | `EXTENT_EXCEEDED` | yes, measured |
| fixed parameters unchanged | `INVARIANT_CHANGED` | yes |
| requested values applied | `PARAM_MISMATCH` | yes |
| L from recovered geometry in band | `TARGET_MISSED` (+ hint) | **no**: same Wheeler formula |
| Wheeler range, estimator agreement | warnings only | partly |

N is recovered as √(s² − h²) / (2πR) from the helix length s, rise h and
radius R; d from the solid volume. The inductance is recomputed from these
recovered values, not from the request.

Errors are JSON objects with a `code` and the numbers needed to act on
them, e.g.

```json
{"code": "TARGET_MISSED", "L_uH": 1.374, "target_uH": 3.0, "tol_pct": 5,
 "error_pct": -54.2, "hint": "more turns or smaller pitch raise L"}
```

## 5. Benchmark protocol

- 26 held-out requests over three start coils (`bench/fixtures.json`).
- Labels in a separate file, never sent to the model. Design answers are
  graded by running the verifier with the label's constraints.
- **Structured baseline**: the solver called with the correct inputs.
  Must score 26/26; anything less is a solver, verifier or label bug.
- **LLM, two conditions**, same model, same tools, same budget
  (8 tool calls, 3 submits), temperature 0, fixed seed:
  - *no feedback*: first submit is final;
  - *feedback*: a design submit returns the verifier report, checked
    against the constraints the model itself declared; the model may
    resubmit.
- Reported: first-pass and final pass rate, pass rate by category,
  recovered tasks, failure codes, calls and submits per task. Model name,
  endpoint, temperature, seed and budgets are saved in `summary.json`.

Note on the feedback condition: the verifier only knows what the model
declared. If the model misreads the request (wrong fixed list, wrong
target), the verifier can pass a wrong answer. That is intended: it
measures what a deployable verifier can catch, without leaking labels.

## 6. Evidence status

| Claim | Evidence |
|---|---|
| CAD solid matches the parameters | measured on the solid (read-back, volume, clearance) |
| Wheeler implementation correct | hand calculation in tests |
| Ring-sum implementation correct | Rosa 1906 worked example, 0.001 % |
| Inverse results meet the target | same formula as the search: implementation check only |
| Physical inductance within x % | **none yet**: needs a measured coil |
