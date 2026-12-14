"""Assistant engine: session state and the LLM tool loop. No display code.

The LLM (Mistral) only translates and talks. Every number comes from the
deterministic tools, and a design only becomes the current design after
the verifier has built and checked the solid (apply_design).

The terminal app (tui.py) drives this through run_turn(); progress is
reported through an `emit(kind, **data)` callback:
    step        name, args            a tool call is about to run
    result      name, result          its result
    verify      result                verifier report of an apply_design
    design      before, after         the current design changed
    text        text                  the assistant's reply
    error       text                  LLM / network problem
"""

import json
from datetime import datetime
from pathlib import Path

from . import llm, tools
from .coil import Coil
from .inductance import estimate
from .verify import verify

MAX_STEPS = 8          # tool calls per user message
PROJECT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_START = PROJECT_DIR / "examples" / "start_B.json"

APPLY = {"type": "function", "function": {
    "name": "apply_design",
    "description": "Make a coil the current design. The verifier builds the CAD solid and "
                   "checks it against the constraints you declare; the design is only applied "
                   "if every check passes, otherwise you get the errors back.",
    "parameters": {"type": "object", "properties": {
        "coil": tools.COIL_SCHEMA,
        "fixed": {"type": "array", "items": {"enum": tools.PARAMS},
                  "description": "parameters that must stay at their CURRENT value. Do not list the parameters the request asks to change."},
        "max_extent_mm": {"type": "number"},
        "target_uH": {"type": "number"},
        "tol_pct": {"type": "number"}},
        "required": ["coil"]}}}

SCHEMAS = tools.SCHEMAS + [APPLY]

SYSTEM = """You are the assistant of coilcad, a small CAD tool for single-layer air-core coils.
You talk to an electrical engineer. Keep replies short and factual.

Coil parameters (mm): turns (integer), mean_dia (diameter at the wire centre), wire_dia (bare),
pitch (axial centre distance between turns), insul_dia (insulated outer diameter, or null).
Overall axial extent = turns * pitch + outer wire diameter.

How to work:
- Use the tools for every number. Never estimate inductance yourself.
- Pass quantities with the units the user gave; the tools convert them.
- direct_edit and inverse_design only preview. To change the design, call apply_design with the
  coil, the parameters the user wants kept fixed and any limits. If it is rejected, read the
  errors and fix the design, or explain the problem.
- If a request is ambiguous or contradictory (e.g. "the diameter" could be mean or wire
  diameter, a value without unit, no tolerance for a target), ask one short question and do
  not call any tool.
- If a target cannot be met, say so, give the closest result from the tool and ask whether
  to apply it. Do not apply it without a yes.
- After applying, report what changed and the inductance (Wheeler, with the ring-sum value
  as a check). Mention estimator disagreement only if it is above 3 %.
- Answer questions about the coil or the method directly, using the tool results.

Current design:
{design}"""


class Session:
    def __init__(self, start: Coil, cfg: llm.LLMConfig | None):
        self.start = start
        self.history = [("start", start)]
        self.cfg = cfg
        self.messages: list[dict] = []
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        self.dir = PROJECT_DIR / "sessions" / stamp
        self.log_path = self.dir / "transcript.jsonl"

    @property
    def coil(self) -> Coil:
        return self.history[-1][1]

    def log(self, kind, **data):
        self.dir.mkdir(parents=True, exist_ok=True)
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(tools.dumps({"t": datetime.now().isoformat(timespec="seconds"),
                                 "kind": kind, **data}) + "\n")

    def apply(self, coil: Coil, label: str, request: dict) -> dict:
        """Verify against the current design; on success it becomes current."""
        res = verify(coil, self.coil, request)
        if res["ok"]:
            self.history.append((label, coil))
            self.save(f"design_{len(self.history) - 1:02d}")
        self.log("apply", label=label, coil=coil.to_dict(), request=request, ok=res["ok"],
                 errors=res["errors"])
        return res

    def save(self, name: str) -> dict:
        from . import cad
        return cad.export(self.coil, self.dir / name)

    def undo(self) -> bool:
        if len(self.history) > 1:
            self.history.pop()
            return True
        return False

    def reset(self):
        self.history = self.history[:1]


def _design_text(coil: Coil) -> str:
    d = coil.to_dict()
    d["inductance"] = estimate(coil)
    return json.dumps(d)


def _content_text(msg: dict) -> str:
    text = msg.get("content") or ""
    if isinstance(text, list):  # some APIs return content as a list of chunks
        text = " ".join(c.get("text", "") for c in text if isinstance(c, dict))
    return text.strip()


def run_turn(s: Session, user_text: str, emit) -> None:
    """One user message: let the model call tools until it answers in text."""
    if not s.messages:
        s.messages.append({"role": "system", "content": ""})
    s.messages[0]["content"] = SYSTEM.format(design=_design_text(s.coil))
    s.messages.append({"role": "user", "content": user_text})
    s.log("user", text=user_text)
    before = s.coil

    for _ in range(MAX_STEPS):
        try:
            msg = llm.chat(s.cfg, s.messages, SCHEMAS)
        except llm.LLMError as e:
            s.messages.pop()  # drop the user message so the history stays valid
            emit("error", text=str(e))
            return
        s.messages.append({k: v for k, v in msg.items() if k in ("role", "content", "tool_calls")})
        calls = msg.get("tool_calls") or []
        if not calls:
            break
        for tc in calls:
            name = tc["function"]["name"]
            try:
                args = json.loads(tc["function"]["arguments"] or "{}")
            except json.JSONDecodeError:
                args = {}
            emit("step", name=name, args=args)
            if name == "apply_design":
                req = {"fixed": args.get("fixed", []), "max_extent": args.get("max_extent_mm")}
                if args.get("target_uH") is not None:
                    req.update(target_uH=args["target_uH"], tol_pct=args.get("tol_pct", 5.0))
                try:
                    res = s.apply(tools.coil_from_args(args.get("coil"), s.coil), "assistant", req)
                except (KeyError, TypeError, ValueError) as e:
                    res = {"ok": False, "errors": [{"code": "BAD_COIL", "message": str(e)}]}
                emit("verify", result=res)
            else:
                res = tools.call(name, args, s.coil)
                emit("result", name=name, result=res)
            s.log("tool", name=name, args=args, result=res)
            s.messages.append(llm.tool_result_message(s.cfg, tc, tools.dumps(res)))
    else:
        emit("error", text=f"stopped after {MAX_STEPS} tool calls")

    if s.coil is not before:
        emit("design", before=before, after=s.coil)
    last = s.messages[-1]
    text = _content_text(last) if last["role"] == "assistant" else ""
    s.log("assistant", text=text)
    if text:
        emit("text", text=text)
