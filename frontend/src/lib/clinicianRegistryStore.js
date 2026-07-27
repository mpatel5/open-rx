import {
  archiveClinicianPatientApi,
  createClinicianPatient,
  createClinicianReviewApi,
  createFollowUpReviewApi,
  completeClinicianReviewApi,
  fetchClinicianAuditEvents,
  fetchClinicianRegistrySnapshot,
  mergeClinicianPatientsApi,
  restoreClinicianPatientApi,
  updateClinicianReviewDraftApi,
} from "./clinicianRegistryApi.js";
import {
  REVIEW_STATUS,
  buildCaseEntryFromReview,
  listOpenCaseEntries,
  loadRegistry,
  saveRegistry,
} from "./clinicianRegistry.js";

export async function loadRegistryFromServer(options = {}) {
  const payload = await fetchClinicianRegistrySnapshot(options);
  return {
    registry: {
      version: 3,
      patients: payload.patients || [],
      reviews: payload.reviews || [],
      auditLog: payload.auditLog || [],
      source: "server",
    },
    workflowCounts: payload.workflowCounts || {},
  };
}

export async function tryLoadRegistryHybrid(localRegistry, options = {}) {
  try {
    return await loadRegistryFromServer(options);
  } catch {
    return {
      registry: localRegistry || loadRegistry(),
      workflowCounts: null,
      offline: true,
    };
  }
}

export async function persistPatientArchive(patientId, { reason, recordVersion, localRegistry, actor }) {
  try {
    await archiveClinicianPatientApi(patientId, { reason, recordVersion });
    const { registry } = await loadRegistryFromServer({ includeArchived: true, includeDemo: true });
    return registry;
  } catch {
    const { archivePatient, saveRegistry: save } = await import("./clinicianRegistry.js");
    return save(archivePatient(localRegistry, patientId, { reason, actor }));
  }
}

export async function persistPatientRestore(patientId, { recordVersion, localRegistry, actor }) {
  try {
    await restoreClinicianPatientApi(patientId, { recordVersion });
    const { registry } = await loadRegistryFromServer({ includeArchived: true, includeDemo: true });
    return registry;
  } catch {
    const { restorePatient, saveRegistry: save } = await import("./clinicianRegistry.js");
    return save(restorePatient(localRegistry, patientId, { actor }));
  }
}

export async function persistPatientMerge({
  sourcePatientId,
  targetPatientId,
  sourceVersion,
  targetVersion,
  localRegistry,
  actor,
}) {
  try {
    await mergeClinicianPatientsApi({
      sourcePatientId,
      targetPatientId,
      sourceVersion,
      targetVersion,
    });
    const { registry } = await loadRegistryFromServer({ includeArchived: true, includeDemo: true });
    return registry;
  } catch {
    const { mergePatients, saveRegistry: save } = await import("./clinicianRegistry.js");
    return save(mergePatients(localRegistry, sourcePatientId, targetPatientId, { actor }));
  }
}

export async function persistStartDraftReview({ displayName, actor, localRegistry }) {
  try {
    const created = await createClinicianPatient({ displayName, environment: "production" });
    const patientId = created?.patient?.id;
    const reviewPayload = await createClinicianReviewApi(patientId, { status: "draft" });
    const { registry } = await loadRegistryFromServer({ includeArchived: true, includeDemo: true });
    return { registry, patient: created.patient, review: reviewPayload.review };
  } catch {
    const { startDraftReview } = await import("./clinicianCases.js");
    return startDraftReview(localRegistry, { displayName, actor });
  }
}

export async function persistDraftUpdate(reviewId, patch, { localRegistry, actor }) {
  try {
    await updateClinicianReviewDraftApi(reviewId, {
      intakeProfile: patch.intakeProfile,
      workspace: patch.workspace,
      intakeStep: patch.intakeStep,
      recordVersion: patch.recordVersion,
    });
    const { registry } = await loadRegistryFromServer({ includeArchived: true, includeDemo: true });
    return registry;
  } catch {
    const { saveDraftReview } = await import("./clinicianCases.js");
    return saveDraftReview(localRegistry, reviewId, patch, { actor });
  }
}

export async function persistCompletedReview(caseEntry, { localRegistry, actor }) {
  try {
    if (caseEntry.patientId && caseEntry.id) {
      await completeClinicianReviewApi(caseEntry.id, {
        report: caseEntry.report,
        intakeProfile: caseEntry.intakeProfile,
        recordVersion: caseEntry.recordVersion,
      });
    }
    const { registry } = await loadRegistryFromServer({ includeArchived: true, includeDemo: true });
    return { registry, cases: listOpenCaseEntries(registry, { includeDemo: true }) };
  } catch {
    const { upsertClinicianCase } = await import("./clinicianCases.js");
    return { registry: localRegistry, cases: upsertClinicianCase(caseEntry) };
  }
}

export async function persistFollowUpReview(reviewId, { localRegistry, actor }) {
  try {
    const payload = await createFollowUpReviewApi(reviewId);
    const { registry } = await loadRegistryFromServer({ includeArchived: true, includeDemo: true });
    return { registry, review: payload.review };
  } catch {
    const { createFollowUpReview, saveRegistry } = await import("./clinicianRegistry.js");
    const result = createFollowUpReview(localRegistry, reviewId, { actor });
    return { registry: saveRegistry(result.registry), review: result.review };
  }
}

export async function loadAuditEventsFromServer(options = {}) {
  try {
    const payload = await fetchClinicianAuditEvents(options);
    return payload.events || [];
  } catch {
    const { sortAuditLog } = await import("./clinicianRegistry.js");
    return sortAuditLog(loadRegistry());
  }
}

export function buildCaseEntryFromRegistry(registry, reviewId) {
  return buildCaseEntryFromReview(registry, reviewId);
}

export function isCompletedReviewImmutable(review) {
  return review?.status === REVIEW_STATUS.COMPLETED && review?.readOnly !== false;
}
