# Patient input: flags, labs, and vitals

OpenRx reads patient context from upload text (`backend/pipeline/workflow.py` → `extract_patient_context`) or from a JSON `patient` object when calling the pipeline programmatically. Several clinical modules **do nothing until the right flags or labs are present**.

After extraction, `enrich_patient_labs()` computes derived values (eGFR, CrCl, corrected calcium, BSA) when enough inputs exist.

### Medication-list PDF / text extraction

Upload parsing lives in `backend/pipeline/workflow.py` (`_extract_medications`). Methods include:

| Method | When |
|--------|------|
| `columnar_table` | Drug / Strength / Directions on separate lines (OpenRx demo / Mary-style PDFs) |
| `medication_section` / numbered blocks | Pharmacy-style `1. WARFARIN…` lists and named sections |

Strength lines such as `5 mg tablet` are **not** treated as numbered list item `5`. Prefer a text PDF or clear table over a photo when OCR would garble names.

---

## Reproductive safety (flags required)

These checks are **gated on explicit patient flags**. Without them, lactation and pregnancy engines return empty findings with a coverage note.

| Feature | Required input | Optional | What runs |
|--------|----------------|----------|-----------|
| **Pregnancy contraindications** | `patient.pregnant: true` | `pregnancy_trimester` (1–3) | Curated ACE/ARB/etc. rules + label pregnancy triggers |
| **Pregnancy dosing / safety** | `patient.pregnant: true` | trimester | `pregnancy_dose_rules.json`, MotherToBaby, therapeutic alternatives |
| **Lactation / breastfeeding** | `patient.breastfeeding: true` | — | LactMed, MotherToBaby, DailyMed lactation sections, `lactation_rules.json` |

### Text file phrases (auto-parsed)

| Field | Sets `true` | Sets `false` |
|-------|-------------|--------------|
| Pregnancy | `pregnant`, `pregnancy`, `gravid` | `not pregnant`, `no pregnancy` |
| Trimester | `first trimester`, `2nd trimester`, `trimester 2`, etc. | — |
| Breastfeeding | `breastfeeding`, `lactating`, `nursing`, `nursing mother` | `not breastfeeding`, `formula fed`, `not nursing` |

### JSON example

```json
{
  "patient": {
    "age": 29,
    "sex": "female",
    "pregnant": true,
    "pregnancy_trimester": 2,
    "breastfeeding": false,
    "conditions": ["Chronic hypertension"]
  }
}
```

### Demo files

- Pregnancy: `examples/demo_cases/pregnancy_lisinopril_demo.txt`
- Lactation: `examples/demo_cases/lactation_lithium_demo.txt`, `examples/demo_cases/lactation_tmp_smx_demo.txt`

---

## Dose adjustment (labs and vitals)

Dose guidance is **regimen- and patient-dependent**. Missing labs usually mean no adjustment (with a note in the report), not a silent pass.

### Renal dosing

| Input | Purpose |
|-------|---------|
| `labs.egfr` **or** `labs.creatinine` | Match label renal bands |
| `age`, `sex`, `vitals.weight_kg` | Compute eGFR (CKD-EPI) and CrCl (Cockcroft–Gault) when not documented |
| `on_dialysis: true` | Dialysis-specific label rules |

**Text phrases:** `eGFR: 42`, `GFR 40`, `Creatinine: 1.8`, `SCR 2.0`, `hemodialysis`, `on dialysis`

**Note:** Renal adjustments apply when the medication has parsed DailyMed renal rules **and** renal function is known (documented or calculated).

### Hepatic / Child-Pugh

Two layers:

1. **Label hepatic** — uses hepatic severity from labs/conditions when available.
2. **Child-Pugh overrides** — curated rules (e.g. oxycodone) need a full Child-Pugh score.

| Input | Purpose |
|-------|---------|
| `labs.bilirubin` | Child-Pugh component |
| `labs.albumin` | Child-Pugh component |
| `labs.inr` | Child-Pugh component |
| `labs.ascites_grade` | `none`, `mild`, `moderate`, `severe` (or `no ascites`) |
| `labs.encephalopathy_grade` | `none`, `mild`, `moderate`, `severe`, or `grade 1`–`4` (or `no encephalopathy`) |

**Text phrases:** `Bilirubin: 2.5`, `Albumin: 3.0`, `INR: 1.8`, `Ascites: mild`, `Encephalopathy: none`

**Demo:** `examples/demo_cases/hepatic_child_pugh_demo.txt`

### Pediatric dosing (age ≤ 17)

| Input | Purpose |
|-------|---------|
| `age` | Must be ≤ 17 (config default) |
| `vitals.weight_kg` | mg/kg daily and per-dose checks |

**Text phrases:** `Age: 4`, `Weight: 35 lbs` or `Weight: 16 kg`

**Demo:** `examples/demo_inputs/test_pediatric_dosing.txt`

### Weight-based dosing

| Input | Purpose |
|-------|---------|
| `vitals.weight_kg` | Low-weight DOAC rules, mg/kg caps, heparin review, etc. |

Curated rules in `clinical_dose_overrides.json` (`family: weight_based`).

### BSA-based dosing

| Input | Purpose |
|-------|---------|
| `vitals.height_cm` | Mosteller BSA |
| `vitals.weight_kg` | Mosteller BSA |

BSA is computed automatically when both are present. Curated rules use `family: bsa_based`.

**Text phrases:** `Height: 170 cm`, `Weight: 70 kg` (also accepts `lbs`, `in`, `ft`)

### TDM (therapeutic drug monitoring)

Document the level when the regimen includes a TDM drug:

| Lab key | Example text |
|---------|----------------|
| `digoxin_level` | `Digoxin level: 1.8` |
| `vancomycin_trough` | `Vancomycin trough: 18` |
| `lithium_level` | `Lithium level: 1.2` |
| `phenytoin_level` | `Phenytoin level: 22` |
| `valproate_level` | `Valproate level: 95` |
| `carbamazepine_level` | `Carbamazepine level: 10` |
| `theophylline_level` | `Theophylline level: 18` |

---

## Lab-gap assessment

`assess_lab_gaps()` flags **missing** labs that the current regimen likely needs. This does not block the pipeline; it appears in `lab_assessment` and the formatted report.

| Gap flagged when | Missing lab |
|------------------|-------------|
| Warfarin (or other vitamin K antagonist) on list | INR |
| ACE/ARB, diuretic, or potassium-sparing therapy | Potassium |
| Renal-dose drugs, CKD conditions, or age ≥ 65 on certain antihypertensives | Creatinine or eGFR |
| Pediatric patient (age ≤ 17) | Weight |
| TDM drug on list | Matching drug level (see table above) |

---

## Other parsed fields (safety / optimization)

| Field | Text / JSON | Used for |
|-------|-------------|----------|
| `age`, `sex` | `Age: 76`, `Sex: female` | Renal calc, pediatric gate, deprescribing, geriatric rules |
| `conditions` | `Medical History` section | Contraindication triggers, deprescribing, guideline routing |
| `allergies` | `Allergies` section | Allergy conflict detection |
| `on_dialysis` | `hemodialysis`, `on dialysis` | Renal dosing |
| `pharmacogenomics` | `CYP2D6 poor metabolizer`, etc. | CPIC / PGx dose overrides |
| `vitals.total_cholesterol_mg_dl`, `hdl_mg_dl`, `systolic_bp_mmhg` | Lipids, BP | ASCVD / statin optimization |

---

## Minimal examples (text upload)

**Pregnancy**

```
Age: 29
Sex: female
Pregnant: yes
Trimester: 2
```

**Breastfeeding**

```
Age: 34
Sex: female
Breastfeeding: yes
```

**Renal + weight**

```
Age: 70
Sex: female
Weight: 154 lbs
Creatinine: 1.8
```

**Child-Pugh hepatic**

```
Age: 58
Sex: male
Bilirubin: 2.5
Albumin: 3.0
INR: 1.8
Ascites: mild
Encephalopathy: none
```

**Pediatric mg/kg**

```
Age: 4
Weight: 16 kg
```

---

## Programmatic pipeline

Pass a pre-built `input_result` to `execute_pipeline(input_result=...)`:

```python
input_result = {
    "medications": [...],  # from process_input or your own list
    "patient": {
        "age": 58,
        "sex": "male",
        "labs": {
            "bilirubin": 2.5,
            "albumin": 3.0,
            "inr": 1.8,
            "ascites_grade": "mild",
            "encephalopathy_grade": "none",
        },
    },
}
```

Field names must match the structures above (`labs`, `vitals`, boolean flags). Text parsing is skipped when you supply JSON directly.

---

## Quick reference: feature → must document

| Feature | Must document |
|---------|----------------|
| Pregnancy safety / dosing | `pregnant: true` |
| Lactation safety | `breastfeeding: true` |
| Renal dose adjustment | eGFR or creatinine (+ age/sex/weight to compute if needed) |
| Child-Pugh hepatic overrides | bilirubin, albumin, INR, ascites grade, encephalopathy grade |
| Pediatric mg/kg | `age` ≤ 17 + `weight_kg` |
| Weight-based overrides | `weight_kg` |
| BSA-based overrides | `height_cm` + `weight_kg` |
| TDM adjustments | matching drug level for meds on the list |

Implementation: `backend/pipeline/workflow.py` (parse), `backend/services/dosing/patient_labs.py` (enrich + gaps), `backend/services/dosing/calculators.py` (eGFR, CrCl, BSA, Child-Pugh).
