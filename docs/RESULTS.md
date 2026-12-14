# Results log

Model: `mistral-small-2603` (Mistral API), temperature 0, random_seed 0,
budget 8 tool calls / 3 submits per task. Baseline (solver with correct
structured inputs): 26/26.

## Run 1 — 2026-12-14 (partial, 15 of 26 tasks)

Both runs stopped at task f01 because of a runner bug (log files written
with the Windows default encoding, which cannot store "≤"). Results for the
15 tasks that completed:

| Condition | Direct edits (8) | Inverse (6) | Infeasible (1) | Total |
|---|---|---|---|---|
| no feedback | 8/8 | 5/6 | 1/1 | 14/15 |
| feedback | 8/8 | 4/6 | 1/1 | 13/15 |

What the logs show:

| Task | What happened | Whose fault |
|---|---|---|
| i02, both | Model sent `max_extent = {"value": null}`; the tool crashed with `BAD_ARGUMENTS`; the model then asked for a limit instead of retrying | tool interface: an optional quantity set to null should mean "not given" |
| d05, d06, feedback | Model listed the parameters it *changed* as `fixed`. The verifier correctly rejected this (`INVARIANT_CHANGED`) but the error did not say what to do, so the model resubmitted the same answer 3 times. The design itself was right (graded pass) | ambiguous field description + error without a hint |
| i05, feedback | Model invented a 17 mm extent limit (the current length) that the user never gave, got "infeasible", and reported it | model; did not happen in the no-feedback run on the same request, so the runs are not fully deterministic |

So in this run verifier feedback did not help: it recovered nothing and
cost extra calls, because the verifier was checking the model's own
(misunderstood) declarations.

## Changes after run 1

- Tools treat `{"value": null}` as "not given" (bug fix, new test).
- `fixed` is described as "parameters that must stay at their CURRENT
  value; do not list the parameters the request asks to change", in the
  benchmark `submit` and the app's `apply_design`.
- `INVARIANT_CHANGED` errors carry a hint on how to fix them.
- The runner writes `summary.json` after every task and records whether
  the model's last design passed the verifier (`verifier_ok`).

Caveat: the second and third changes were made after looking at held-out
tasks. Run 2 numbers are therefore not a clean held-out result for those
failure types; a fresh set of tasks would be needed for that.

## Run 2 — 2026-12-14 (full, 26 tasks, after the changes above)

| Category | no feedback | feedback |
|---|---|---|
| Direct edits | 8/8 | 8/8 |
| Inverse designs | 5/6 | 5/6 |
| Infeasible targets | 4/4 | 4/4 |
| Conflicting requests | 2/3 | 2/3 |
| Ambiguous requests | 0/5 | 1/5 |
| **Total** | **19/26** | **20/26** |
| Recovered after feedback | – | 0 |
| Tool calls / wall time | 62 / 89 s | 60 / 104 s |

Every failure is the model choosing the wrong *action*
(`WRONG_ACTION`). No answer had a wrong number, a broken solid, a missed
extent or a changed fixed parameter: the numbers come from the tools, so
the model never had the chance to get them wrong.

### Failure types

| Type | Tasks | What the model did |
|---|---|---|
| Invented constraint | i05 (both runs), a02, a05 | Added a length limit equal to the coil's *current* length (17 or 20 mm) that the user never gave, then reported "infeasible". In a05 it also assumed a 25 pF tuning capacitor. |
| Guessed instead of asking | a01 (no-feedback run), a03, c02 | "A bit bigger" became mean diameter 18 mm; "the diameter" became mean diameter; "keep the wire fixed and change the wire" was simply executed. |
| Called an unclear request infeasible | a04 | "Pitch 60" was read as 60 mm, out of range, so "infeasible" instead of asking for the unit (60 mil = 1.5 mm is plausible). |

### What this says about verifier feedback

Feedback made no difference: 0 recoveries, and the one-task difference
(a01) is run-to-run variation (the model asked in one run and guessed in the
other). This is expected from how the verifier works: it checks the
answer against the constraints the model itself declared. All remaining
errors are misreadings of the request, and a misread request produces a
design that is consistent with itself, so it passes. In the feedback run
the wrong designs for c02 and a03 passed the verifier on the first try.

Summary: the verifier catches execution errors (overlap, extent, changed
parameters, missed target), and in run 1 it did catch them. It cannot
catch intent errors. Those need either better instructions or a check that
ties each declared constraint back to the user's words.

### Caveats

- One run per condition. Run 1 and run 2 differ on i02 and a01 at
  temperature 0, so differences of one task are noise. Three seeds per
  condition would give a spread.
- Some "ambiguous" labels are judgment calls: an engineer could read "the
  diameter" (a03) as the mean diameter. The labels were fixed before any
  run and are kept as they are.
