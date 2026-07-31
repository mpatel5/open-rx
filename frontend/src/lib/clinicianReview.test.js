import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { buildMissionControlModel } from "./clinicalMissionControl.js";
import {
  ANALYSIS_COMPLETE_LEAD,
  CLINICIAN_POST_ANALYSIS_SCREEN,
  intakeProfileFromIntakePayload,
  missionControlModelForReview,
  normalizeClinicianAnalysis,
  prepareClinicianReviewRegistration,
  resolveClinicianPostAnalysisScreen,
} from "./clinicianReview.js";

const baseSummary = {
  patient: {
    name: "Mary Johnson",
    age: 78,
    sex: "female",
    conditions: ["Atrial fibrillation"],
    labs: { egfr: 42, potassium: 5.1 },
  },
  medication_count: 2,
  medications: [
    { generic_name: "Warfarin", status: "found" },
    { generic_name: "Ibuprofen", status: "found" },
  ],
  actions: [
    {
      id: "REC-001",
      priority: "Critical",
      action: "Stop ibuprofen",
      reason: "Bleeding risk with warfarin.",
      plain_language: "Discontinue ibuprofen.",
      category: "interaction",
    },
  ],
  arbitration: { hard_stop_count: 1, warning_count: 0 },
  data_quality: { critical_labs_missing: false },
  cost: { estimated_monthly_savings: 20 },
};

const manualIntakePayload = {
  medications: ["Warfarin 5 mg daily", "Ibuprofen 400 mg PRN"],
  name: "Mary Johnson",
  age: 78,
  sex: "female",
  conditions: ["Atrial fibrillation"],
  allergies: ["Penicillin"],
  allergies_reviewed: true,
  labs: { egfr: 42, potassium: 5.1 },
};

const providerProfile = {
  medications: ["Warfarin 5 mg daily", "Ibuprofen 400 mg PRN"],
  age: 78,
  sex: "female",
  conditions: ["Atrial fibrillation"],
  allergies: ["Penicillin"],
  allergies_reviewed: true,
  labs: { egfr: 42, potassium: 5.1 },
  medFollowUps: {},
};

function analysisFrom(path) {
  const analysis = {
    summary: structuredClone(baseSummary),
    result: { patient: { allergies: ["Penicillin"] } },
  };

  if (path === "demo") {
    return analysis;
  }

  if (path === "saved") {
    return {
      ...analysis,
      intakeProfile: providerProfile,
      caseId: "case-saved-1",
    };
  }

  if (path === "provider") {
    return {
      ...analysis,
      intakeProfile: providerProfile,
    };
  }

  if (path === "manual-intake" || path === "start-intake") {
    return analysis;
  }

  return analysis;
}

describe("clinicianReview", () => {
  it("routes successful clinician analyses to Mission Control only", () => {
    assert.equal(
      resolveClinicianPostAnalysisScreen({ success: true, role: "clinician" }),
      CLINICIAN_POST_ANALYSIS_SCREEN
    );
    assert.equal(
      resolveClinicianPostAnalysisScreen({ success: false, role: "clinician" }),
      null
    );
    assert.equal(
      resolveClinicianPostAnalysisScreen({ success: true, role: "patient" }),
      null
    );
  });

  it("normalizes every clinician entry path to the same Mission Control model", () => {
    const paths = [
      { name: "demo", options: {} },
      { name: "saved", options: { caseId: "case-saved-1" } },
      { name: "provider", options: { intakeProfile: providerProfile } },
      {
        name: "manual-intake",
        options: { intakePayload: manualIntakePayload },
      },
      {
        name: "start-intake",
        options: { intakePayload: manualIntakePayload },
      },
    ];

    const models = paths.map(({ name, options }) => {
      const normalized = normalizeClinicianAnalysis(analysisFrom(name), options);
      const registration = prepareClinicianReviewRegistration(analysisFrom(name), options);
      assert.equal(registration.screen, CLINICIAN_POST_ANALYSIS_SCREEN);
      assert.ok(registration.normalized.summary);
      assert.ok(registration.caseEntry.report.summary);
      return missionControlModelForReview(normalized);
    });

    const reference = models[0];
    for (const model of models.slice(1)) {
      const { id: _idA, ...patientA } = model.patient;
      const { id: _idB, ...patientB } = reference.patient;
      assert.deepEqual(patientA, patientB);
      assert.equal(model.findings.length, reference.findings.length);
      assert.deepEqual(model.metrics, reference.metrics);
      assert.deepEqual(model.patientInfo.allergies, reference.patientInfo.allergies);
      assert.ok(model.patientInfo.labs.length >= 2);
      assert.ok(model.patientInfo.medications.length >= 2);
    }
  });

  it("builds intake profile from manual intake payload", () => {
    const profile = intakeProfileFromIntakePayload(manualIntakePayload);
    assert.equal(profile.allergies[0], "Penicillin");
    assert.equal(profile.labs.egfr, 42);

    const normalized = normalizeClinicianAnalysis(
      { summary: baseSummary, result: {} },
      { intakePayload: manualIntakePayload }
    );
    const model = buildMissionControlModel(normalized, normalized.intakeProfile);
    assert.equal(model.patientInfo.allergies[0], "Penicillin");
  });

  it("exposes a stable analysis-complete lead for Provider Home", () => {
    assert.match(ANALYSIS_COMPLETE_LEAD, /Mission Control/i);
  });
});
