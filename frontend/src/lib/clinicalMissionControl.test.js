import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  buildFindingsFromReport,
  buildFindingsResultFromReport,
  buildMetricsFromFindings,
  buildMissionControlModel,
  estimatedAnnualSavings,
  shouldPreferClinicalFindings,
} from "./clinicalMissionControl.js";

const sampleReport = {
  summary: {
    patient: {
      name: "Mary Johnson",
      age: 78,
      sex: "female",
      conditions: ["Atrial fibrillation", "Type 2 diabetes"],
      labs: { egfr: 42, potassium: 5.1 },
    },
    arbitration: { hard_stop_count: 1, warning_count: 2 },
    data_quality: { critical_labs_missing: false },
    medications: [
      { generic_name: "Warfarin", status: "found" },
      { generic_name: "Ibuprofen", status: "found" },
    ],
    actions: [
      {
        id: "REC-001",
        priority: "Critical",
        urgency: "Urgent",
        action: "Stop ibuprofen",
        reason: "Major bleeding risk with warfarin.",
        plain_language: "Discontinue ibuprofen while on warfarin.",
        risk_if_ignored: "GI bleed",
        category: "interaction",
        evidence: [{ source: "FDA DailyMed", reference_url: "https://example.com/label" }],
      },
      {
        id: "REC-002",
        priority: "Medium",
        urgency: "Soon",
        action: "Review spironolactone dose",
        reason: "Hyperkalemia risk with ACE inhibitor.",
        plain_language: "Reduce spironolactone and recheck potassium.",
        rule_id: "hyperkalemia_raas_triple",
        category: "guideline_optimization",
      },
    ],
    cost: {
      estimated_monthly_savings: 25,
      opportunities: [
        {
          medication: "Atorvastatin",
          issue: "Brand priced higher than generic",
          suggestion: "Switch to generic atorvastatin.",
        },
      ],
    },
  },
  result: { patient: { allergies: ["Penicillin"] } },
};

describe("clinicalMissionControl", () => {
  it("maps report into patient, findings, and patient info", () => {
    const model = buildMissionControlModel(sampleReport, { allergies: ["Penicillin"] });
    assert.equal(model.patient.name, "Mary Johnson");
    assert.equal(model.patient.diagnoses.length, 2);
    assert.equal(model.patient.status.tone, "danger");
    assert.ok(model.findings.length >= 3);
    assert.equal(model.findings[0].severity, "high");
    assert.equal(model.patientInfo.allergies[0], "Penicillin");
  });

  it("uses registry display name when analysis patient name is unknown", () => {
    const report = {
      summary: {
        patient: { name: "Unknown patient", age: 55, sex: "male" },
        clinical_findings: [],
        arbitration: { hard_stop_count: 0, warning_count: 0 },
      },
    };
    const model = buildMissionControlModel(report, null, { displayName: "Smith, A" });
    assert.equal(model.patient.name, "Smith, A");
    assert.equal(model.patient.age, 55);
    assert.equal(model.patient.sex, "male");
  });

  it("uses intake medications when a patient handoff report omits summary medications", () => {
    const report = {
      summary: {
        patient: { name: "Margaret", age: 78, sex: "female" },
        clinical_findings: [],
      },
      intakeProfile: {
        medications: ["Warfarin", "Ibuprofen"],
      },
    };

    const model = buildMissionControlModel(report, report.intakeProfile);
    assert.deepEqual(model.patientInfo.medications, [
      { name: "Warfarin", detail: null },
      { name: "Ibuprofen", detail: null },
    ]);
  });

  it("derives traceable metrics from the priorities list", () => {
    const findings = buildFindingsFromReport(sampleReport);
    const metrics = buildMetricsFromFindings(findings, sampleReport);
    assert.equal(metrics.urgentFindings, 1);
    assert.equal(metrics.preventableRisks, 1);
    assert.ok(metrics.optimizationOpportunities >= 2);
    assert.equal(metrics.estimatedAnnualSavings, 300);
  });

  it("computes annual savings from cheaper alternatives when monthly savings missing", () => {
    const annual = estimatedAnnualSavings({
      summary: {
        cost: {
          cheaper_alternatives: {
            suggestions: [{ estimated_monthly_savings: 10 }],
          },
        },
      },
    });
    assert.equal(annual, 120);
  });

  it("prefers canonical clinical_findings over legacy actions when present", () => {
    const report = {
      summary: {
        actions: [
          {
            id: "legacy-1",
            priority: "Low",
            action: "Legacy action",
            reason: "Should not appear",
          },
        ],
        clinical_findings: [
          {
            id: "finding-1",
            analysisId: "analysis-123",
            rank: 1,
            severity: "high",
            category: "interaction",
            title: "Stop ibuprofen",
            summary: "Major bleeding risk with warfarin.",
            reason: "Concurrent NSAID increases bleeding risk.",
            recommendation: {
              clinicianPrompt: "Discontinue ibuprofen while the patient remains on warfarin.",
              sourceAction: "Avoid concurrent NSAID therapy.",
              patientApplication: "Patient takes warfarin and ibuprofen together.",
            },
            patientFacts: [
              { type: "medication", id: "med-1", displayName: "Ibuprofen" },
            ],
            evidence: [
              {
                id: "ev-1",
                sourceType: "dailymed_label",
                sourceTitle: "FDA DailyMed",
                excerpt: "Increased bleeding risk.",
                canonicalUrl: "https://example.com/label",
                sectionTitle: "Drug interactions",
              },
            ],
            provenanceStatus: "verified",
            sourceAgreement: "consistent",
          },
        ],
      },
    };

    assert.equal(shouldPreferClinicalFindings(report.summary), true);
    const findings = buildFindingsFromReport(report);
    assert.equal(findings.length, 1);
    assert.equal(findings[0].title, "Stop ibuprofen");
    assert.equal(findings[0].analysisId, "analysis-123");
    assert.match(findings[0].recommendation, /Discontinue ibuprofen/);
    assert.equal(findings[0].evidence[0].url, "https://example.com/label");
  });

  it("does not surface clinical-value opportunities or duplicate guideline gaps as cost findings", () => {
    const report = {
      summary: {
        clinical_findings: [
          {
            id: "cf-1",
            rank: 1,
            severity: "medium",
            category: "guideline_gap",
            title: "Consider SGLT2 inhibitor",
            summary: "CKD cardiorenal benefit",
            reason: "Missing SGLT2 inhibitor for diabetic kidney disease",
            structuredCriterionId: "crit_guideline_diabetes_ckd_sglt2i_gap",
            recommendation: {
              clinicianPrompt: "Add SGLT2 inhibitor when eGFR allows.",
            },
            evidence: [
              {
                id: "ev-ada",
                sourceType: "guideline_rag",
                sourceTitle: "ADA Standards of Care",
                excerpt: "SGLT2 inhibitors recommended for CKD in type 2 diabetes.",
              },
            ],
          },
        ],
        cost: {
          opportunities: [
            {
              medication: "Diabetes regimen",
              issue: "Missing SGLT2 inhibitor for diabetic kidney disease",
              clinical_value: true,
              rule_id: "diabetes_ckd_sglt2i_gap",
              structured_criterion_id: "crit_guideline_diabetes_ckd_sglt2i_gap",
            },
            {
              medication: "Atorvastatin",
              issue: "Brand priced higher than generic",
              suggestion: "Switch to generic atorvastatin.",
              estimated_monthly_savings: 12,
            },
          ],
        },
      },
    };

    const { findings, integrityWarnings } = buildFindingsResultFromReport(report);
    assert.equal(findings.length, 2);
    assert.equal(findings.filter((finding) => finding.title.includes("SGLT2")).length, 1);
    assert.equal(findings[0].kind, "optimization");
    assert.equal(findings[0].structuredCriterionId, "crit_guideline_diabetes_ckd_sglt2i_gap");
    assert.equal(findings[0].evidence[0].label, "ADA Standards of Care");
    assert.equal(findings[1].kind, "cost");
    assert.equal(findings[1].title, "Brand priced higher than generic");
    assert.ok(!findings.some((finding) => finding.title.startsWith("Cost:")));
    assert.ok(!findings.some((finding) => finding.kind === "cost" && finding.title.includes("SGLT2")));
  });

  it("deduplicates cost opportunities using stable rule and criterion IDs", () => {
    const report = {
      summary: {
        clinical_findings: [
          {
            id: "cf-hf",
            rule_id: "hf_missing_sglt2i",
            rank: 1,
            severity: "medium",
            category: "guideline_gap",
            title: "Add SGLT2 inhibitor for heart failure",
            reason: "Eligible HF patient without SGLT2 inhibitor",
            structuredCriterionId: "crit_guideline_hf_missing_sglt2i",
            recommendation: { clinicianPrompt: "Consider SGLT2 inhibitor." },
            evidence: [],
          },
        ],
        cost: {
          opportunities: [
            {
              medication: "Heart failure regimen",
              issue: "Different wording for the same HF gap",
              rule_id: "hf_missing_sglt2i",
              estimated_monthly_savings: 40,
            },
          ],
        },
      },
    };

    const findings = buildFindingsFromReport(report);
    assert.equal(findings.length, 1);
    assert.equal(findings[0].structuredCriterionId, "crit_guideline_hf_missing_sglt2i");
  });

  it("surfaces integrity warnings for orphaned clinical_value opportunities", () => {
    const report = {
      summary: {
        clinical_findings: [],
        actions: [],
        cost: {
          opportunities: [
            {
              medication: "Glipizide",
              issue: "Low acquisition cost but higher hypoglycemia risk",
              clinical_value: true,
              rule_id: "glipizide_ckd_risk",
            },
          ],
          integrity_warnings: [
            {
              code: "guideline_gap_cannot_be_cost_evidence",
              message: "A guideline/clinical gap was blocked from cost opportunities.",
              issue: "Low acquisition cost but higher hypoglycemia risk",
            },
          ],
        },
      },
    };

    const model = buildMissionControlModel(report);
    assert.equal(model.findings.length, 1);
    assert.equal(model.findings[0].kind, "optimization");
    assert.ok(model.findings[0].integrityWarning);
    assert.ok(model.integrityWarnings.length >= 2);
    assert.ok(model.integrityWarnings.some((warning) => warning.code === "clinical_value_orphan"));
  });

  it("falls back to legacy actions when clinical_findings is empty", () => {
    const report = {
      summary: {
        clinical_findings: [],
        actions: [
          {
            id: "legacy-1",
            priority: "Critical",
            action: "Stop ibuprofen",
            reason: "Bleeding risk",
            category: "interaction",
          },
        ],
      },
    };

    assert.equal(shouldPreferClinicalFindings(report.summary), false);
    const findings = buildFindingsFromReport(report);
    assert.equal(findings.length, 1);
    assert.equal(findings[0].title, "Stop ibuprofen");
    assert.equal(findings[0].severity, "high");
  });

  it("separates primary evidence from supporting guidelines on finding cards", () => {
    const report = {
      summary: {
        clinical_findings: [
          {
            id: "finding-zolpidem",
            rank: 1,
            severity: "high",
            category: "geriatric_safety",
            title: "Geriatric safety review",
            summary: "Documented regimen exceeds the FDA-recommended geriatric dose of 5 mg/day.",
            reason: "Documented regimen exceeds the FDA-recommended geriatric dose of 5 mg/day.",
            recommendation: {
              clinicianPrompt:
                "The FDA label recommends 5 mg in elderly or debilitated patients. Review whether the current dose should be reduced based on the patient's clinical status, treatment response, and fall or cognitive risk.",
            },
            primaryEvidence: [
              {
                source_type: "fda_label",
                relationship: "primary",
                sourceTitle: "FDA label",
              },
            ],
            supportingGuidelines: [
              {
                id: "crit_deprescribing_beers_zolpidem_elderly",
                guidelineDisplay: "AGS Beers Criteria",
                relationship: "supporting",
              },
            ],
            evidence: [
              {
                id: "ev-fda",
                sourceType: "dailymed_label",
                sourceTitle: "FDA label",
              },
              {
                id: "ev-beers",
                sourceType: "guideline_rag",
                sourceTitle: "AGS Beers Criteria",
              },
            ],
          },
        ],
      },
    };

    const findings = buildFindingsFromReport(report);
    assert.equal(findings.length, 1);
    assert.equal(findings[0].evidence.length, 2);
    assert.equal(findings[0].evidence[0].label, "FDA label");
    assert.equal(findings[0].evidence[1].label, "AGS Beers Criteria");
    assert.equal(findings[0].evidence[1].relationship, "supporting");
    assert.equal(findings[0].supportingGuidelines.length, 1);
    assert.equal(findings[0].supportingGuidelines[0].guidelineDisplay, "AGS Beers Criteria");
    assert.match(findings[0].reason, /FDA-recommended geriatric dose/);
    assert.doesNotMatch(findings[0].evidence[0].label, /Beers/);
  });

  it("derives supporting guidelines from guideline evidence when explicit field is missing", () => {
    const report = {
      summary: {
        clinical_findings: [
          {
            id: "finding-hyperkalemia",
            rank: 1,
            severity: "high",
            category: "interaction",
            title: "Hyperkalemia risk",
            reason: "Potassium elevated with ACE inhibitor.",
            primaryEvidence: [
              {
                source_type: "fda_label",
                relationship: "primary",
                sourceTitle: "FDA DailyMed",
                canonicalUrl: "https://dailymed.nlm.nih.gov/",
              },
            ],
            evidence: [
              {
                sourceType: "dailymed_label",
                sourceTitle: "FDA DailyMed",
                canonicalUrl: "https://dailymed.nlm.nih.gov/",
                excerpt: "Monitor serum potassium.",
              },
              {
                sourceType: "guideline_rag",
                sourceTitle: "KDIGO CKD Guideline",
                excerpt: "Avoid potassium-raising combinations in advanced CKD.",
                canonicalUrl: "https://kdigo.org/",
              },
            ],
          },
        ],
      },
    };

    const findings = buildFindingsFromReport(report);
    assert.equal(findings[0].evidence.length, 2);
    assert.equal(findings[0].evidence[0].excerpt, "Monitor serum potassium.");
    assert.equal(findings[0].evidence[1].label, "KDIGO CKD Guideline");
    assert.match(findings[0].evidence[1].excerpt, /potassium-raising/);
    assert.equal(findings[0].supportingGuidelines.length, 1);
  });

  it("shows one FDA DailyMed link for RAAS hyperkalemia instead of a mashup supporting duplicate", () => {
    const excerpt = (
      "Spironolactone can cause hyperkalemia. This risk is increased in patients "
      + "taking ACE inhibitors, angiotensin II antagonists, NSAIDs, or potassium supplements."
    );
    const report = {
      summary: {
        clinical_findings: [
          {
            id: "crit_src_hyperkalemia_raas_triple",
            rank: 1,
            severity: "high",
            title: "lisinopril + spironolactone",
            reason: "Serum potassium at or above 5.0 mmol/L with concurrent ACE inhibitor and MRA.",
            primaryEvidence: [{
              source_type: "fda_label",
              relationship: "primary",
              sourceTitle: "FDA DailyMed",
              sectionTitle: "Warnings and Precautions",
              reference_url: "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=spironolactone",
              excerpt,
            }],
            evidence: [
              {
                sourceType: "dailymed_label",
                sourceTitle: "FDA DailyMed",
                sectionTitle: "Warnings and Precautions",
                excerpt,
                canonicalUrl: "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=spironolactone",
              },
              {
                sourceType: "guideline_rag",
                sourceTitle: "FDA DailyMed",
                sectionLocator: "—",
                excerpt,
              },
            ],
          },
        ],
      },
    };

    const findings = buildFindingsFromReport(report);
    assert.equal(findings[0].evidence.length, 1);
    assert.equal(findings[0].evidence[0].label, "FDA DailyMed");
    assert.equal(findings[0].evidence[0].relationship, "primary");
    assert.equal(findings[0].evidence[0].section, "Warnings and Precautions");
    assert.match(findings[0].evidence[0].url, /dailymed.*spironolactone/);
    assert.match(findings[0].evidence[0].excerpt, /Spironolactone can cause hyperkalemia/);
    assert.doesNotMatch(findings[0].evidence[0].label, /ACC-AHA/);
  });

  it("adds Beers from criterion fallback when supportingGuidelines missing from stored report", () => {
    const report = {
      summary: {
        clinical_findings: [
          {
            id: "crit_dose_override_zolpidem_geriatric_max",
            rank: 1,
            severity: "high",
            title: "Geriatric safety review",
            reason: "Documented regimen exceeds the FDA-recommended geriatric dose of 5 mg/day.",
            primaryEvidence: [{ source_type: "fda_label", relationship: "primary" }],
            evidence: [
              {
                sourceType: "dailymed_label",
                sourceTitle: "FDA label",
                excerpt: "Recommended dose is 5 mg in elderly or debilitated patients.",
                canonicalUrl: "https://dailymed.nlm.nih.gov/",
              },
            ],
          },
        ],
      },
    };

    const findings = buildFindingsFromReport(report);
    assert.equal(findings[0].evidence.length, 2);
    assert.equal(findings[0].evidence[0].label, "FDA label");
    assert.match(findings[0].evidence[0].excerpt, /5 mg/);
    assert.equal(findings[0].evidence[1].label, "AGS Beers Criteria");
    assert.equal(findings[0].evidence[1].relationship, "supporting");
    assert.match(findings[0].evidence[1].excerpt, /falls/i);
    assert.match(findings[0].evidence[0].url, /drugInfo\.cfm\?setid=2abdcf77/);
    assert.match(findings[0].evidence[1].url, /agsjournals\.onlinelibrary\.wiley\.com\/doi\/abs\/10\.1111\/jgs\.18372/);
    assert.match(findings[0].supportingGuidelines[0].originalSourceUrl, /agsjournals\.onlinelibrary\.wiley\.com\/doi\/abs\/10\.1111\/jgs\.18372/);
  });

  it("still builds a report when evidence rows are null or missing fields", () => {
    const report = {
      summary: {
        clinical_findings: [
          {
            id: "crit_src_hyperkalemia_raas_triple",
            rank: 1,
            severity: "high",
            title: "lisinopril + spironolactone",
            reason: "Hyperkalemia triple threat.",
            evidence: [
              null,
              "FDA DailyMed",
              {
                sourceType: "dailymed_label",
                sourceTitle: "FDA DailyMed",
                excerpt: "Spironolactone can cause hyperkalemia.",
                canonicalUrl: "https://dailymed.nlm.nih.gov/dailymed/search.cfm?labeltype=human&query=spironolactone",
              },
            ],
          },
        ],
      },
    };

    const findings = buildFindingsFromReport(report);
    assert.equal(findings.length, 1);
    assert.equal(findings[0].title, "lisinopril + spironolactone");
    assert.ok(findings[0].evidence.length >= 1);
    assert.equal(typeof findings[0].evidence[0].label, "string");
    assert.ok(findings[0].evidence.every((item) => (
      item.excerpt == null || typeof item.excerpt === "string"
    )));
  });
});
