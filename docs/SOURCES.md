# Source register

Reference data (used to check the physics or the code) is kept separate
from synthetic benchmark fixtures (made up, checked only for consistency).

## Reference data and formulas

| # | Source | Where | What we use | Why it fits | Status |
|---|---|---|---|---|---|
| R1 | H. A. Wheeler, "Simple Inductance Formulas for Radio Coils", *Proc. IRE* 16(10), Oct. 1928, pp. 1398–1400 | single-layer formula on p. 1398 | L[µH] = r²N²/(9r+10l), r and l in inches; ±1 % for l > 0.8 r | the standard closed-form single-layer estimate; easy to invert | formula and range confirmed via secondary sources (below). **Original PDF not read**: the link in the handover (physlab-wiki.com) blocks automated access. Check the page against the original before publishing. |
| R2 | E. B. Rosa, "Calculation of the self-inductance of single-layer coils", *Bulletin of the Bureau of Standards* 2(2), 1906, pp. 161 ff. https://nvlpubs.nist.gov/nistpubs/bulletin/02/nbsbulletinv2n2p161_A2b.pdf | Example 1, about pp. 183–184; eq. (27) round-wire correction, Tables VII–VIII | 10 turns, radius 25 cm, length 1 cm, bare wire 0.08 cm, covered 0.10 cm; L = 4πa × 473.8582 cm = 148.866 µH | independent high-precision calculation (current sheet + round-wire correction, cross-checked by Rosa with a turn-by-turn sum) | used in `tests/test_core.py`; ring sum gives 148.867 µH. It is a **calculation, not a measurement**. Page numbers taken from an automated extract; confirm on the scan. US government work. |
| R3 | E. B. Rosa, L. Cohen, "Formulae and tables for the calculation of mutual and self-inductance", *Bull. Bureau of Standards* 5(1), 1908. https://nvlpubs.nist.gov/nistpubs/bulletin/05/nbsbulletinv5n1p1_A2b.pdf | formulas 1–2 (Maxwell, elliptic integrals) | mutual inductance of coaxial circles | basis of the ring-sum method | US government work |
| R4 | NIST DLMF §19.34, "Mutual Inductance of Coaxial Circles". https://dlmf.nist.gov/19.34 | §19.34 | same formula, modern notation | quick check of the elliptic-integral form | |
| R5 | Self-inductance of a circular ring of round wire, μ0 a (ln(8a/ρ) − 7/4), uniform current. Given e.g. in arXiv:2310.09313, eq. (14). https://arxiv.org/pdf/2310.09313 | eq. (14) | ring self-inductance in the ring sum | standard low-frequency result | |
| R6 | R. Lundin, "A handbook formula for the inductance of a single-layer circular coil", *Proc. IEEE* 73(9), 1985, pp. 1428–1429. https://lup.lub.lu.se/search/files/4790394/625001.pdf | whole paper | not used yet | accurate current-sheet (Nagaoka) formula; candidate third estimator | optional for milestone 2 |
| R7 | D. W. Knight, *An introduction to the art of solenoid inductance calculation*, g3ynh.info (v0.19, 2013). http://g3ynh.info/zdocs/magnetics/ | sections on Rosa correction and summation method | background; explains why Wheeler and the ring sum differ | further reading | license not checked; do not copy text or data from it |

Secondary sources that agree on the Wheeler form and range: antennasimulator.com
(Proc. IRE 16(10) 1398–1400, ±1 % for l > 0.8 r), and the derivation from
Nagaoka's coefficient posted by A. Fowler (sci.electronics.design, 1997).
These are pointers only, not references to cite.

**Measured reference: missing.** No fully documented measured coil has
been collected. A Usenet post (W. Hill, 1997) lists 23 measured coils but
without wire diameter, frequency or fixture, so it is not usable as a
validation case. The best route is one coil measured on your own bench;
see `MEASURE_YOUR_COIL.md`.

## Software

| # | Source | What we use | Notes |
|---|---|---|---|
| S1 | CadQuery docs, installation. https://cadquery.readthedocs.io/en/latest/installation.html | Python ≥ 3.9; pip or conda (conda/Miniforge called the better tested route) | tested here: CadQuery 2.8.0 / cadquery-ocp 7.9.3.1.1 on Python 3.13 (Linux) |
| S2 | CadQuery class reference. https://cadquery.readthedocs.io/en/latest/classreference.html | `Wire.makeHelix`, `Workplane.sweep(isFrenet=True)`, `Shape.isValid`, `BoundingBox`, `Volume`, `distance`, STEP export | Apache-2.0. OCP wraps OpenCascade (LGPL-2.1 with exception) |
| S3 | SciPy `ellipk`, `ellipe` | complete elliptic integrals, parameter m = k² | BSD |

## Synthetic fixtures (not reference data)

`bench/fixtures.json` coils A, B, C and every value in `bench/labels.json`
are invented for the benchmark. They are checked only for internal
consistency (structured baseline 26/26). The 3 µH / 5 % / 25 mm case is
the handover's example, with start coil B chosen so that neither turns
alone nor pitch alone can reach the band.

## Licensing flags

- Wheeler 1928 is an IEEE (IRE) paper. Cite the formula; do not
  redistribute the PDF in the repository.
- Rosa / Rosa–Cohen bulletins are US government publications.
- CadQuery is Apache-2.0; its OCP/OpenCascade dependency is LGPL-2.1 with
  an exception. Fine for a published Python project that installs it as a
  dependency.
