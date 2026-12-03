# OpenRx

OpenRx is a clinical medication safety and optimization engine with a
conversational patient/provider UI. The FastAPI backend runs the same
clinical engines as the CLI; the React frontend walks patients and
clinicians through intake, review, and follow-up in chat.

**Live demo:** [open-rx-vkwz.onrender.com](https://open-rx-vkwz.onrender.com)

**Design principle:** a deterministic engine is the system of record. Every
clinical finding comes from rule-based engines driven by governed, versioned
knowledge snapshots; the LLM extracts input and explains results, but never
originates a clinical decision.

> OpenRx is a research and educational project. It is not a medical device and
> is not intended for clinical use.

Patient help intents cover a full medication review, questions about a
medication, a side effect they’re experiencing, a newly started med, and
lower-cost alternatives.

## What it checks

- **Safety** — drug–drug interactions, allergies, contraindications,
  duplicate therapy, geriatric (Beers) criteria
- **Dosing** — renal/hepatic adjustments from DailyMed labels, pediatric and
  weight-based dosing, pregnancy and lactation safety
- **Optimization** — deprescribing, pill burden, guideline adherence,
  cost optimization (Cost Plus Drugs catalog), suggested regimen with
  per-drug actions and evidence tiers
- **Data quality** — record completeness scoring by clinical domain, and
  conflict detection when the record disagrees with itself (duplicate doses,
  contradictory lab values, medications without a documented indication)

## Setup

Requires Python 3.12 and, for OCR input, a local
[Tesseract](https://github.com/tesseract-ocr/tesseract) install.

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
```

Optional environment variables (via `.env` or the shell):

| Variable | Purpose |
|----------|---------|
| `GROQ_API_KEY` | LLM extraction, assistant answers, and note polish (analysis still runs without it; chat/assistant features degrade) |
| `OPENRX_REFERENCES_DB`, `OPENRX_GUIDELINES_DB`, `OPENRX_DOSE_RULES_DB` | Override default SQLite paths under `data/db/` |
| `OPENRX_SPL_BULK_DB` | Override path to the DailyMed SPL bulk SQLite used for med autocomplete |
| `OPENRX_SKIP_PIPELINE_WARM` | Skip cache warm-up (used by tests) |
| `VITE_API_URL` | Frontend API base (defaults to `http://127.0.0.1:8000`) |

### Medication autocomplete (DailyMed)

Prefer a local `data/db/openrx_spl_bulk.db` (gitignored; large). When that
file is missing or has no hits, autocomplete falls back to the live DailyMed
search API — so network access is required without the bulk DB. Point
`OPENRX_SPL_BULK_DB` at another path if your copy lives elsewhere.

## Run the app

Two terminals (venv activated for the API):

```bash
# Terminal 1 — API (http://127.0.0.1:8000)
uvicorn backend.api:app --reload --port 8000

# Terminal 2 — UI (http://127.0.0.1:5173)
cd frontend && npm install && npm run dev
```

## CLI

```bash
python run.py <path_to_pdf_txt_or_image> [flags]

# Examples
python run.py examples/demo_inputs/test_polypharmacy.txt
python run.py examples/demo_cases/OpenRx_Sample_Input.pdf --summary
python run.py case.pdf --note pharmacist-soap
```

Flags: `--json`, `--prescriber-only`, `--patient-only`,
`--summary|--standard|--full`, and
`--note pharmacist-soap|physician-soap|patient-education` for role-specific
SOAP / education notes. The full structured result is always written to
`output.json`.

Programmatic entry point: `backend.pipeline.orchestrator.execute_pipeline()`.

## Tests

```bash
pytest tests/ -q
```

For faster local runs (skips DailyMed dose enrichment):

```bash
PYTHONPATH=. OPENRX_SKIP_DAILYMED_DOSE_ENRICH=1 pytest tests/ -q
```

Frontend lib unit tests (Node’s built-in test runner):

```bash
cd frontend && node --test src/lib/*.test.js
```

The pytest suite includes an offline validation harness
(`tests/validation/`) that runs structured patient scenarios — missing labs,
conflicting labs, dialysis, polypharmacy, pregnancy-unknown, and more —
against the core engines with behavioral assertions.

## Clinical knowledge & migration

Clinical findings are driven by **governed knowledge snapshots** under
`data/knowledge_snapshots/`, not hardcoded JSON catalogs. The zero-legacy
cutover is complete for guideline optimizer rules (all 15 catalog entries
`catalog_retired`). Production also runs **AGS Beers deprescribing** criteria
and **NIDA TAPS** from the active combined snapshot
`snap_2026_08_guideline_taps_combined_v1` (18 source-extracted criteria + TAPS).

| Topic | Doc |
|-------|-----|
| Production snapshot / ops | [`docs/production-operations.md`](docs/production-operations.md) |
| Bridge → source promotion (incl. Beers) | [`docs/content-expansion-bridge-to-source.md`](docs/content-expansion-bridge-to-source.md) |
| Migration coverage & parity tests | [`docs/governed-guideline-migration-coverage.md`](docs/governed-guideline-migration-coverage.md) |
| CI family migration status | [`docs/clinical-intelligence-migration.md`](docs/clinical-intelligence-migration.md) |
| Legacy catalog audit | [`docs/phase-1-hardcoded-clinical-removal-audit.md`](docs/phase-1-hardcoded-clinical-removal-audit.md) |
| Architecture | [`docs/architecture.md`](docs/architecture.md) |

Governed-only mode (no active snapshot → zero findings):

```bash
export OPENRX_REQUIRE_GOVERNED_KNOWLEDGE=1
```

## Project layout

```
run.py                  CLI entry point
backend/api.py          FastAPI app (analyze, intake, autocomplete, assistant)
backend/pipeline/       Orchestration, input parsing (PDF/OCR/LLM), caching
backend/services/       Clinical engines (safety, dosing, optimization,
                        evidence, adaptive intake, reports, …)
data/reference/         Curated clinical catalogs (many retired; governed snapshots authoritative)
data/knowledge_snapshots/  Governed criteria + policy snapshots
data/db/                Runtime SQLite (gitignored caches + optional SPL bulk)
examples/               Demo input files (demo_cases/, demo_inputs/)
scripts/                Data build, sync, and validation utilities
tests/                  Pytest suite + validation harness
docs/                   Architecture and patient-input contract docs
frontend/               React + Vite conversational UI (talks to the API)
```

## Evidence sources in this repository

The ingestion code supports a wide range of professional-society guidelines,
but the full extracted text of copyrighted guidelines is not published here.
Public-domain sources (CDC, USPSTF) are included; to rebuild the full guideline
corpus, run the ingestion scripts in `scripts/` against your own licensed or
publicly available copies.

## Team

Built at the University of Pennsylvania by Mitesh Patel (software architect and
lead developer), with Rui Guan, Priyal Amin, Fan Zhang, and Liu Yang.
