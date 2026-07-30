"""
FDA-style label excerpt fixtures for offline tests.

These are raw label text snippets (not structured rules). Tests seed them into
openrx_dose_rules.db and rules are parsed the same way as live DailyMed SPL.
"""

import json

from backend.dose_rule_db import init_dose_rule_db, seed_dose_rule_db
from backend.reference_db import ensure_reference_db

LABEL_EXCERPTS: dict[str, str] = {
    "metformin": """
[Dosage and Administration] Metformin tablets. Renal impairment: Obtain eGFR before initiation.
Do not use in patients with an eGFR below 30 mL/min/1.73 m². In patients with an eGFR between 30
and 45 mL/min/1.73 m², the maximum recommended dose is 1000 mg daily. If eGFR is at least 45
mL/min/1.73 m², no dose adjustment is required.
""",
    "gabapentin": """
[Dosage and Administration] Gabapentin capsules. Dosage adjustment in renal impairment based on
creatinine clearance: For CrCl 30 to 60 mL/min, the maximum recommended dose is 700 mg per day.
For creatinine clearance 15 to 30 mL/min, maximum dose is 300 mg per day. For CrCl less than
15 mL/min, maximum dose is 200 mg per day.
""",
    "digoxin": """
[Dosage and Administration] Digoxin tablets. Monitor serum digoxin concentration. The recommended
therapeutic range is 0.5 to 0.9 ng/mL. Levels above 2 ng/mL may be toxic.
""",
    "vancomycin": """
[Dosage and Administration] Vancomycin injection. Monitor vancomycin trough concentrations.
Target trough concentrations of 10 to 20 mcg/mL for serious infections. Trough above 25 mcg/mL
increases nephrotoxicity risk.
""",
    "lithium": """
[Dosage and Administration] Lithium capsules. Monitor serum lithium concentration. Therapeutic
range 0.6 to 1.2 mEq/L for maintenance. Levels above 1.5 mEq/L may be toxic.
""",
    "acetaminophen": """
[Dosage and Administration] Acetaminophen oral suspension. Pediatric dose: 10 to 15 mg/kg per dose
every 4 to 6 hours as needed. Do not exceed 5 doses in 24 hours or 75 mg/kg per day.
""",
    "amoxicillin": """
[Dosage and Administration] Amoxicillin oral suspension. For otitis media, the dose is 80 to
90 mg/kg/day in divided doses every 12 hours for 10 days.
""",
    "warfarin": """
[Dosage and Administration] Warfarin tablets. Monitor INR. Target INR 2.0 to 3.0 for most indications.
""",
    "zolpidem": """
[Dosage and Administration] Zolpidem tablets. Standard adult dose 10 mg at bedtime.
""",
    "apixaban": """
[Dosage and Administration] The recommended dose of apixaban is 5 mg taken orally twice daily.
Reduce dose to 2.5 mg twice daily if patient has any two of the following: age ≥80 years,
body weight ≤60 kg, or serum creatinine ≥1.5 mg/dL.
""",
    "simvastatin": """
[Dosage and Administration] Simvastatin tablets. Usual adult dose 20 to 40 mg once daily in the evening.
""",
    "gentamicin": """
[Dosage and Administration] Gentamicin injection. Renal function should be monitored. In patients with
CrCl 30 to 59 mL/min, increase dosing interval to every 36 to 48 hours. CrCl less than 30 mL/min:
increase dosing interval to every 48 to 72 hours and monitor serum levels.
""",
    "sulfamethoxazole": """
[Contraindications] Sulfamethoxazole and trimethoprim is contraindicated in the following situations:
known hypersensitivity to trimethoprim or sulfonamides, severe renal insufficiency when renal
function status cannot be monitored.
[Dosage and Administration] Monitor renal function during therapy.
""",
    "phenytoin": """
[Dosage and Administration] Phenytoin capsules. Monitor serum phenytoin concentration. The
therapeutic range is 10 to 20 mcg/mL. Levels above 25 mcg/mL may be toxic.
""",
    "lisinopril": """
[Warnings] Hyperkalemia: Monitor serum potassium periodically. ACE inhibitors can cause hyperkalemia.
""",
}

LABEL_SECTIONS: dict[str, dict[str, str]] = {
    "warfarin": {
        "drug_interactions": (
            "[Drug Interactions] Amiodarone may increase the anticoagulant effect of warfarin. "
            "Reduce the warfarin dose by 30 to 50 percent when amiodarone is initiated and monitor INR."
        ),
        "dosage": LABEL_EXCERPTS["warfarin"].strip(),
    },
    "zolpidem": {
        "geriatric_use": (
            "[Geriatric Use] Recommended dose is 5 mg in elderly or debilitated patients. "
            "Maximum dose 10 mg at bedtime."
        ),
        "dosage": LABEL_EXCERPTS["zolpidem"].strip(),
    },
    "apixaban": {
        "dosage": LABEL_EXCERPTS["apixaban"].strip(),
    },
    "simvastatin": {
        "geriatric_use": (
            "[Geriatric Use] Higher risk of myopathy in patients 65 years and older. "
            "Maximum recommended dose is 20 mg daily."
        ),
        "drug_interactions": (
            "[Drug Interactions] Concomitant use of simvastatin with strong CYP3A4 inhibitors "
            "increases the risk of myopathy. Do not exceed simvastatin 20 mg daily when used "
            "concomitantly with a strong CYP3A4 inhibitor such as itraconazole."
        ),
        "dosage": LABEL_EXCERPTS["simvastatin"].strip(),
    },
    "lisinopril": {
        "warnings": LABEL_EXCERPTS["lisinopril"].strip(),
    },
    "lithium": {
        "lactation": (
            "[Lactation] Lithium is present in human milk and may cause infant toxicity. "
            "Breastfeeding is not recommended in patients taking lithium."
        ),
    },
    "clopidogrel": {
        "warnings": (
            "[Warnings] CYP2C19 poor metabolizers have reduced active metabolite exposure and diminished "
            "antiplatelet response. Consider alternative treatment."
        ),
    },
}


def seed_label_fixtures() -> None:
    """Insert label excerpt fixtures and parse rules (offline test mode)."""
    init_dose_rule_db()
    ensure_reference_db()
    now = __import__("datetime").datetime.now(__import__("datetime").timezone.utc).isoformat()
    import sqlite3
    from backend.dose_rule_db import DB_PATH

    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    for ingredient, excerpt in LABEL_EXCERPTS.items():
        sections = LABEL_SECTIONS.get(ingredient, {})
        if not sections.get("dosage"):
            sections = {**sections, "dosage": excerpt.strip()}
        cur.execute(
            """
            INSERT INTO dose_rule_documents
            (ingredient, setid, title, reference_url, dosing_excerpt, label_sections_json, source, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(ingredient) DO UPDATE SET
                dosing_excerpt = excluded.dosing_excerpt,
                label_sections_json = excluded.label_sections_json,
                reference_url = CASE
                    WHEN excluded.reference_url LIKE '%/fixture/%'
                         AND dose_rule_documents.setid IS NOT NULL
                         AND dose_rule_documents.setid NOT LIKE 'fixture-%'
                    THEN dose_rule_documents.reference_url
                    ELSE excluded.reference_url
                END,
                updated_at = excluded.updated_at
            """,
            (
                ingredient,
                f"fixture-{ingredient}",
                f"{ingredient.title()} (test fixture)",
                f"https://dailymed.nlm.nih.gov/fixture/{ingredient}",
                excerpt.strip(),
                json.dumps(sections),
                "dailymed_spl",
                now,
            ),
        )

    for ingredient, sections in LABEL_SECTIONS.items():
        if ingredient in LABEL_EXCERPTS:
            continue
        cur.execute(
            """
            INSERT INTO dose_rule_documents
            (ingredient, setid, title, reference_url, dosing_excerpt, label_sections_json, source, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(ingredient) DO UPDATE SET
                label_sections_json = excluded.label_sections_json,
                reference_url = excluded.reference_url,
                updated_at = excluded.updated_at
            """,
            (
                ingredient,
                f"fixture-{ingredient}",
                f"{ingredient.title()} (test fixture)",
                f"https://dailymed.nlm.nih.gov/fixture/{ingredient}",
                sections.get("dosage", ""),
                json.dumps(sections),
                "dailymed_spl",
                now,
            ),
        )

    conn.commit()
    conn.close()
    seed_dose_rule_db(enrich_dailymed=False)
