"""Load RxClass combination seeds for pill-burden suggestions."""

import json
from pathlib import Path

_SEEDS_FILE = Path(__file__).resolve().parent / "combination_rxclass_seeds.json"


def load_combination_seeds() -> list[dict]:
    data = json.loads(_SEEDS_FILE.read_text())
    return data.get("seeds", [])
