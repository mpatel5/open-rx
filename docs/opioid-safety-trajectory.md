# OpenRx Opioid Safety Trajectory

## Purpose

OpenRx Opioid Safety Trajectory identifies whether a patient's **opioid-related clinical picture appears stable, improving, or becoming more concerning over time**, so clinicians can investigate and intervene earlier.

It is **not** an addiction predictor, abuse score, or opioid use disorder (OUD) diagnostic tool.

Clinical objective:

> Detect concerning opioid-related trajectories early, understand what is driving the change, reassess underlying pain and treatment response, and connect the patient with appropriate care before preventable opioid-related harm occurs.

## Clinical vocabulary (do not interchange)

| Concept | Meaning in OpenRx |
| --- | --- |
| Physical dependence | Expected physiologic adaptation to prescribed opioids; **not** addiction/OUD |
| Tolerance | Need for higher dose for same effect; not automatically misuse |
| Opioid misuse | Use outside prescribed intent; requires clinical determination |
| Opioid use disorder | Clinical diagnosis; **never** inferred from trajectory alone |
| Overdose risk | Safety concern related to exposure/combinations/history |
| Persistent opioid use | Ongoing exposure pattern over time |
| Escalating opioid exposure | Increasing exposure pattern when measurable |

Prefer language: opioid-related risk, opioid safety, concerning trajectory, increasing clinical concern, additional assessment may be warranted.

Avoid: addict, drug seeker, opioid abuser, becoming addicted, patient will develop OUD.

## Architecture (reuse, do not fork)

```
Patient Data
→ Medication Normalization (existing)
→ Leakage-safe observation filter (as_of / prediction_date)
→ Longitudinal Opioid Feature Builder
→ Opioid Safety Trajectory Engine (deterministic)
→ Persist assessment + ML feature snapshot (SQLite)
→ Structured payload inside substance_related_risk report
→ Policy / prioritization (existing severity hierarchy)
→ Clinician / patient reports
→ LLM explanation of structured findings only
```

Package:

`backend/services/knowledge/substance_related_risk/opioid_trajectory/`

Mounted as `opioid_safety_trajectory` on the governed substance-related risk report. **No new Clinical Intelligence family** was added.

## Persistent trajectory history

Assessments are durable (not request-scoped only).

- Database: `data/db/opioid_trajectory.db` (override with `OPENRX_OPIOID_TRAJECTORY_DB`)
- Init pattern: `CREATE TABLE IF NOT EXISTS` on connect (same convention as screening sessions / clinician registry; no Alembic)
- Tables:
  - `opioid_trajectory_assessments` — clinical assessment records
  - `opioid_ml_feature_snapshots` — versioned research feature rows
  - `opioid_outcome_labels` — explicitly supplied validated labels only

Historical assessments retain their original `rule_version` / `feature_version`. Retries are idempotent on `(patient_id, assessment_date, rule_version, feature_version)` and **do not overwrite** prior rows.

Retrieve history:

```python
from backend.services.knowledge.substance_related_risk.opioid_trajectory import (
    get_opioid_trajectory_history,
)

get_opioid_trajectory_history(patient_id)
```

Clinician UI shows chronological states when ≥2 persisted assessments exist; otherwise **Insufficient longitudinal history** (no invented prior states).

Patient UI never receives research feature rows or ML architecture details.

## Longitudinal clinical features

`OpioidTrajectoryFeatures` captures observation counts, medication class exposure, optional pain/function fields, documented history flags, screening status, and data completeness.

**Missing stays unknown.** Examples:

- Missing pain score ≠ pain controlled
- Missing substance-use history ≠ no substance-use history
- Missing dose ≠ zero MME

## Trajectory states and direction

States: `insufficient_data` | `stable` | `emerging_concern` | `increasing_risk` | `high_concern`

Direction: `improving` | `stable` | `worsening` | `insufficient_history`

### Transparent v1 classification rules

1. No active opioid → `insufficient_data` (no inappropriate warning).
2. Active opioid with fewer than two dated observations → `insufficient_data`.
3. Documented prior overdose / OUD / opioid adverse event → `high_concern`.
4. Opioid + benzodiazepine overlap (governed concurrent-CNS pattern) alone → `emerging_concern`.
5. Overlap **plus** additional active observational pattern (e.g., persistent documented pain) → `increasing_risk`.
6. Otherwise with adequate history → `stable`.

**Observational-only factors** (multiple prescribers, prolonged exposure counts, etc.) may be detected and displayed but **do not escalate state alone** until governed evidence authorizes thresholds.

## ML feature snapshot V1

Constant: `OPIOID_ML_FEATURE_VERSION = "opioid_ml_features_v1"`

Schema module: `ml_features.py` → `OpioidMLFeatureSnapshotV1`

Separate from clinical report JSON. Includes explicit:

- `prediction_date`
- `observation_start` / `observation_end`
- `feature_version`

Unavailable fields (MME series, fill-day counts, prescriber/pharmacy counts without identifiers) remain **null**. Do not silently change V1 semantics later — create V2.

## Observation windows and leakage prevention

Default observation window: previous **365 days** ending on `prediction_date`.

Helpers in `windows.py`:

- `build_observation_window`
- `filter_observations_for_prediction`
- `assert_no_future_leakage`

For `prediction_date = X`, ignore observations / diagnoses / screening / medication events / outcomes / trajectory assessments after X.

## Prediction horizons (representation only)

`PredictionTarget(outcome=..., horizon_days=...)`

Supported outcomes (separate — not one addiction score):

- `incident_oud`
- `overdose`
- `persistent_opioid_use`
- `escalating_opioid_exposure`
- `unsafe_medication_combination`

No probabilities are computed yet.

## Outcome labels (schema only)

`OpioidOutcomeLabel` requires an explicit `label_source`. Forbidden heuristics include inferring OUD from prescriptions, benzo overlap, prolonged therapy, trajectory state, or MME.

Unlabeled feature rows remain unlabeled (`outcome_occurred = null`).

## Research dataset builder / export

Research-only (not invoked during clinical analysis):

```python
build_opioid_prediction_dataset(target="incident_oud", horizon_days=180)
export_opioid_prediction_dataset(path, fmt="jsonl")  # or csv
```

- Default export uses `research_subject_key` (hashed), not direct `patient_id`
- No parquet dependency
- No external transmission
- LLM must not receive the full ML export

## Privacy separation

| Clinical runtime | Research construction |
| --- | --- |
| Trajectory assessment for care team | Feature snapshots + optional validated labels |
| Patient-safe Medication Safety copy | Local CSV/JSONL export |
| Disabled predictor | Future training/validation only |

## MME

MME conversion factors are **not authored** (`mme_conversion_factors_pending.json`). Feature store keeps `current_mme = null`, `mme_status = unavailable`.

## Intervention pathway

When trajectory is concerning, structured clinician considerations cover:

- Reassess source of pain / underlying condition
- Treatment review (no abrupt discontinuation instructions)
- Opioid safety / naloxone reuse messaging
- Further validated substance-use or OUD assessment when indicated
- Specialist evaluation when clinically appropriate

## LLM boundaries

The LLM may only explain structured findings. It must not diagnose OUD/addiction, change trajectory state, invent history, recommend abrupt opioid discontinuation, or consume research exports.

## Predictive-model interface (future)

```
Persisted Patient History
        ↓
Feature Snapshot V1
        ↓
OpioidRiskPredictor
        ↓
Defined outcome + horizon
        ↓
Probability
        ↓
Clinical Intelligence / Governance
```

Default today: `status = disabled`, `probability = null`.

### First research proposal (not validated)

- Outcome: `incident_oud`
- Horizon: 180 days
- Observation window: previous 365 days
- Question: using information from the prior 12 months, estimate probability of newly documented OUD in the next 6 months
- First model: **logistic regression**, then compare gradient-boosted trees; temporal models only if justified

Full research specification: [`docs/research/opioid-incident-oud-180d.md`](./research/opioid-incident-oud-180d.md)  
Code metadata: `INCIDENT_OUD_180D_STUDY`, `list_ml_feature_names_v2()` in `ml_features.py`.

### Planned evaluation metrics

AUROC, AUPRC, calibration curve, Brier score, sensitivity, specificity, PPV, NPV, subgroup performance, false alerts per patient/clinician, missing-data robustness. Accuracy alone is not sufficient.

## Pain & Function longitudinal tracking

Pain/function feeds **Opioid Safety Trajectory** (not a separate CI family).

Module: `pain_function.py` (`PAIN_FUNCTION_FEATURE_VERSION = opioid_pain_function_features_v1`)

### Supported fields (when documented)

- Pain: score, scale, location, diagnosis, duration, descriptive trend
- Function: status, score/scale, goal + goal status, descriptive trend
- Treatment benefit: `improving | partial_benefit | stable | no_documented_improvement | worsening | unknown`
- Therapy history: non-opioid therapies, PT, procedures
- Specialist involvement when explicitly listed

### Missing-data rules

Missing pain/function/treatment-response stays **unknown**. Never infer controlled pain, uncontrolled pain, improved function, or “no improvement” from absence of documentation.

`no_documented_improvement` ≠ proven “no improvement.”

### Trends

Directions: `improving | stable | worsening | insufficient_history | unavailable`

Numeric pain deltas are **descriptive only** — not labeled clinically significant without governed evidence.

### Combined patterns (observational only)

Example wording when data support all parts:

> Opioid exposure has increased while documented pain and functional status have not meaningfully improved.

If function is missing:

> Opioid exposure has increased while documented pain has not improved. Functional-response data are unavailable.

These factors do **not** independently escalate trajectory state.

### ML feature versioning

- V1 (`opioid_ml_features_v1`) unchanged
- V2 (`opioid_ml_features_v2`) adds pain/function longitudinal fields
- Pain/function snapshots also persist in `opioid_pain_function_snapshots` in the same OST SQLite DB

### Persistence / leakage

Pain/function observations after `prediction_date` are excluded from ML snapshots. Historical PF snapshots remain reproducible with feature version + as_of_date.

### Clinician / patient presentation

- Clinician: expanded Pain and Function + Persistent Pain / Further Evaluation sections (diagnosis, trends, goals, therapies, specialists, data gaps)
- Patient: non-stigmatizing language emphasizing discussion of pain and daily activities — no addiction percentages

## Demo

`demo.py` can rebuild and optionally **persist** Jan→Aug assessments.

Under current governed escalators the durable sequence is typically:

`insufficient_data → stable → stable → increasing_risk → increasing_risk`

(May stays stable because persistent pain / prolonged exposure are observational-only; July becomes increasing_risk when benzo overlap coincides with those factors.) Deterministic rules are not altered merely to force “Emerging Concern” into the demo.

## Governance

New clinical thresholds that change classification or interventions must go through existing knowledge governance. Candidate opioid/naloxone criteria remain inactive until activated through that process. Research labels and any future predictive influence on care require clinical/governance review.
