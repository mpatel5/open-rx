# OpenRx architecture

## Layout

```
open-rx/
├── run.py
├── requirements.txt
├── data/
│   ├── db/                         # All runtime SQLite (API caches + rules + catalogs)
│   │   ├── openrx_rxnorm_cache.db      # RxNorm HTTP cache
│   │   ├── openrx_dailymed_cache.db    # DailyMed HTTP cache
│   │   ├── openrx_openfda_cache.db     # openFDA HTTP cache
│   │   ├── openrx_costplus.db          # Cost Plus catalog
│   │   ├── openrx_references.db        # CPIC rules
│   │   └── openrx_dose_rules.db        # FDA dose rules
│   ├── reference/                  # Manifest, CPIC catalog, sync mappings
│   ├── mappings/                   # Dose-rule seed ingredient list
│   ├── guidelines/         # Reserved for synced guideline assets
│   ├── formularies/        # Reserved for formulary files
│   └── generated/          # Script output / ops artifacts
├── backend/
│   ├── config.py           # Config entry point
│   ├── db.py               # DB/cache entry point
│   ├── paths.py            # Shared filesystem paths
│   ├── services/
│   │   ├── normalization/  # rxnorm, matcher, sig_parser
│   │   ├── evidence/       # dailymed, openfda, cms, costplus, fda_labels
│   │   ├── safety/         # interactions, allergies, duplicate_therapy, contraindications
│   │   ├── dosing/         # parser, label_engine, override_engine, lab, adjustments, calculators
│   │   ├── optimization/   # cost, formulary, alternatives, guideline_optimizer, guidelines, …
│   │   └── reports/        # generator (clinical report assembly)
│   ├── pipeline/
│   │   ├── orchestrator.py
│   │   ├── stages.py
│   │   ├── cache.py        # Request-scoped evidence bus
│   │   └── workflow.py     # Input extraction
│   ├── utils/              # sqlite_util, rxnorm_rate_limit
│   └── data/               # Python helpers (catalog loaders) — not static JSON
├── scripts/
├── tests/
├── docs/
└── frontend/
```

Empty placeholder modules from the product spec (models/, schemas/, ndc.py, pregnancy.py, pdf reports, etc.) are **not** created until the feature exists.

## Pipeline flow

```
run.py / routes/analyze.py
        │
        ▼
execute_pipeline()              pipeline/orchestrator.py
        │
        ├── workflow.process_input()
        ├── normalization.rxnorm.normalize_medications()
        ├── optimization.costplus_loader.ensure_costplus_products()
        └── reports.generator.build_clinical_report()
              ├── services.safety.*
              ├── services.optimization.*
              └── services.evidence.*
```

## Patient input

Reproductive checks and dose-adjustment engines require documented **patient flags** (`pregnant`, `breastfeeding`) and **labs/vitals** (eGFR, Child-Pugh components, weight, height, TDM levels). See [patient-input.md](./patient-input.md) for field names, text phrases, and demo files.

## Import paths

Use `backend.services.*` for domain logic and `backend.pipeline.cache` / `workflow` / `orchestrator` for pipeline wiring.

- **`pipeline/`** — orchestration, request cache, input workflow only
- **`services/*`** — domain logic
- **`services/evidence/*`** — external HTTP + SQLite cache keys
