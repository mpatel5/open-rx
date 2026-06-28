"""Reusable RxClass keyword groups — clinical reference data, not matching logic."""

import json
from pathlib import Path

_GROUPS_FILE = Path(__file__).resolve().parent / "rxclass_keyword_groups.json"


def load_rxclass_groups() -> dict[str, dict]:
    data = json.loads(_GROUPS_FILE.read_text())
    return data.get("groups", {})


def rxclass_keywords(group_id: str) -> list[str]:
    group = load_rxclass_groups().get(group_id) or {}
    return list(group.get("keywords") or [])
