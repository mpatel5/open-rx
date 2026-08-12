# Research Specification: `incident_oud_180d`

**Status:** Research proposal — **not** clinically validated  
**Feature schema:** `opioid_ml_features_v2`  
**Predictor status required:** `disabled` (`probability = null`) until governance-approved validation  
**Document purpose:** Define the first OpenRx opioid predictive-model study scientifically **before** obtaining a training dataset

---

## 0. Existing OpenRx components this study reuses

Do not rebuild these systems. The study should consume them.

| Component | Location / constant | Role for this study |
| --- | --- | --- |
| ML feature schema V2 | `OPIOID_ML_FEATURE_VERSION_V2` / `OpioidMLFeatureSnapshotV2` | Frozen candidate feature row |
| Feature builder | `build_ml_feature_snapshot_v2` | Leakage-safe feature construction |
| Observation window | `DEFAULT_OBSERVATION_WINDOW_DAYS = 365` | Aligns with proposed 365-day lookback |
| Leakage filters | `filter_observations_for_prediction`, `assert_no_future_leakage` | Index-date cutoff enforcement |
| Outcome schema | `PredictionTarget`, `OpioidOutcomeLabel`, `LABEL_VERSION` | Explicit labels only; heuristics forbidden |
| First proposal target | `first_research_proposal_target()` → `incident_oud` / 180d | Matches this study |
| Research export | `build_opioid_prediction_dataset` / CSV+JSONL | Offline tabular construction |
| Persistence | `opioid_ml_feature_snapshots`, `opioid_outcome_labels` | Durable features + validated labels |
| Pain & Function | `pain_function.py` fields in V2 | Optional richer predictors when available |
| Trajectory states | Deterministic OST engine | **Clinical runtime only** — not outcome labels, not training targets |
| Predictor interface | `DisabledOpioidRiskPredictor` | Remains disabled; future plug-in after validation |

**Explicit non-inputs for labeling:** opioid duration, MME, benzo overlap, multiple prescribers/pharmacies, persistent pain, naloxone recommendation, trajectory state. These may be **features** (when available) but must never define the OUD outcome.

Schema introspection helper (research-only): `list_ml_feature_names_v2()` and study metadata `INCIDENT_OUD_180D_STUDY` in `ml_features.py`.

---

## 1. Prediction problem

### Research question

> Using the previous 365 days of available patient history, can OpenRx predict newly documented opioid use disorder during the following 180 days?

### Formal definition

| Element | Proposed value | Status |
| --- | --- | --- |
| Study / model id | `incident_oud_180d` | Proposed |
| Outcome name | `incident_oud` | Aligns with `SUPPORTED_OUTCOMES` |
| Prediction horizon | **180 days** | Proposed |
| Observation window | **365 days** ending on index date | Aligns with OpenRx default |
| Index / prediction date | Cohort-specific; see §3 | Proposed |
| Feature version | `opioid_ml_features_v2` | Freeze before training |

### Timeline diagram

```text
          OBSERVATION WINDOW                  OUTCOME WINDOW
<------------------------------------>|<------------------------->
          Previous 365 days            Prediction date     180 days
                                              ↑
                                          Index date

Features: only events with event_date ≤ index date
Label: newly documented OUD with outcome_date in (index, index+180]
Washout: no qualifying OUD documentation in the washout period ending at index
```

The model must use **only** information available on or before the prediction/index date.

---

## 2. Eligible cohort (proposed — not finalized)

All criteria below are **preliminary** until dataset selection and clinical/epidemiologic review.

### Proposed inclusion

1. **Adults** (e.g., age ≥ 18 at index) — exact age floor TBD by dataset policy.
2. **Prescription opioid exposure** during the observation window (or a short recent opioid exposure criterion, e.g., ≥1 opioid fill in the 90 days before index) — exact exposure definition TBD.
3. **Sufficient longitudinal history** to construct the observation window (at least 365 days of observable enrollment/coverage before index, or documented continuous observation).
4. **Sufficient follow-up** after index to ascertain the 180-day outcome (alive and observable through index+180, or death/loss-to-follow-up handled with an explicit censoring rule — TBD).

### Proposed exclusion

1. Qualifying **pre-existing OUD** during the washout period (see §3).
2. Incomplete observation window (cannot establish feature timing).
3. Ambiguous identity / non-linkable medication and diagnosis streams.

### Alternatives (document for sensitivity analyses)

| Alternative | Rationale | Tradeoff |
| --- | --- | --- |
| Require ≥2 opioid fills in 180d before index | Reduces incidental short courses | Shrinks cohort; may select higher-risk patients |
| Require chronic opioid (≥90 continuous days) | Matches “longitudinal opioid therapy” narrative | Misses early incident OUD among shorter exposures |
| Include all opioid-exposed adults without chronicity filter | Larger N / more positives | More heterogeneity; lower outcome prevalence |
| Restrict to primary-care vs surgical discharge cohorts | Cleaner clinical context | Limited external validity |

**Rationale for starting with opioid-exposed adults:** the clinical product question is about people already on opioids whose trajectory may become concerning — not general-population OUD incidence.

---

## 3. Incident vs pre-existing OUD (washout)

The target is **newly documented OUD**, not prevalent OUD.

### Misclassification risk

Patients with previously undocumented OUD may appear as “incident” when first coded during the outcome window. This is an inherent limitation of diagnosis-based labeling and must be discussed in any results paper.

### Proposed washout approaches (not validated)

| Option | Definition (candidate) | Pros | Cons |
| --- | --- | --- | --- |
| **A. Observation-window washout** | No qualifying OUD code/indicator in the 365 days before index | Aligns with feature window; simple | Misses OUD documented >365d earlier still “prevalent” |
| **B. Extended washout** | No qualifying OUD in e.g. 2–5 years before index (or all available lookback) | Stronger incident purity | Needs longer continuous data; shrinks cohort |
| **C. Lifetime / all-available lookback** | No OUD ever before index in the dataset | Closest to “incident” | Dataset-dependent; left-censoring bias |
| **D. Treatment-aware washout** | Also exclude OUD treatment (e.g., MOUD) before index | Captures clinical OUD care | Treatment codes ≠ diagnosis; policy varies |

**Data requirements for washout:** dated diagnosis (and/or treatment) records with reliable onset dates; continuous enrollment or clear observability flags.

**Recommendation for first experiment (preliminary):** Option **B** when data allow (e.g., ≥2 years lookback); otherwise Option **A** with explicit limitation that longer-prevalent undocumented OUD may contaminate labels. Final choice requires clinical review.

---

## 4. Outcome label definition

### Forbidden heuristic labels

Do **not** infer OUD from:

- opioid duration alone  
- high opioid dose / MME  
- opioid + benzodiazepine exposure  
- multiple prescribers or pharmacies  
- persistent pain / lack of functional improvement  
- naloxone recommendation  
- Opioid Safety Trajectory state  

OpenRx already refuses these as `FORBIDDEN_HEURISTIC_SOURCES` in `outcomes.py`.

### Candidate label strategies (≠ final validated definition)

| Candidate id | Concept | Typical sources | Notes |
| --- | --- | --- | --- |
| `diag_icd_primary` | ≥1 OUD diagnosis code in outcome window | ICD-10 F11.x (exact code list TBD) | Simple; coding practice varies |
| `diag_icd_2plus` | ≥2 OUD codes separated in time | Claims/EHR diagnoses | Higher specificity, lower sensitivity |
| `composite_dx_tx` | Diagnosis **or** new MOUD initiation (buprenorphine/naltrexone/methadone for OUD) | Diagnoses + pharmacy/claims | Must exclude pain-indication methadone carefully |
| `chart_validated_subset` | Algorithm positives reviewed against chart | EHR gold subset | Expensive; useful for label validation study |
| `published_algorithm_X` | Adopt a published claims OUD algorithm | Literature | Cite definition; still needs local validation |

### Separation of concerns

| Term | Meaning |
| --- | --- |
| **Candidate label definition** | Working rule for dataset construction / sensitivity analyses |
| **Final validated label definition** | Versioned definition after clinical + epidemiologic review, with `label_version` + `label_source` + `validation_status` |

Every training row label must carry provenance (`label_source`, `label_version`). Rows without validated labels remain **unlabeled** (`outcome_occurred = null`).

---

## 5. Required dataset fields (data dictionary)

**R** = required for a credible first study · **O** = optional / desirable · **D** = desirable for richer V2 features

### Demographics

| Field | Need | Notes |
| --- | --- | --- |
| age / DOB | R | At index |
| sex / gender as available | R/O | Dataset-dependent; for subgroup analysis if ethical/approved |
| other demographics | O | Only if supported and governance-approved |

### Medication exposure

| Field | Need | Notes |
| --- | --- | --- |
| opioid medication identity (ingredient/RxNorm/NDC) | R | |
| fill or order date | R | Timing critical |
| days supply | R for claims-style days features | |
| strength / quantity / sig | O/D | Needed for MME if governed factors exist |
| benzodiazepine fills | R/O | Combination features |
| other CNS depressants | O | |
| drug class | R | Opioid vs benzo identification |

### Prescribing patterns

| Field | Need | Notes |
| --- | --- | --- |
| prescriber identifier | O/D | For counts |
| pharmacy identifier | O/D | For counts |
| prescription/refill timing | O | |

### Clinical history

| Field | Need | Notes |
| --- | --- | --- |
| diagnoses with dates | R | Including OUD for washout/outcome |
| prior overdose | O/D | Feature + safety context |
| opioid-related adverse events | O | |
| substance-use diagnoses (non-OUD) | O | Feature only |
| comorbidities | O | Risk adjustment / subgroups |

### Screening

| Field | Need | Notes |
| --- | --- | --- |
| TAPS / validated screen dates + results | O/D | EHR-rich |

### Pain / function / treatment response

| Field | Need | Notes |
| --- | --- | --- |
| pain scores + dates | D | Often unavailable in claims |
| pain diagnosis / duration | O/D | |
| functional status / goals | D | |
| treatment benefit | D | |
| PT / procedures / specialists / non-opioid therapies | O/D | |

### Outcomes

| Field | Need | Notes |
| --- | --- | --- |
| OUD diagnosis (and/or validated composite) | R | |
| outcome date | R | |
| label provenance | R | source + version |

### Observability / administrative

| Field | Need | Notes |
| --- | --- | --- |
| enrollment / coverage intervals | R | For windows & censoring |
| death date | O | Competing risk / censoring |
| site / system id | O | External validation strata |

---

## 6. Map external fields → OpenRx V2

| External dataset field | OpenRx V2 feature | Availability | Notes |
| --- | --- | --- | --- |
| opioid fill dates + days supply | `opioid_days_30d/90d/180d`, `continuous_opioid_days` | **Derivable** (claims/EHR fills) | Currently often **null** in OpenRx runtime without fill history |
| opioid Rx count | `opioid_prescription_count_*` | Derivable | Needs dated Rx/fill events |
| distinct opioid prescribers | `opioid_prescriber_count_*` | Derivable if IDs exist | Claims-friendly |
| distinct pharmacies | `pharmacy_count_*` | Derivable if IDs exist | Claims-friendly |
| opioid + dose/sig | `current_mme`, `average_mme_*`, `mme_change_*` | **Unavailable** until governed MME factors authored | Do not invent |
| benzo concurrent fills | `benzodiazepine_overlap_*`, `benzodiazepine_overlap_active` | Derivable / partial | Days-overlap needs day-level exposure |
| other CNS depressants | `other_cns_depressant_overlap` | Partial | Class list must be governed |
| overdose diagnosis/event | `prior_overdose` | Derivable if coded | Washout/feature only ≤ index |
| opioid adverse event codes | `prior_opioid_adverse_event` | Partial | Definition TBD |
| prior OUD (washout) | `prior_oud` | Derivable | Must be false/absent for incident cohort |
| TAPS / screening | `taps_status`, `taps_result` | Often unavailable (claims) | EHR |
| pain score series | `pain_score_current/prior`, `pain_change`, `pain_trend` | Often unavailable (claims) | EHR / PRO |
| functional status/goals | `functional_*`, `functional_goal_*` | Often unavailable | EHR / PRO |
| treatment benefit | `treatment_benefit_status` | Rare in claims | EHR documentation |
| PT / procedures / specialists | `physical_therapy_present`, `procedure_history_present`, `specialist_involvement_present` | Partial (procedure codes) | Specialty attribution imperfect in claims |
| non-opioid therapies | `non_opioid_therapy_present` | Partial | |
| opioid exposure pattern | `opioid_exposure_direction` | Derivable descriptively | Not MME-based |
| combined pattern id | `combined_pattern_id` | Derivable if pain/function present | Observational; not a label |
| missingness | `missing`, `*_data_completeness`, `data_completeness` | Always | Explicit unknown |
| age/sex | *(not in V2 today)* | External covariates | May append as study covariates without mutating V2, or motivate V3 |

### Support by data source type

| Feature family | Claims | EHR | Patient-reported | Combined |
| --- | --- | --- | --- | --- |
| Fill-based opioid days / counts | Strong | Variable | Weak | Strong |
| Prescriber / pharmacy counts | Strong | Variable | No | Strong |
| Diagnoses / overdose / OUD | Strong | Strong | Weak | Strong |
| MME | Possible if NDC+sig | Stronger | No | Stronger after governance |
| Pain / function / goals / benefit | Weak | Moderate–strong | Strong | Best |
| Screening (TAPS) | Weak | Moderate | Possible | Best |

---

## 7. Claims-compatible vs EHR/PRO-rich V2 features

### Likely claims-compatible (when fills + diagnoses + IDs exist)

- Opioid days / prescription counts (once fills exist)
- Prescriber / pharmacy counts
- Benzodiazepine / CNS overlap (coarse)
- Prior overdose / substance diagnoses / prior OUD (for washout)
- Procedure flags (coarse)
- Data completeness indicators for those domains

### Likely require EHR or patient-reported data

- Pain scores and pain trend
- Functional status, goals, improvement
- Treatment benefit status
- Detailed pain diagnosis context
- TAPS / structured screening results
- Rich specialist involvement narratives

**Baseline study strategy:** train a **claims-feasible core** first; run a **sensitivity / secondary analysis** on the EHR-enriched subset if available. Do not assume pain/function exist.

---

## 8. Candidate baseline feature set (`opioid_ml_features_v2`)

Individual features only — **no arbitrary weighted composite scores**.

### Opioid exposure
`opioid_active`, `opioid_days_30d/90d/180d`, `continuous_opioid_days`, `opioid_prescription_count_*`, `opioid_exposure_direction` (when non-null)

### Medication combinations
`benzodiazepine_overlap_*`, `benzodiazepine_overlap_active`, `other_cns_depressant_overlap`

### Prior clinical history
`prior_overdose`, `prior_opioid_adverse_event` (and study covariates for comorbidities if added externally)

### Substance-use indicators
`taps_status` (not as outcome); non-OUD substance diagnoses as external covariates if approved

### Pain
`pain_score_current`, `pain_score_prior`, `pain_score_change`, `pain_trend`, `pain_data_completeness`

### Function
`functional_status`, `functional_status_prior`, `functional_trend`, `functional_improvement`, `functional_goal_present`, `functional_goal_status`, `function_data_completeness`

### Treatment response / multimodal care
`treatment_benefit_status`, `non_opioid_therapy_present`, `physical_therapy_present`, `procedure_history_present`, `specialist_involvement_present`

### Utilization / prescribing patterns
`opioid_prescriber_count_*`, `pharmacy_count_*`

### Data completeness
`data_completeness`, `missing`, `mme_status` (expect `unavailable` until governed)

### Explicitly deferred until governed
All `*_mme*` numeric values remain null; do not impute fake MME.

Trajectory state is **not** a training feature for the first experiment (avoids circularity with clinical rules that may later consume model output).

---

## 9. Missing data strategy

**OpenRx rule:** unknown ≠ negative.

### Principles (final imputation not chosen without EDA)

1. Preserve nulls for truly unknown clinical quantities.
2. Prefer **explicit missingness indicators** (e.g., `pain_data_completeness`, `mme_status=unavailable`, one-hot “missing” flags for model input).
3. Consider model-compatible approaches after EDA only: indicator method, median imputation **within training fold**, multiple imputation — none pre-selected.
4. Variables that are structurally unavailable in claims (pain/function) should be marked unavailable and either excluded from claims-only models or handled via missingness indicators — **not** filled with “no pain” / “no improvement.”
5. Plan **sensitivity analyses** comparing complete-case vs indicator-augmented models.

---

## 10. Leakage risks and OpenRx controls

| Leakage risk | Mitigation |
| --- | --- |
| Diagnosis after index | Filter event_date ≤ index; washout/outcome windows explicit |
| Fills after index | Same |
| Outcome-related treatment in outcome window used as feature | Features only from observation window |
| Future screening / pain / function / PT / procedures / goals | Existing PF + observation filters |
| Features derived knowing the outcome | No outcome-conditioned feature engineering |
| Retrospective chart fields updated after diagnosis | Prefer claims/event timestamps; audit EHR amendment dates if used |
| Using trajectory assessments dated after index | History loader already drops future assessments relative to as_of |
| Label heuristics from exposure features | Forbidden by outcome schema |

OpenRx references: `windows.py`, `build_ml_feature_snapshot_v2`, persistence idempotency, research export unlabeled-by-default.

---

## 11. Dataset construction (conceptual row)

Do **not** generate fake rows. One conceptual training example:

```text
research_subject_key
prediction_date
observation_start
observation_end
feature_version = opioid_ml_features_v2

<V2 feature fields...>

incident_oud_180d          # 0/1 only when labeled
outcome_date               # if positive
label_source
label_version
labeled                    # true/false
```

Construction pipeline (offline research only):

1. Choose index dates per cohort rules  
2. Apply washout  
3. Build V2 snapshot with `prediction_date = index`  
4. Join validated labels for `(patient, index, outcome=incident_oud, horizon=180)`  
5. Export via research export (no patient-facing API; prefer `research_subject_key`)

---

## 12. Multiple index dates per patient

| Design | Pros | Cons |
| --- | --- | --- |
| **One index per patient** (e.g., first qualifying opioid exposure + lag) | Simple independence | Less data; timing choice matters |
| **Repeated indices** (monthly/quarterly while eligible) | More rows; captures evolving risk | Correlated observations; over-represents long-followed patients |

**If repeated windows are used:** train/validation/test splits **must be patient-level** (no patient in more than one split). Consider person-period weighting or clustered standard errors in analysis plans.

**Preliminary recommendation:** start with **one index per patient** for the first logistic regression; revisit repeated sampling after baseline.

---

## 13. Train / validation / test split

### Required

- **Patient-level** splitting only.
- Same patient must not appear in training and test sets.

### Proposed proportions (preliminary)

| Split | Share | Use |
| --- | --- | --- |
| Train | ~60–70% patients | Fit model |
| Validation | ~15–20% | Calibration, threshold exploration, early stopping for GBT |
| Held-out test | ~15–20% | Final discrimination/calibration report |

### Temporal validation (deployment-like)

```text
Train (+ tune) on earlier calendar years
Test on a later held-out time period
```

Temporal validation is **required before** any claim of real-world readiness. Random patient splits alone are insufficient for deployment claims.

---

## 14. Models (plan only — do not train in this task)

### Baseline: Logistic regression

**Why first:** interpretable; strong clinical baseline; inspectable coefficients; easier calibration; standard comparison point.

**Preprocessing (to be finalized after EDA):** standardization of continuous features within training fold; categorical encoding; missingness indicators; no outcome leakage in preprocessing.

### Second model: Gradient-boosted trees

Compare XGBoost or LightGBM **after** baseline — only to test whether nonlinearities materially improve AUPRC/calibration. **Do not add ML dependencies in this task.**

### Later: Temporal / sequence models

Only if summarized V2 features are insufficient. Question: does modeling encounter sequences beat frozen longitudinal summaries? Not first implementation.

---

## 15. Evaluation metrics

Do **not** rely on accuracy alone (especially with low prevalence).

| Metric | Role |
| --- | --- |
| AUROC | Discrimination |
| **AUPRC** | Discrimination under class imbalance |
| Sensitivity / Specificity | Operating-point dependent |
| **PPV / NPV** | Clinical usefulness given prevalence |
| Calibration curve | Probability reliability |
| Brier score | Overall probabilistic accuracy |
| Calibration intercept / slope | Recalibration diagnostics |
| Outcome prevalence | Context for PPV |
| False alerts | Workload (see §18) |

**Why PPV and calibration matter:** if incident OUD is uncommon, even a high-AUROC model can produce low PPV and miscalibrated “high risk” probabilities that overwhelm clinicians.

---

## 16. Threshold evaluation

**No clinical risk threshold yet.**

Future threshold selection must jointly evaluate sensitivity, PPV, false-alert burden, clinician workload, missed cases, and the intended intervention pathway. A raw probability must **not** automatically become a high-risk classification or trigger referrals.

---

## 17. Subgroup evaluation

Plan analyses **only for groups present and ethically approved in the eventual dataset** (e.g., age bands, sex if available, care setting, geographic region, comorbidity strata). Document that subgroup performance must be reviewed before deployment. Do not invent demographic categories unsupported by data.

---

## 18. Calibration

Discrimination ≠ trustworthy probabilities.

- Assess calibration on validation and held-out/temporal test sets.  
- Expect need for **recalibration** when transferring populations.  
- Version calibration artifacts as `calibration_version` (already on predictor payload).  
- Do not enable production probabilities without calibration review.

---

## 19. External validation

Internal OpenRx development performance is **not** enough.

Required before “clinically validated” status:

- Held-out **temporal** evaluation  
- Ideally an **external** site/population  
- Assessment under different prescribing patterns when possible  

Training-set or single random-split metrics alone must not be labeled clinical validation.

---

## 20. False-alert burden

Future evaluation should report:

- alerts per 100 patients (at candidate thresholds)  
- alerts per clinician / panel (if workflow known)  
- fraction of alerts with eventual outcome in horizon  
- number-needed-to-evaluate (if useful)

Goal: early intervention **without** recreating alert fatigue. Deterministic OST remains the production safety layer meanwhile.

---

## 21. Explainability vs clinical evidence

Model feature contributions (coefficients, SHAP, etc.) may explain **why the score moved**.

They are **not** governed clinical recommendations.

```text
Model explanation  ≠  Clinical evidence
Clinical actions still flow through Clinical Intelligence + governed evidence + policy
```

---

## 22. Clinical integration boundary

```text
Predictive model (future, validated)
        ↓
Structured model output (outcome, horizon, probability, versions)
        ↓
Clinical Intelligence
        ↓
Governed evidence
        ↓
Policy / prioritization
        ↓
Clinician review
```

The model must **not** directly:

- diagnose OUD  
- recommend tapering or abrupt discontinuation  
- trigger addiction referral alone  
- change treatment  
- show patient-facing probabilities  

Production predictor remains **`disabled` / `probability = null`** until governance says otherwise.

---

## 23. First research experiment (summary)

| Item | Proposal |
| --- | --- |
| Question | Can `opioid_ml_features_v2` predict newly documented OUD within 180 days? |
| Observation | Previous 365 days |
| Horizon | 180 days |
| Model | Logistic regression |
| Comparator | Optional GBT after baseline |
| Primary evaluation | AUROC + AUPRC + calibration |
| Additional | Sens/spec, PPV/NPV, subgroups, false-alert burden |
| Thresholds / cohort | **Preliminary** until dataset selected |

---

## 24. Dataset search requirements

A candidate dataset should ideally provide:

- [ ] Longitudinal patient history with timed events  
- [ ] Prescription opioid exposure with timing  
- [ ] Medication detail sufficient for planned features  
- [ ] Diagnosis timing (including OUD)  
- [ ] Sufficient follow-up for 180-day outcomes  
- [ ] Reliable OUD outcome identification pathway  
- [ ] Enough positive incident OUD events for stable AUPRC/calibration estimates  
- [ ] De-identified / research-appropriate access  
- [ ] Ability to construct observation + outcome + washout windows  
- [ ] Patient-level split feasibility  

**Preferred extras:** pain scores, function, PROs, PT/procedures, specialists, substance screening.

---

## 25. Dataset suitability scorecard (template — unscored)

Do **not** score datasets until documentation is reviewed.

| Category | Score (1–5) | Notes |
| --- | --- | --- |
| Longitudinal history |  |  |
| Medication detail |  |  |
| OUD label quality |  |  |
| Outcome timing |  |  |
| Pain data |  |  |
| Function data |  |  |
| Screening data |  |  |
| Prescriber data |  |  |
| Pharmacy data |  |  |
| Sample size |  |  |
| Number of positive outcomes |  |  |
| Access / privacy restrictions |  |  |
| External validity |  |  |

---

## 26. Minimum before training (hard gates)

Training must **not** begin until all are true:

1. Dataset selected  
2. Cohort definition fixed and versioned  
3. Incident-OUD label definition fixed and versioned  
4. Washout definition fixed  
5. Observation window fixed (365d proposed)  
6. Outcome window fixed (180d proposed)  
7. Feature version frozen (`opioid_ml_features_v2` or later explicit V3)  
8. Leakage audit completed  
9. Patient-level split strategy fixed  
10. Privacy/governance approval as required  
11. Sufficient number of positive outcomes for planned metrics  

---

## 27. Production non-interference

This specification does **not** authorize changes to:

- deterministic trajectory rules  
- clinician severity  
- patient UI  
- intervention recommendations  
- production predictor status  

`DisabledOpioidRiskPredictor` remains the default. No fake metrics, labels, coefficients, or probabilities.

---

## Document control

| Field | Value |
| --- | --- |
| Study id | `incident_oud_180d` |
| Related code constant | `INCIDENT_OUD_180D_STUDY` |
| Feature schema | `opioid_ml_features_v2` |
| Label schema | `opioid_outcome_label_v1` (candidate sources only) |
| Authoring context | OpenRx research planning |
| Clinical validation | **None claimed** |
