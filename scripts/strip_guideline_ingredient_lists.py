#!/usr/bin/env python3
"""Remove hardcoded ingredient lists from guideline Python catalog modules."""

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FILES = [
    ROOT / "backend/data/guideline_catalog.py",
    ROOT / "backend/data/guideline_rules_extended.py",
    ROOT / "backend/data/stopp_start_rules.py",
    ROOT / "backend/data/uspstf_rules.py",
]

INGREDIENT_KEYS = (
    "required_any_ingredients",
    "discouraged_ingredients",
    "requires_any_ingredients",
    "also_requires_any_ingredients",
    "trigger_any_ingredients",
    "required_companion_ingredients",
)

PATTERN = re.compile(
    r'("' + r'"|".*?")\s*:\s*\[(?:[^\[\]]|\[[^\]]*\])*\]',
    re.DOTALL,
)


def strip_file(path: Path) -> None:
    text = path.read_text()
    for key in INGREDIENT_KEYS:
        text = re.sub(
            rf'"{key}":\s*\[[^\]]*\]',
            f'"{key}": []',
            text,
            flags=re.DOTALL,
        )
    path.write_text(text)
    print(f"Stripped ingredient lists in {path.name}")


def main() -> None:
    for path in FILES:
        if path.exists():
            strip_file(path)


if __name__ == "__main__":
    main()
