"""Grade a submitted answer against the hidden label.

Labels never reach the model. Design answers are checked by building the
solid and running the verifier with the label's constraints.
"""

from coilcad.coil import Coil
from coilcad.verify import verify


def grade(submit_args: dict | None, label: dict, start: Coil) -> dict:
    if not submit_args:
        return {"pass": False, "failure": "NO_SUBMIT"}
    action = submit_args.get("action")
    if action not in label["accept"]:
        return {"pass": False, "failure": f"WRONG_ACTION:{action}->{'/'.join(label['accept'])}"}
    if action != "design":
        return {"pass": True}

    try:
        merged = {**start.to_dict(), **(submit_args.get("coil") or {})}
        merged.pop("derived", None)
        coil = Coil.from_dict(merged)
    except (KeyError, TypeError, ValueError):
        return {"pass": False, "failure": "BAD_COIL"}

    res = verify(coil, start, label["check"])
    if res["ok"]:
        return {"pass": True, "L_uH": res["inductance"]["L_uH"]}
    codes = sorted({e["code"] for e in res["errors"]})
    return {"pass": False, "failure": ",".join(codes), "errors": res["errors"]}
