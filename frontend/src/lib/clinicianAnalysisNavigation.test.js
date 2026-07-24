import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  CLINICIAN_POST_ANALYSIS_SCREEN,
  prepareClinicianReviewRegistration,
  resolveClinicianPostAnalysisScreen,
} from "./clinicianReview.js";

const analysis = {
  summary: {
    patient: { name: "Mary Johnson", age: 78, sex: "female" },
    actions: [{ id: "REC-001", priority: "High", action: "Review finding", reason: "Test" }],
    medications: [{ generic_name: "Warfarin" }],
    arbitration: { hard_stop_count: 0, warning_count: 0 },
    data_quality: { critical_labs_missing: false },
  },
  result: { patient: {} },
};

const providerProfile = {
  medications: ["Warfarin 5 mg daily"],
  age: 78,
  sex: "female",
  allergies: ["Penicillin"],
  allergies_reviewed: true,
  labs: { egfr: 42 },
  medFollowUps: {},
};

describe("clinician analysis navigation", () => {
  const entryPaths = [
    { label: "demo case", options: {} },
    { label: "saved case", options: { caseId: "case-1", intakeProfile: providerProfile } },
    { label: "provider structured intake", options: { intakeProfile: providerProfile } },
    { label: "manual intake", options: { intakePayload: { ...providerProfile, conditions: [] } } },
    { label: "start/intake screen", options: { intakePayload: { ...providerProfile, conditions: [] } } },
  ];

  for (const path of entryPaths) {
    it(`opens Mission Control after successful ${path.label} analysis`, () => {
      const screen = resolveClinicianPostAnalysisScreen({ success: true, role: "clinician" });
      assert.equal(screen, CLINICIAN_POST_ANALYSIS_SCREEN);

      const registration = prepareClinicianReviewRegistration(analysis, path.options);
      assert.equal(registration.screen, CLINICIAN_POST_ANALYSIS_SCREEN);
      assert.ok(registration.normalized.summary.actions.length);
      assert.ok(registration.caseEntry.report.summary);
    });
  }

  it("keeps failed clinician analyses off Mission Control", () => {
    assert.equal(resolveClinicianPostAnalysisScreen({ success: false, role: "clinician" }), null);
  });

  it("does not route patient analyses to Mission Control", () => {
    assert.equal(resolveClinicianPostAnalysisScreen({ success: true, role: "patient" }), null);
  });
});
