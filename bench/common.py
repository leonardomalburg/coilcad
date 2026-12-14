import json
from pathlib import Path

from coilcad.coil import Coil

HERE = Path(__file__).parent


def load_tasks():
    return [json.loads(l) for l in (HERE / "tasks.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]


def load_labels():
    return json.loads((HERE / "labels.json").read_text(encoding="utf-8"))


def load_fixtures():
    return {k: Coil.from_dict(v) for k, v in json.loads((HERE / "fixtures.json").read_text(encoding="utf-8")).items()}
