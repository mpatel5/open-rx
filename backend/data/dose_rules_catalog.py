"""
DailyMed SPL index for dose rule seeding.

Only ingredient names — no dose bands. Rules are parsed from fetched FDA labels
and stored in openrx_dose_rules.db.
"""

from pathlib import Path

from backend.paths import MAPPINGS_DATA_DIR

CATALOG_VERSION = 3

_SEED_FILE = MAPPINGS_DATA_DIR / "dose_rule_seed_ingredients.txt"


def load_seed_ingredients() -> list[str]:
    if not _SEED_FILE.exists():
        return []
    ingredients = []
    for line in _SEED_FILE.read_text().splitlines():
        name = line.strip()
        if name and not name.startswith("#"):
            ingredients.append(name)
    return ingredients
