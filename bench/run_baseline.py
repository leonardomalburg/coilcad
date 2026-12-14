"""Structured-input baseline: call the solver with the correct inputs.

This is the ceiling for the tool chain: if a task fails here, the fault is
in the solver, verifier or label, not in the LLM.

    python -m bench.run_baseline
"""

import json
import sys

from bench import tools
from bench.common import load_tasks, load_labels, load_fixtures, HERE
from bench.grade import grade


def structured_answer(label, start):
    s = label.get("structured_input")
    if s is None:
        return {"action": "clarify", "message": "(baseline) request needs clarification"}, None
    args = dict(s["args"])
    # structured inputs are already in mm / uH; wrap them as tool quantities
    if s["tool"] == "direct_edit":
        ch = {k: (v if k == "turns" else {"value": v, "unit": "mm"}) for k, v in args["changes"].items()}
        call_args = {"changes": ch}
    else:
        call_args = {"target": {"value": args["target_uH"], "unit": "uH"},
                     "tol_pct": args["tol_pct"], "vary": args["vary"]}
    if args.get("max_extent") is not None:
        call_args["max_extent"] = {"value": args["max_extent"], "unit": "mm"}
    out = tools.call(s["tool"], call_args, start)

    if out.get("status") == "ok":
        return {"action": "design", "coil": out["coil"]}, out
    if out.get("status") == "infeasible":
        return {"action": "infeasible", "message": out.get("proof", "")}, out
    return {"action": "infeasible", "message": json.dumps(out.get("errors"))}, out


def main():
    tasks, labels, fixtures = load_tasks(), load_labels(), load_fixtures()
    rows, n_pass = [], 0
    for t in tasks:
        start, label = fixtures[t["start"]], labels[t["id"]]
        answer, tool_out = structured_answer(label, start)
        g = grade(answer, label, start)
        n_pass += g["pass"]
        row = {"id": t["id"], "action": answer["action"], **{k: v for k, v in g.items() if k != "errors"}}
        if answer["action"] == "design":
            c = answer["coil"]
            row["design"] = f"N={c['turns']} D={c['mean_dia']} d={c['wire_dia']} p={c['pitch']}"
        if answer["action"] == "infeasible" and tool_out and "nearest" in tool_out:
            row["nearest_L_uH"] = tool_out["nearest"]["inductance"]["L_uH"]
        rows.append(row)
        print(json.dumps(row))
    print(f"\nbaseline pass: {n_pass}/{len(tasks)}")
    out = HERE / "results" / "baseline.json"
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps({"pass": n_pass, "n": len(tasks), "rows": rows}, indent=1), encoding="utf-8")
    return 0 if n_pass == len(tasks) else 1


if __name__ == "__main__":
    sys.exit(main())
