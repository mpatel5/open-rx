/**
 * Medication Abuse Alert (TAPS) — post-review popup path.
 * Result persists on the analysis so Saved reviews / Send to Provider keep View Report.
 */

import { TAPS_INSTRUMENT_ID, attachTapsIntakeToAnalysis } from "./tapsIntake.js";

export { TAPS_INSTRUMENT_ID };

export const MEDICATION_ABUSE_ALERT_LABEL = "Medication Abuse Alert";
export const MEDICATION_ABUSE_VIEW_REPORT_LABEL = "View Report";

export function medicationAbuseAlertFromAnalysis(analysis) {
  const alert = analysis?.result?.medication_abuse_alert
    || analysis?.medication_abuse_alert
    || null;
  if (alert && typeof alert === "object") return alert;

  const substance = analysis?.result?.substance_related_risk_report || {};
  const patientSubstance = analysis?.result?.patient_report?.substance_related_risk || {};
  const results = [
    ...(substance.screening_results || []),
    ...(patientSubstance.screening_results || []),
  ];
  const tapsResult = results.find(
    (entry) => (entry?.instrument_id || entry?.tool_id) === TAPS_INSTRUMENT_ID,
  );
  if (tapsResult) {
    return {
      status: "completed",
      screening_result: tapsResult,
    };
  }
  return null;
}

export function isMedicationAbuseAlertCompleted(analysis) {
  const alert = medicationAbuseAlertFromAnalysis(analysis);
  return Boolean(
    alert?.status === "completed"
    && (alert?.screening_result || alert?.result),
  );
}

export function medicationAbuseAlertButtonLabel(analysis) {
  return isMedicationAbuseAlertCompleted(analysis)
    ? MEDICATION_ABUSE_VIEW_REPORT_LABEL
    : MEDICATION_ABUSE_ALERT_LABEL;
}

export function medicationAbuseAlertScreeningResult(analysis) {
  const alert = medicationAbuseAlertFromAnalysis(analysis);
  return alert?.screening_result || alert?.result || null;
}

/**
 * Attach a completed Medication Abuse Alert (TAPS) result onto the analysis payload.
 */
export function attachMedicationAbuseAlertToAnalysis(analysis, screeningResult) {
  if (!analysis || typeof analysis !== "object") return analysis;
  if (!screeningResult) return analysis;

  const withScreening = attachTapsIntakeToAnalysis(analysis, {
    tapsStatus: "completed",
    tapsResult: screeningResult,
  });
  const next = {
    ...withScreening,
    result: {
      ...(withScreening.result || {}),
      medication_abuse_alert: {
        status: "completed",
        instrument_id: screeningResult.instrument_id || TAPS_INSTRUMENT_ID,
        session_id: screeningResult.session_id || null,
        completed_at: screeningResult.completed_at || new Date().toISOString(),
        screening_result: screeningResult,
      },
    },
  };
  return next;
}

export function medicationAbuseAlertPresentation() {
  return {
    instrumentId: TAPS_INSTRUMENT_ID,
    title: MEDICATION_ABUSE_ALERT_LABEL,
    description:
      "Answer a short set of confidential questions about tobacco, alcohol, prescription medication, and other substance use.",
    disclaimer:
      "This screening is optional, is meant to be used with a healthcare professional, and is not a diagnosis.",
    startLabel: "Start screening",
    declineLabel: "Not now",
    officialSourceLabel: "View official NIDA TAPS source (opens in new tab)",
    officialSourceUrl: "https://nida.nih.gov/taps2",
    attributionLabel: "Questions from the National Institute on Drug Abuse (NIDA) TAPS Tool",
  };
}
