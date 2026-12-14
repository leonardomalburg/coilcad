"""Low-frequency inductance estimates for a single-layer air-core coil.

wheeler_uH   Primary estimator. Wheeler (1928), Proc. IRE 16(10) 1398-1400:
             L[uH] = r^2 N^2 / (9 r + 10 l), r and l in inches,
             r = mean radius (wire centre), l = winding length.
             Quoted accuracy about 1 % for l > 0.8 r. Current-sheet based:
             it ignores wire diameter and spacing.

ring_sum_uH  Separate numerical check. The coil is replaced by N coaxial
             circular rings of round wire at the turn positions:
               L = N * L_ring + sum_{i != j} M(|z_i - z_j|)
             M: Maxwell's formula for coaxial circles (elliptic integrals).
             L_ring: mu0 a (ln(8a/rho) - 7/4), uniform current in the wire
             (DC / low frequency, includes internal inductance).
             Unlike Wheeler, this sees the wire diameter and pitch, but it
             ignores the helical pitch angle and the leads.

Both assume low frequency (no skin/proximity effect), no self-capacitance,
no leads, and a non-magnetic environment.
"""

import math
from scipy.special import ellipk, ellipe

from .coil import Coil

MU0 = 4e-7 * math.pi
MM_PER_INCH = 25.4


def wheeler_uH(coil: Coil) -> float:
    r_in = coil.mean_dia / 2 / MM_PER_INCH
    l_in = coil.winding_length / MM_PER_INCH
    return r_in**2 * coil.turns**2 / (9 * r_in + 10 * l_in)


def wheeler_applicable(coil: Coil) -> bool:
    """Wheeler's stated 1 % range: l > 0.8 r."""
    return coil.winding_length > 0.8 * coil.mean_dia / 2


def _mutual_coaxial_equal(a: float, z: float) -> float:
    """Mutual inductance (H) of two coaxial circles of radius a, spacing z (m)."""
    k2 = 4 * a * a / (4 * a * a + z * z)
    k = math.sqrt(k2)
    return MU0 * a * ((2 / k - k) * ellipk(k2) - (2 / k) * ellipe(k2))


def _ring_self(a: float, rho: float) -> float:
    """Self inductance (H) of a circular ring of round wire, uniform current."""
    return MU0 * a * (math.log(8 * a / rho) - 1.75)


def ring_sum_uH(coil: Coil) -> float:
    a = coil.mean_dia / 2 * 1e-3
    rho = coil.wire_dia / 2 * 1e-3
    p = coil.pitch * 1e-3
    n = coil.turns
    total = n * _ring_self(a, rho)
    # turns i and j separated by k pitches appear (n - k) times, twice (i<j, j<i)
    for k in range(1, n):
        total += 2 * (n - k) * _mutual_coaxial_equal(a, k * p)
    return float(total * 1e6)


def estimate(coil: Coil) -> dict:
    lw = wheeler_uH(coil)
    lr = ring_sum_uH(coil)
    return {
        "L_uH": round(lw, 5),
        "method": "wheeler_1928",
        "wheeler_in_range": wheeler_applicable(coil),
        "L_ring_sum_uH": round(lr, 5),
        "wheeler_vs_ring_sum_pct": round(100 * (lw - lr) / lr, 2),
    }
