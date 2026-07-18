# OpenRx architecture

This document describes how OpenRx turns a patient medication list into ranked, auditable clinical findings and reports.

## Clinical pipeline (canonical path)

Every safety and optimization engine converges on one presentation spine:

```
Patient + medication list
        │
        ▼
Normalization (RxNorm)
        │
        ▼
Clinical Engines
 ├─ Interactions          (openFDA / DailyMed labels)
 ├─ Contraindications     (curated rules + label scan)
 ├─ Allergies             (RxNorm normalize → DailyMed label scan)
 ├─ Renal dose            (FDA label bands + curated overrides)
 ├─ Hepatic dose          (Child-Pugh + label/consensus)
 ├─ Pregnancy             (curated rules + MotherToBaby)
 ├─ Lactation             (curated rules + LactMed + labels)
 ├─ Pediatric dose        (label mg/kg rules; dose report path)
 ├─ Deprescribing         (Beers / STOPP-inspired catalog)
 └─ Guideline RAG          (condition routing → retrieval → topics → optimizer)
        │
        ▼
emit_finding()             backend/services/findings/emitter.py
        │
        ▼
Canonical Finding          backend/models/finding.py
        │
        ▼
Evidence validation        backend/services/findings/validation.py
        │
        ▼
Ranking                    backend/services/findings/ranking.py
        │
        ▼
Explainability             backend/services/findings/explainability.py
  (monitoring, alternatives, consequences, follow-up — from source data only)
        │
        ▼
Audit metadata             backend/services/findings/audit.py
  (rule_id, engine, patient_context_used, evidence_snapshot, emitted_at,
   source_version, retrieval metrics for RAG)
        │
        ▼
Reports / API              backend/services/reports/
  findings_catalog → executive summary → ranked sections → public view
```

### Design rules

1. **Evidence at emit time** — Every `Finding` must carry traceable `Evidence` (source, URL, citation or excerpt) when created. Engines do not invent clinical text in Python; they copy from curated JSON, DailyMed/openFDA labels, or retrieved guideline chunks.

2. **One priority order** — `rank_findings()` runs once in the report generator. Executive summary, immediate actions, and detailed sections all slice the same ranked list (`backend/services/findings/presentation.py`).

3. **Explainability from sources** — Optional fields (`monitoring`, `alternatives`, `potential_consequence`, `follow_up`) are extracted from rule payloads and attached catalogs, not generated ad hoc.

4. **Audit at emit time** — Each finding records which rule/engine fired, which patient facts triggered it, a frozen evidence snapshot, and (for guideline RAG) retrieval metrics (`route`, `chunks_retrieved`, `chunks_used`, `similarity_scores`, `retriever`, `index_version`).

### Guideline RAG sub-pipeline

Condition-routed retrieval is a custom stack (SQLite + sentence-transformers), not Haystack:

```
Patient conditions + labs
        │
        ▼
condition_router.py        data/reference/guideline_routes/guideline_routes.json
        │
        ▼
guidelines_retriever.py    embed query → cosine search → metadata filter by route
        │
        ▼
guideline_recommendations.py   topics + calculator score gates
        │
        ▼
guideline_optimizer_rules.py   curated gaps enriched with RAG evidence
        │
        ▼
emit_catalog_rule_finding() + evidence_from_rag()
```

Index build (offline): `scripts/build_guideline_index.py` → crawler → chunker → embedder → `openrx_guidelines.db`.

### Key modules

| Stage | Location |
|-------|----------|
| Orchestration | `backend/pipeline/orchestrator.py` |
| Report assembly | `backend/services/reports/generator.py` |
| Finding model | `backend/models/finding.py` |
| Emit + adapters | `backend/services/findings/emitter.py`, `adapters.py` |
| Catalog merge | `backend/services/reports/finding_catalog.py` |
| Public API shape | `backend/services/reports/public_view.py` |

### Engine → emit coverage

| Engine family | Primary module | Emit-time wired |
|---------------|----------------|-----------------|
| Interactions | `services/safety/interactions.py` | Yes |
| Contraindications | `services/safety/contraindications.py` | Yes |
| Allergies | `services/safety/allergies.py` | Yes |
| Renal / hepatic | `services/dosing/label_engine.py` | Yes |
| Pregnancy / lactation | `services/safety/pregnancy_dosing.py`, `lactation.py` | Yes |
| Pediatric | `services/dosing/adjustments.py`, `label_engine.py` | Label report (not yet canonical Finding emit) |
| Deprescribing | `services/optimization/deprescribing.py` | Yes |
| Geriatric safety | `services/safety/geriatric_safety.py` | Yes (catalog + FDA geriatric label) |
| Guideline RAG | `services/optimization/guidelines.py` | Yes (optimizer + retrieved evidence) |

---

## Request flow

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
              ├── services.safety.*          (engines above)
              ├── services.dosing.*          (renal, hepatic, pediatric, labs)
              ├── services.optimization.*    (guidelines, deprescribing, cost, pill burden)
              ├── collect_pipeline_findings()
              ├── rank_findings()
              ├── build_findings_catalog_from_findings()
              └── build_executive_summary() + public views
```

---

## Repository layout

```
open-rx/
├── run.py
├── requirements.txt
├── data/
│   ├── db/                         # Runtime SQLite (API caches + rules + catalogs)
│   │   ├── openrx_rxnorm_cache.db
│   │   ├── openrx_dailymed_cache.db
│   │   ├── openrx_openfda_cache.db
│   │   ├── openrx_guidelines.db        # Guideline RAG index (built offline)
│   │   ├── openrx_references.db
│   │   └── openrx_dose_rules.db
│   ├── reference/                  # Curated JSON catalogs (contraindications, routes, …)
│   └── generated/
├── backend/
│   ├── models/finding.py           # Canonical Finding + Evidence
│   ├── services/
│   │   ├── normalization/          # RxNorm, matcher, sig_parser
│   │   ├── evidence/               # DailyMed, openFDA, guideline RAG stack
│   │   ├── safety/                 # Interactions, allergies, contraindications, …
│   │   ├── dosing/                 # Label engine, renal/hepatic/pediatric, calculators
│   │   ├── optimization/           # Guidelines, deprescribing, cost, formulary
│   │   ├── findings/               # emit, rank, explainability, audit, adapters
│   │   └── reports/                # Generator, formatter, public_view, catalog
│   └── pipeline/
│       ├── orchestrator.py
│       ├── cache.py
│       └── workflow.py
├── scripts/
│   └── build_guideline_index.py
├── tests/
└── docs/
    ├── architecture.md             # This file
    └── patient-input.md
```

Empty placeholder modules from the product spec are **not** created until the feature exists.

---

## Patient input

Reproductive checks and dose-adjustment engines require documented **patient flags** (`pregnant`, `breastfeeding`) and **labs/vitals** (eGFR, Child-Pugh components, weight, height, TDM levels). See [patient-input.md](./patient-input.md) for field names, text phrases, and demo files.

---

## Import paths

Use `backend.services.*` for domain logic and `backend.pipeline.*` for orchestration.

- **`pipeline/`** — orchestration, request cache, input workflow only
- **`services/findings/`** — canonical finding pipeline (emit → rank → present)
- **`services/evidence/`** — external HTTP + SQLite caches + guideline RAG
- **`services/reports/`** — catalog, executive summary, formatter, public API shapes

For product context and MVP scope, see [OpenRx_Product_Spec.md](../OpenRx_Product_Spec.md).
