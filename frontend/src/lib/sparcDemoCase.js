import { buildClinicianCase } from "./clinicianCases.js";

export const SPARC_DEMO_CASE_ID = "sparc-demo-john-smith";

export function buildSparcDemoCase() {
  const intakeProfile = {
    age: 72,
    sex: "male",
    conditions: [
      "Type 2 diabetes",
      "CKD stage 3b",
      "Hypertension",
      "Heart failure",
    ],
    allergies: ["Penicillin"],
    allergies_reviewed: true,
    labs: { egfr: 38, potassium: 5.7, creatinine: 1.8, inr: 2.4 },
    medications: [
      "Lisinopril 10 mg",
      "Metformin 1000 mg",
      "Atorvastatin 40 mg",
      "Warfarin 5 mg",
      "Zolpidem 10 mg",
      "Potassium chloride 20 mEq",
    ],
    insurance: "Medicare Part D",
    preferred_pharmacy: "CVS Pharmacy",
  };

  const report = {
    caseId: SPARC_DEMO_CASE_ID,
    reviewedAt: new Date().toISOString(),
    intakeProfile,
    summary: {
      patient: {
        name: "John Smith",
        age: 72,
        sex: "male",
        conditions: intakeProfile.conditions,
        labs: intakeProfile.labs,
      },
      arbitration: {
        hard_stop_count: 1,
        warning_count: 2,
        hard_stops: ["Hyperkalemia risk with RAAS therapy"],
        warnings: ["Geriatric sedative-hypnotic use"],
      },
      clinical_findings: [
        {
          id: "finding-hyperkalemia",
          rank: 1,
          severity: "high",
          category: "interaction",
          title: "Hyperkalemia risk",
          summary: "Potassium 5.7 with ACE inhibitor and CKD",
          reason: "Potassium 5.7 mmol/L with lisinopril in CKD stage 3b increases hyperkalemia risk.",
          structuredCriterionId: "crit_hyperkalemia_raas",
          recommendation: {
            clinicianPrompt: "Hold potassium supplement and recheck BMP in 48 hours.",
          },
          evidence: [
            {
              sourceTitle: "FDA DailyMed",
              sourceType: "dailymed_label",
              canonicalUrl: "https://dailymed.nlm.nih.gov/",
            },
            { sourceTitle: "KDIGO CKD Guideline", sourceType: "guideline_rag" },
          ],
          patientFacts: [{ type: "medication", displayName: "Lisinopril" }],
        },
        {
          id: "finding-sglt2",
          rank: 2,
          severity: "medium",
          category: "guideline_gap",
          title: "Missing SGLT2 inhibitor for diabetic kidney disease",
          summary: "ADA/KDIGO cardiorenal therapy gap",
          reason: "Patient has type 2 diabetes and CKD without SGLT2 inhibitor therapy.",
          structuredCriterionId: "crit_guideline_diabetes_ckd_sglt2i_gap",
          rule_id: "diabetes_ckd_sglt2i_gap",
          recommendation: {
            clinicianPrompt: "Add SGLT2 inhibitor when eGFR allows.",
          },
          evidence: [
            { sourceTitle: "ADA Standards of Care", sourceType: "guideline_rag" },
            { sourceTitle: "KDIGO Diabetes in CKD", sourceType: "guideline_rag" },
          ],
        },
        {
          id: "finding-zolpidem",
          rank: 3,
          severity: "medium",
          category: "deprescribing",
          title: "Zolpidem exceeds geriatric recommendations",
          summary: "AGS Beers Criteria fall risk",
          reason: "Zolpidem in older adults increases fall and delirium risk.",
          recommendation: {
            clinicianPrompt: "Reduce or taper zolpidem; consider non-pharmacologic sleep measures.",
          },
          evidence: [{ sourceTitle: "AGS Beers Criteria", sourceType: "guideline_rag" }],
        },
        {
          id: "finding-cost",
          rank: 4,
          severity: "low",
          category: "cost",
          title: "Brand priced higher than generic",
          summary: "Generic atorvastatin available",
          reason: "Cash-price difference favors generic atorvastatin.",
          recommendation: {
            clinicianPrompt: "Discuss generic atorvastatin with patient.",
          },
          evidence: [{ sourceTitle: "Cost Plus Drugs", sourceType: "cost" }],
        },
      ],
      medications: [
        { generic_name: "lisinopril", status: "found", disposition_display: "Continue with monitoring" },
        { generic_name: "metformin", status: "found", disposition_display: "Continue" },
        { generic_name: "warfarin", status: "found", disposition_display: "Continue — monitor INR" },
        { generic_name: "atorvastatin", status: "found", disposition_display: "Switch to generic" },
        { generic_name: "zolpidem", status: "found", disposition_display: "Reduce" },
        { generic_name: "potassium chloride", status: "found", disposition_display: "Hold" },
      ],
      executive_summary: {
        clinical_narrative: [
          "CKD has progressed from Stage 3a to 3b over the past year.",
          "Potassium has gradually increased while taking lisinopril.",
          "The patient meets ADA and KDIGO criteria for initiation of an SGLT2 inhibitor.",
          "Current zolpidem dose exceeds FDA geriatric recommendations and is listed in the AGS Beers Criteria because of increased fall and delirium risk.",
          "Estimated annual savings of $480 are available by switching to generic alternatives.",
        ].join("\n\n"),
        overall_risk: "HIGH",
        top_priorities: [
          { action: "Hold potassium supplement" },
          { action: "Reduce zolpidem" },
          { action: "Add SGLT2 inhibitor" },
          { action: "Monitor INR" },
          { action: "Repeat potassium in 48 hours" },
        ],
        pill_burden: { display: "8 tablets/day" },
      },
      clinical_history: {
        ckd_stage_prior: "3a",
        ckd_stage_current: "3b",
        potassium_trend: [
          { date: "2025-07", value: 4.8 },
          { date: "2026-01", value: 5.2 },
          { date: "2026-07", value: 5.7 },
        ],
      },
      timeline: {
        today: ["Medication review completed"],
        yesterday: ["Potassium increased to 5.7"],
        next_week: ["Repeat BMP", "INR check"],
        last_week: ["Hospital discharge"],
        later: ["Started ACE inhibitor (2 months ago)"],
      },
      cost: {
        estimated_monthly_savings: 40,
        opportunities: [
          {
            medication: "Atorvastatin",
            issue: "Brand priced higher than generic",
            estimated_monthly_savings: 18,
          },
        ],
        cheaper_alternatives: {
          suggestions: [{ estimated_monthly_savings: 22, title: "Generic alternative available" }],
        },
      },
      clinical_recommendations: [
        {
          id: "rec-sglt2",
          title: "Add SGLT2 inhibitor",
          expected_benefit: "Reduced CKD progression and heart failure hospitalizations",
          supporting_findings: ["CKD", "Diabetes", "Albuminuria"],
          evidence: [{ sourceTitle: "ADA" }, { sourceTitle: "KDIGO" }],
        },
      ],
      risk: { display: "HIGH" },
      actions: [],
    },
  };

  return buildClinicianCase({
    id: SPARC_DEMO_CASE_ID,
    analysis: report,
    intakeProfile,
    name: "John Smith · 72 · M",
  });
}

export function ensureSparcDemoCase(cases, settings = null) {
  if (settings?.showDemoPatient === false) return cases;
  if (cases.some((item) => item.id === SPARC_DEMO_CASE_ID)) return cases;
  return [buildSparcDemoCase(), ...cases];
}
