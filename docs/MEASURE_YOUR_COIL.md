# Measuring a coil for validation

One fully documented coil is worth more than several loosely described
ones. If you use a coil you have, record everything below; anything you
cannot measure, write down as missing rather than guessing.

## The coil

Pick or wind a coil that fits the model: single layer, air core (or a
non-magnetic former such as PTFE, PVC or paper), round wire, uniform
pitch, l > 0.8 r. A 10–20 turn coil around 15–20 mm diameter, 1–5 µH,
is a good size: big enough to measure dimensions precisely, small enough
that lead inductance is a modest correction.

| Quantity | How | Resolution |
|---|---|---|
| N | count, and state whether partial turns at the ends exist | integer |
| bare wire d | strip a piece, micrometer, 3 readings | 0.01 mm |
| insulated d_o | micrometer on the enamel | 0.01 mm |
| outer coil diameter | caliper at 3 positions and 2 angles | 0.02 mm |
| mean diameter D | outer diameter − d_o | derived |
| pitch p | caliper over 10 gaps (centre to centre over 10 turns) / 10 | 0.01 mm |
| axial extent | caliper over the winding body, leads excluded | 0.02 mm |
| former | material and diameter, or "self-supporting" | |
| leads | length and shape of each lead from the winding to the fixture | 1 mm |

Photograph the coil next to a scale and note where the leads leave the
winding.

## The measurement

- Instrument: impedance analyzer, LCR meter or VNA with an impedance
  fixture. Record model, fixture and calibration (open/short/load or
  open/short compensation) and date.
- Frequency: well below self-resonance. Measure |Z| over frequency first,
  find the SRF, then read L at ≤ SRF/10 (for a few µH, typically
  100 kHz–1 MHz). Report the frequency used.
- Leads: keep them as short as the fixture allows. Either compensate at
  the fixture plane with leads included in the short, or record the lead
  length so a lead correction can be estimated (a straight lead of
  thin wire adds roughly 0.5–1 nH per mm). State which.
- Environment: keep metal and ferrite more than about two coil
  diameters away. Note temperature.
- Repeat: remove and re-insert three times; report the mean and spread.

## What to send back

A single JSON block like this, with `null` for anything missing:

```json
{
  "turns": 14,
  "wire_dia_mm": 0.80,
  "insul_dia_mm": 0.86,
  "outer_dia_mm": 16.86,
  "mean_dia_mm": 16.00,
  "pitch_mm": 1.20,
  "axial_extent_mm": 17.7,
  "former": "self-supporting",
  "lead_length_mm": [5, 5],
  "instrument": "...",
  "fixture": "...",
  "calibration": "open/short at fixture plane, leads included",
  "srf_MHz": null,
  "freq_kHz": 500,
  "L_uH": [0.0, 0.0, 0.0],
  "temp_C": 21
}
```

With that, the coil goes into the tests as a measured reference and the
report can state a Wheeler error and a ring-sum error against
measurement, with the lead and fixture uncertainty next to it.
