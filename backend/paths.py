"""Filesystem paths shared across OpenRx modules."""

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = PROJECT_ROOT / "data"
DB_DATA_DIR = DATA_DIR / "db"
REFERENCE_DATA_DIR = DATA_DIR / "reference"
MAPPINGS_DATA_DIR = DATA_DIR / "mappings"
CATALOGS_DIR = REFERENCE_DATA_DIR / "catalogs"
SYNC_DIR = REFERENCE_DATA_DIR / "sync"
GENERATED_DATA_DIR = DATA_DIR / "generated"

_LEGACY_DB_MIGRATED: set[str] = set()


def ensure_db_data_dir() -> None:
    DB_DATA_DIR.mkdir(parents=True, exist_ok=True)


def resolve_db_path(env_var: str, filename: str) -> str:
    """
    Resolve a SQLite database path.

    Priority:
      1. Explicit env var (absolute or relative path)
      2. data/db/{filename}, migrating from repo root on first access
    """
    custom = os.environ.get(env_var)
    if custom:
        return custom

    ensure_db_data_dir()
    target = DB_DATA_DIR / filename
    legacy = PROJECT_ROOT / filename

    if filename not in _LEGACY_DB_MIGRATED:
        _LEGACY_DB_MIGRATED.add(filename)
        if legacy.exists() and not target.exists():
            legacy.rename(target)
            print(f"  Moved {legacy.name} → {target}")

    return str(target)
