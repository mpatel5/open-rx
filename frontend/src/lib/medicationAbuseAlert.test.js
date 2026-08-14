import assert from "node:assert/strict";
import { describe, it } from "node:test";
import {
  MEDICATION_ABUSE_ALERT_LABEL,
  MEDICATION_ABUSE_VIEW_REPORT_LABEL,
  attachMedicationAbuseAlertToAnalysis,
  isMedicationAbuseAlertCompleted,
  medicationAbuseAlertButtonLabel,
  medicationAbuseAlertFromAnalysis,
  medicationAbuseAlertScreeningResult,
} from "./medicationAbuseAlert.js";
import { TAPS_INSTRUMENT_ID } from "./tapsIntake.js";

describe("medicationAbuseAlert helpers", () => {
  it("labels idle vs completed button states", () => {
    assert.equal(medicationAbuseAlertButtonLabel(null), MEDICATION_ABUSE_ALERT_LABEL);
    assert.equal(medicationAbuseAlertButtonLabel({}), MEDICATION_ABUSE_ALERT_LABEL);

    const completed = attachMedicationAbuseAlertToAnalysis(
      { result: { substance_related_risk_report: { screening_options: [], screening_results: [] } } },
      {
        instrument_id: TAPS_INSTRUMENT_ID,
        session_id: "sess-1",
        patient_title: "Screening completed",
        dimension_scores: [],
      },
    );
    assert.equal(isMedicationAbuseAlertCompleted(completed), true);
    assert.equal(medicationAbuseAlertButtonLabel(completed), MEDICATION_ABUSE_VIEW_REPORT_LABEL);
  });

  it("attaches medication_abuse_alert and screening_results onto analysis", () => {
    const screeningResult = {
      instrument_id: TAPS_INSTRUMENT_ID,
      session_id: "sess-42",
      patient_title: "Your screening results",
      dimension_scores: [{ dimension_id: "tobacco", score: 0 }],
    };
    const next = attachMedicationAbuseAlertToAnalysis(
      {
        summary: { actions: [] },
        result: {
          substance_related_risk_report: { screening_options: [], screening_results: [] },
          patient_report: { substance_related_risk: {} },
        },
      },
      screeningResult,
    );

    const alert = medicationAbuseAlertFromAnalysis(next);
    assert.equal(alert.status, "completed");
    assert.equal(alert.session_id, "sess-42");
    assert.equal(medicationAbuseAlertScreeningResult(next)?.session_id, "sess-42");
    assert.equal(
      next.result.substance_related_risk_report.screening_results[0].session_id,
      "sess-42",
    );
    assert.equal(
      next.result.patient_report.substance_related_risk.screening_results[0].session_id,
      "sess-42",
    );
  });

  it("reads completed alert from legacy screening_results when medication_abuse_alert missing", () => {
    const analysis = {
      result: {
        substance_related_risk_report: {
          screening_results: [
            { instrument_id: TAPS_INSTRUMENT_ID, session_id: "legacy-1", patient_title: "Done" },
          ],
        },
      },
    };
    assert.equal(isMedicationAbuseAlertCompleted(analysis), true);
    assert.equal(medicationAbuseAlertButtonLabel(analysis), MEDICATION_ABUSE_VIEW_REPORT_LABEL);
    assert.equal(medicationAbuseAlertScreeningResult(analysis)?.session_id, "legacy-1");
  });
});
