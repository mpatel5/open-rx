import {
  archivePatient as archivePatientInRegistry,
  buildCaseEntryFromReview,
  createFollowUpReview,
  createPatient,
  createReview,
  importDemoPatient,
  listOpenCaseEntries,
  loadRegistry,
  mergePatients,
  restorePatient as restorePatientInRegistry,
  REVIEW_STATUS,
  saveRegistry,
  updateReviewDraft,
  upsertCompletedReview,
} from "./clinicianRegistry.js";
import { buildSparcDemoCase } from "./sparcDemoCase.js";

const CLINICIAN_CASES_KEY = "openrx.clinician_cases";
export const MAX_CLINICIAN_CASES = 25;

export function clinicianCaseLabel(analysis, profile) {
  const patient = analysis?.summary?.patient || {};
  if (patient.name && patient.name !== "Unknown patient") {
    const bits = [patient.name];
    if (patient.age != null) bits.push(String(patient.age));
    if (patient.sex) bits.push(patient.sex === "female" ? "F" : "M");
    return bits.join(" · ");
  }

  const meds = (profile?.medications || [])
    .map((item) => (typeof item === "string" ? item : item?.name))
    .filter(Boolean);
  if (meds.length) {
    const preview = meds.slice(0, 2).join(", ");
    return meds.length > 2 ? `${preview} +${meds.length - 2}` : preview;
  }

  return "Saved case";
}

export function normalizeCaseName(name) {
  const trimmed = String(name || "").trim();
  return trimmed || null;
}

export function buildClinicianCase({ id, analysis, intakeProfile, name, patientId = null }) {
  const profile = intakeProfile || analysis?.intakeProfile || null;
  const report = profile ? { ...analysis, intakeProfile: profile } : analysis;
  const resolvedName = normalizeCaseName(name) || clinicianCaseLabel(analysis, profile);
  return {
    id: id || `case-${Date.now()}`,
    patientId,
    savedAt: new Date().toISOString(),
    name: resolvedName,
    medCount: analysis?.summary?.medication_count ?? profile?.medications?.length ?? null,
    risk: analysis?.summary?.risk?.display || null,
    report,
    intakeProfile: profile,
  };
}

export function loadClinicianRegistry() {
  return loadRegistry();
}

export function saveClinicianRegistry(registry) {
  return saveRegistry(registry);
}

export function loadClinicianCases() {
  const registry = loadRegistry();
  return listOpenCaseEntries(registry, { includeDemo: true });
}

/**
 * Archive-only: records are preserved in the clinician registry and audit log.
 */
export function deleteClinicianCase(id, { reason = "Archived from saved cases", actor = "clinician" } = {}) {
  const registry = loadRegistry();
  const review = registry.reviews.find((item) => item.id === id);
  if (!review) return loadClinicianCases();
  let next = archivePatientInRegistry(registry, review.patientId, { reason, actor });
  next = saveRegistry(next);
  return listOpenCaseEntries(next, { includeDemo: true });
}

export function upsertClinicianCase(entry) {
  let registry = loadRegistry();
  registry = upsertCompletedReview(registry, entry);
  registry = saveRegistry(registry);
  return listOpenCaseEntries(registry, { includeDemo: true }).slice(0, MAX_CLINICIAN_CASES);
}

export function ensureDemoCasesInRegistry(registry, settings = {}) {
  if (settings?.showDemoPatient === false) return registry;
  const demo = buildSparcDemoCase();
  return saveRegistry(importDemoPatient(registry, demo));
}

export function getClinicianCaseEntry(registry, reviewId) {
  return buildCaseEntryFromReview(registry, reviewId);
}

export function archiveClinicianPatient(registry, patientId, options) {
  return saveRegistry(archivePatientInRegistry(registry, patientId, options));
}

export function restoreClinicianPatient(registry, patientId, options) {
  return saveRegistry(restorePatientInRegistry(registry, patientId, options));
}

export function mergeClinicianPatients(registry, sourcePatientId, targetPatientId, options) {
  return saveRegistry(mergePatients(registry, sourcePatientId, targetPatientId, options));
}

export function startDraftReview(registry, options = {}) {
  const { registry: withPatient, patient } = createPatient(registry, options);
  const { registry: withReview, review } = createReview(withPatient, {
    patientId: patient.id,
    status: REVIEW_STATUS.DRAFT,
    actor: options.actor,
  });
  return { registry: saveRegistry(withReview), patient, review };
}

export function saveDraftReview(registry, reviewId, patch, options = {}) {
  return saveRegistry(updateReviewDraft(registry, reviewId, { ...patch, actor: options.actor }));
}

// Legacy key retained for one-time migration only.
export const LEGACY_CLINICIAN_CASES_KEY = CLINICIAN_CASES_KEY;
