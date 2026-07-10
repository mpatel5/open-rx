# OpenRx

OpenRx is a clinical medication safety and optimization engine. It ingests a
patient's medication list and context from a PDF, image, or text file, runs a
battery of clinical reasoning engines, and produces prescriber- and
patient-facing reports plus a full structured JSON payload.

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
| `GROQ_API_KEY` | Enables LLM-assisted medication extraction (falls back to regex parsing without it) |
| `OPENRX_REFERENCES_DB`, `OPENRX_GUIDELINES_DB`, `OPENRX_DOSE_RULES_DB` | Override default SQLite paths under `data/db/` |
| `OPENRX_SKIP_PIPELINE_WARM` | Skip cache warm-up (used by tests) |

## Usage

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

The suite includes an offline validation harness
(`tests/validation/`) that runs structured patient scenarios — missing labs,
conflicting labs, dialysis, polypharmacy, pregnancy-unknown, and more —
against the core engines with behavioral assertions.

## Project layout

```
run.py                  CLI entry point
backend/pipeline/       Orchestration, input parsing (PDF/OCR/LLM), caching
backend/services/       Clinical engines (safety, dosing, optimization,
                        evidence, data_availability, documentation, reports)
data/reference/         Curated clinical catalogs seeded into SQLite
examples/               Demo input files (demo_cases/, demo_inputs/)
scripts/                Data build, sync, and validation utilities
tests/                  Pytest suite + validation harness
docs/                   Architecture and patient-input contract docs
frontend/               React UI (not yet wired to a backend API)
```
