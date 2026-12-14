"""Run an LLM on the held-out tasks, with or without verifier feedback.

Uses the Mistral API by default (see coilcad/llm.py for the settings):

    (key and model from the app's settings, Ctrl+E, or from the
     MISTRAL_API_KEY / MISTRAL_MODEL environment variables)
    python -m bench.run_llm --feedback
    python -m bench.run_llm --no-feedback

Both conditions get the same tools and the same budget (MAX_CALLS tool
calls, MAX_SUBMITS submits). The only difference: with --feedback, a
design submit returns the verifier report and the model may try again;
without it, the first submit is final.
"""

import argparse
import json
import time
from datetime import datetime, timezone

from bench import tools
from bench.common import load_tasks, load_labels, load_fixtures, HERE
from bench.grade import grade
from coilcad import llm
from coilcad.coil import Coil
from coilcad.verify import verify

MAX_CALLS = 8
MAX_SUBMITS = 3

SYSTEM = """You edit a single-layer air-core coil. Lengths are in mm, inductance in uH.
Parameters: turns (integer), mean_dia (diameter at the wire centre), wire_dia (bare),
pitch (axial centre distance between turns), insul_dia (insulated outer diameter or null).
Overall axial extent = turns * pitch + outer wire diameter.

Rules:
- Use the tools for every number; do not estimate inductance yourself.
- Pass quantities with their units exactly as the user gave them; the tools convert.
- If the request is ambiguous, contradictory or missing a needed value, submit action=clarify
  with one short question. Do not guess.
- If the tools show the request cannot be met, submit action=infeasible with the reason and
  the nearest result if one was returned.
- Otherwise submit action=design with the full coil, the list of parameters the user wants
  kept fixed, and any limits (max_extent_mm, target_uH, tol_pct).
"""


def chat(cfg, messages):
    return llm.chat(cfg, messages, tools.SCHEMAS)


def verifier_report(args: dict, start: Coil) -> dict:
    """Check a design submit against the constraints the model itself declared."""
    try:
        merged = {**start.to_dict(), **(args.get("coil") or {})}
        merged.pop("derived", None)
        coil = Coil.from_dict(merged)
    except (KeyError, TypeError, ValueError) as e:
        return {"ok": False, "errors": [{"code": "BAD_COIL", "message": str(e)}]}
    req = {"fixed": args.get("fixed", []), "max_extent": args.get("max_extent_mm")}
    if args.get("target_uH") is not None:
        req.update(target_uH=args["target_uH"], tol_pct=args.get("tol_pct", 5.0))
    return verify(coil, start, req)


def run_task(task, start, cfg):
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": task["request"]}]
    log, submits, n_calls = [], [], 0

    while n_calls < MAX_CALLS and len(submits) < MAX_SUBMITS:
        msg = chat(cfg, messages)
        messages.append(msg)
        calls = msg.get("tool_calls") or []
        if not calls:
            # plain text answer: nudge once toward the submit tool
            messages.append({"role": "user", "content": "Please answer with the submit tool."})
            n_calls += 1
            continue

        done = False
        for tc in calls:
            n_calls += 1
            name = tc["function"]["name"]
            try:
                args = json.loads(tc["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                args, name = {}, "BAD_JSON"
            if name == "submit":
                submits.append(args)
                if cfg.feedback and args.get("action") == "design":
                    rep = verifier_report(args, start)
                    result = {"verifier": rep}
                    done = rep["ok"]
                else:
                    result = {"received": True}
                    done = True
            else:
                result = tools.call(name, args, start)
            log.append({"tool": name, "args": args, "result": result})
            messages.append(llm.tool_result_message(cfg, tc, tools.dumps(result)))
            if done or n_calls >= MAX_CALLS:
                break
        if done:
            break
    return messages, log, submits, n_calls


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", help="default: saved setting, MISTRAL_MODEL, or mistral-small-2603")
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--feedback", dest="feedback", action="store_true")
    g.add_argument("--no-feedback", dest="feedback", action="store_false")
    ap.add_argument("--temperature", type=float, default=0.0)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--only", help="comma-separated task ids")
    args = ap.parse_args()
    cfg = llm.LLMConfig.from_env(model=args.model, temperature=args.temperature, seed=args.seed)
    cfg.feedback = args.feedback
    cfg.only = args.only
    if cfg.is_mistral and not cfg.api_key:
        raise SystemExit("Set MISTRAL_API_KEY first (and MISTRAL_MODEL if you use another model).")

    tasks, labels, fixtures = load_tasks(), load_labels(), load_fixtures()
    if cfg.only:
        keep = set(cfg.only.split(","))
        tasks = [t for t in tasks if t["id"] in keep]

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    cond = "feedback" if cfg.feedback else "nofeedback"
    out_dir = HERE / "results" / f"{stamp}_{cfg.model.replace(':', '-').replace('/', '-')}_{cond}"
    out_dir.mkdir(parents=True)

    rows = []
    for t in tasks:
        try:
            row = _run_one(t, fixtures, labels, cfg, out_dir)
        except Exception as e:  # keep going; one broken task must not lose the run
            row = {"id": t["id"], "category": labels[t["id"]]["category"], "first_pass": False,
                   "final_pass": False, "failure": f"RUNNER_ERROR:{type(e).__name__}: {e}",
                   "n_submits": 0, "n_calls": 0, "seconds": 0}
        rows.append(row)
        print(json.dumps(row))
        _write_summary(out_dir, cfg, rows)
    summary = _write_summary(out_dir, cfg, rows)
    print(f"\nfirst pass {summary['first_pass']}/{len(rows)}, final {summary['final_pass']}/{len(rows)}, "
          f"recovered {summary['recovered']}  ->  {out_dir}")


def _run_one(t, fixtures, labels, cfg, out_dir):
    start, label = fixtures[t["start"]], labels[t["id"]]
    t0 = time.time()
    messages, log, submits, n_calls = run_task(t, start, cfg)
    first = grade(submits[0] if submits else None, label, start)
    final = grade(submits[-1] if submits else None, label, start)
    row = {"id": t["id"], "category": label["category"],
           "first_pass": first["pass"], "final_pass": final["pass"],
           "failure": None if final["pass"] else final.get("failure"),
           "n_submits": len(submits), "n_calls": n_calls,
           "seconds": round(time.time() - t0, 1)}
    if cfg.feedback:  # did the model's own last design submit pass the verifier?
        reports = [e["result"]["verifier"]["ok"] for e in log
                   if e["tool"] == "submit" and "verifier" in e["result"]]
        row["verifier_ok"] = reports[-1] if reports else None
    (out_dir / f"{t['id']}.json").write_text(tools.dumps(
        {"task": t, "tool_log": log, "submits": submits, "messages": messages,
         "grade_first": first, "grade_final": final}), encoding="utf-8")
    return row


def _write_summary(out_dir, cfg, rows):
    summary = {
        "model": cfg.model, "base_url": cfg.base_url, "feedback": cfg.feedback,
        "temperature": cfg.temperature, "seed": cfg.seed,
        "max_calls": MAX_CALLS, "max_submits": MAX_SUBMITS,
        "n": len(rows),
        "first_pass": sum(r["first_pass"] for r in rows),
        "final_pass": sum(r["final_pass"] for r in rows),
        "recovered": sum((not r["first_pass"]) and r["final_pass"] for r in rows),
        "by_category": {},
        "failures": {},
        "rows": rows,
    }
    for r in rows:
        c = summary["by_category"].setdefault(r["category"], {"n": 0, "final_pass": 0})
        c["n"] += 1
        c["final_pass"] += r["final_pass"]
        if r["failure"]:
            key = r["failure"].split(":")[0]
            summary["failures"][key] = summary["failures"].get(key, 0) + 1
    (out_dir / "summary.json").write_text(json.dumps(summary, indent=1), encoding="utf-8")
    return summary


if __name__ == "__main__":
    main()
