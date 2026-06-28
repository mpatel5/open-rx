#!/usr/bin/env python3
"""Remove label_ingredient anchors from guideline override JSON (RxClass-only matching)."""

import json
from pathlib import Path

JSON_PATH = Path(__file__).resolve().parents[1] / "backend/data/guideline_override_references.json"

DROP = ("label_ingredient", "interacting_label_ingredient")


def main() -> None:
    data = json.loads(JSON_PATH.read_text())
    for rule in data.get("rules", []):
        for key in DROP:
            rule.pop(key, None)
    data["catalog_version"] = 4
    JSON_PATH.write_text(json.dumps(data, indent=2) + "\n")
    print(f"Stripped label anchors from {len(data['rules'])} rules; catalog_version=4")


if __name__ == "__main__":
    main()
