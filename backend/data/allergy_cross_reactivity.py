"""ISMP/CPIC cross-reactivity references — loaded from JSON, no hardcoded drug lists."""

import json
from pathlib import Path

_REFERENCES_FILE = Path(__file__).resolve().parent / "allergy_cross_reactivity.json"


def load_cross_reactivity_rules() -> list[dict]:
    data = json.loads(_REFERENCES_FILE.read_text())
    return data.get("rules", [])


CROSS_REACTIVITY_RULES = load_cross_reactivity_rules()
