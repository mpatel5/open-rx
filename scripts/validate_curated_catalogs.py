#!/usr/bin/env python3
"""Validate evidence metadata on active curated JSON rule catalogs."""

from __future__ import annotations

import sys

from backend.reference_db import load_contraindication_critical_catalog
from backend.services.reports.evidence_metadata import validate_curated_catalog_rules


CATALOG_LOADERS = [
    ("critical_contraindications", load_contraindication_critical_catalog),
]


def main() -> int:
    failed = False
    for name, loader in CATALOG_LOADERS:
        catalog = loader()
        errors = validate_curated_catalog_rules(catalog)
        if errors:
            failed = True
            print(f"{name}:")
            for error in errors:
                print(f"  - {error}")
        else:
            print(f"{name}: ok")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
