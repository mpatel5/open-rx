import { buildClinicianCase, clinicianCaseLabel } from "./clinicianCases.js";
import { buildMissionControlModel } from "./clinicalMissionControl.js";
import { intakeProfileFromReport } from "./missingLabs.js";
import { enrichAnalysisWithIntake } from "./patientReviewPresentation.js";

export const CLINICIAN_POST_ANALYSIS_SCREEN = "clinical-mission-control";

export const ANALYSIS_COMPLETE_LEAD = (
  "Clinical engine complete. Prioritized findings are in Mission Control. "
  + "You can continue the conversation here or ask follow-up questions below."
);

/**
 * Resolve the screen clinicians should land on after a successful analysis.
 * Failed or incomplete analyses return null so callers keep the intake screen.
 */
export function resolveClinicianPostAnalysisScreen({ success, role }) {
  if (!success || role !== "clinician") return null;
  return CLINICIAN_POST_ANALYSIS_SCREEN;
}

export function intakeProfileFromIntakePayload(payload) {
  if (!payload || typeof payload !== "object") return null;
  return {
    medications: payload.medications || [],
    age: payload.age ?? null,
    sex: payload.sex ?? null,
    pregnant: payload.pregnant ?? null,
    breastfeeding: payload.breastfeeding ?? null,
    menopausal: payload.menopausal ?? null,
    conditions: payload.conditions || [],
    allergies: payload.allergies || [],
    allergies_reviewed: Boolean(
      payload.allergies_reviewed ?? (payload.allergies || []).length
    ),
    labs: payload.labs || {},
    medFollowUps: payload.medFollowUps || {},
  };
}

export function resolveIntakeProfile(analysis, options = {}) {
  return (
    options.intakeProfile
    ?? analysis?.intakeProfile
    ?? analysis?.summary?.intake_profile
    ?? (options.intakePayload ? intakeProfileFromIntakePayload(options.intakePayload) : null)
    ?? intakeProfileFromReport(analysis, null)
  );
}

/**
 * Canonical clinician review adapter. Normalizes API analysis objects from any
 * entry path into the shape Mission Control and ClinicianReport expect.
 */
export function normalizeClinicianAnalysis(analysis, options = {}) {
  if (!analysis?.summary) {
    return analysis;
  }

  const intakeProfile = resolveIntakeProfile(analysis, options);
  const enriched = intakeProfile
    ? enrichAnalysisWithIntake(analysis, intakeProfile)
    : analysis;
  const caseId = options.caseId || enriched?.caseId || null;

  return {
    ...enriched,
    intakeProfile,
    caseId,
  };
}

export function buildProviderWorkspaceSnapshot({
  messages,
  caseId,
  initialProfile,
  showIntake,
  savedCaseName,
  caseSaved,
}) {
  return {
    messages: messages || [],
    caseId: caseId || null,
    initialProfile: initialProfile || null,
    showIntake: Boolean(showIntake),
    savedCaseName: savedCaseName || "",
    caseSaved: Boolean(caseSaved),
  };
}

export function prepareClinicianReviewRegistration(analysis, options = {}) {
  const normalized = normalizeClinicianAnalysis(analysis, options);
  const caseId = options.caseId || normalized.caseId || `case-${Date.now()}`;
  const report = { ...normalized, caseId };
  const caseEntry = buildClinicianCase({
    id: caseId,
    analysis: report,
    intakeProfile: report.intakeProfile,
    name: options.caseName || clinicianCaseLabel(report, report.intakeProfile),
  });

  return {
    normalized: report,
    caseEntry,
    screen: CLINICIAN_POST_ANALYSIS_SCREEN,
  };
}

/** Test helper: Mission Control should see the same model across entry paths. */
export function missionControlModelForReview(report, intakeProfile = null) {
  return buildMissionControlModel(report, intakeProfile || report?.intakeProfile || null);
}
