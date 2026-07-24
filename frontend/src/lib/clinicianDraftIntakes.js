import { clinicianCaseLabel } from "./clinicianCases.js";

export const INTAKE_STEP_LABELS = {
  upload: "Upload chart",
  manual_entry: "Manual entry",
  describe_patient: "Describe patient",
  medications: "Confirm medications",
  new_medication: "New medication",
  strength_options_loading: "Medication details",
  age: "Age and demographics",
  sex: "Sex",
  reproductive: "Reproductive status",
  ob_care: "OB care",
  allergies: "Medication allergies",
  labs_loading: "Labs",
  labs: "Enter labs",
  followups_loading: "Clinical follow-ups",
  follow_up: "Resolve missing information",
  ready_to_analyze: "Ready to run analysis",
  confirm_extracted: "Confirm extracted information",
};

/**
 * @typedef {object} ClinicianDraftIntake
 * @property {string} id
 * @property {string} label
 * @property {string} intakeStep
 * @property {string} intakeStepLabel
 * @property {string} updatedAt
 * @property {object|null} initialProfile
 * @property {object|null} workspace
 */

export function intakeStepLabel(stepId) {
  return INTAKE_STEP_LABELS[stepId] || "Continue intake";
}

export function deriveDraftIntakeStep({
  showIntake = false,
  pendingIngest = null,
  initialProfile = null,
  hasAnalysis = false,
}) {
  if (hasAnalysis) return null;

  if (pendingIngest?.type === "file") {
    return { intakeStep: "upload", intakeStepLabel: intakeStepLabel("upload") };
  }
  if (pendingIngest?.type === "text") {
    return { intakeStep: "manual_entry", intakeStepLabel: intakeStepLabel("manual_entry") };
  }
  if (!showIntake) {
    return { intakeStep: "describe_patient", intakeStepLabel: intakeStepLabel("describe_patient") };
  }

  const profile = initialProfile || {};
  const meds = profile.medications || [];
  if (!meds.length) {
    return { intakeStep: "medications", intakeStepLabel: intakeStepLabel("medications") };
  }
  if (profile.age == null) {
    return { intakeStep: "age", intakeStepLabel: intakeStepLabel("age") };
  }
  if (!profile.sex) {
    return { intakeStep: "sex", intakeStepLabel: intakeStepLabel("sex") };
  }
  if (!profile.allergies_reviewed) {
    return { intakeStep: "allergies", intakeStepLabel: intakeStepLabel("allergies") };
  }
  if (Object.keys(profile.labs || {}).length === 0 && profile.medications?.length) {
    return { intakeStep: "labs", intakeStepLabel: intakeStepLabel("labs") };
  }

  return {
    intakeStep: "ready_to_analyze",
    intakeStepLabel: intakeStepLabel("ready_to_analyze"),
  };
}

export function buildDraftIntakeRecord({
  id,
  label,
  updatedAt,
  intakeStep,
  intakeStepLabel: stepLabel,
  initialProfile = null,
  workspace = null,
}) {
  return {
    id,
    label: label || clinicianCaseLabel(null, initialProfile) || "Intake draft",
    intakeStep,
    intakeStepLabel: stepLabel || intakeStepLabel(intakeStep),
    updatedAt: updatedAt || new Date().toISOString(),
    initialProfile,
    workspace,
  };
}

export function upsertDraftIntake(drafts, nextDraft) {
  if (!nextDraft?.id) return drafts || [];
  return [
    nextDraft,
    ...(drafts || []).filter((item) => item.id !== nextDraft.id),
  ];
}

export function removeDraftIntake(drafts, draftId) {
  return (drafts || []).filter((item) => item.id !== draftId);
}
