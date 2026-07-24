import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  buildFindingsFromReport,
  buildMetricsFromFindings,
  buildMissionControlModel,
  estimatedAnnualSavings,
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
});
