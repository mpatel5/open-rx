import {
  archiveClinicianPatientApi,
  createClinicianPatient,
  createClinicianReviewApi,
  createFollowUpReviewApi,
  completeClinicianReviewApi,
  deleteClinicianPatientApi,
  fetchClinicianAuditEvents,
  fetchClinicianRegistrySnapshot,
  mergeClinicianPatientsApi,
  restoreClinicianPatientApi,
  updateClinicianPatientApi,
  updateClinicianReviewDraftApi,
} from "./clinicianRegistryApi.js";
import {
  REVIEW_STATUS,
  buildCaseEntryFromReview,
  enrichCaseEntryForPersist,
  getPatient,
  getReview,
  listOpenCaseEntries,
  loadRegistry,
  renameCompletedCase,
  mergePatientRecord,
  deletePatientRecord,
  saveRegistry,
} from "./clinicianRegistry.js";

export { enrichCaseEntryForPersist };

function isReviewCompleted(review) {
  if (!review) return false;
  return review.status === REVIEW_STATUS.COMPLETED
    || review.readOnly === true
    || Boolean(review.completedAt);
}

function isReviewConflictError(err) {
  const message = String(err?.message || "");
  return /immutable|modified by another session/i.test(message);
}

function isVersionConflictError(err) {
  const message = String(err?.message || "");
  return /modified by another session/i.test(message);
}

async function patchPatientDisplayName(patientId, { displayName, recordVersion }) {
  try {
    return await updateClinicianPatientApi(patientId, { displayName, recordVersion });
  } catch (err) {
    if (isVersionConflictError(err) && recordVersion != null) {
      return updateClinicianPatientApi(patientId, { displayName, recordVersion: null });
    }
    throw err;
  }
}

async function hydrateRegistryForSave(localRegistry, reviewId) {
  const localReview = getReview(localRegistry, reviewId);
  if (isReviewCompleted(localReview)) {
    return localRegistry;
  }
  try {
    const loaded = await loadRegistryFromServer({ includeArchived: true, includeDemo: true });
    saveRegistry(loaded.registry);
    return loaded.registry;
  } catch {
    return localRegistry;
  }
}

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

export async function persistPatientDelete(patientId, { recordVersion, localRegistry, actor }) {
  try {
    await deleteClinicianPatientApi(patientId, { recordVersion });
    const { registry } = await loadRegistryFromServer({ includeArchived: true, includeDemo: true });
    return registry;
  } catch {
    const { saveRegistry: save } = await import("./clinicianRegistry.js");
    return save(deletePatientRecord(localRegistry, patientId, { actor }));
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
  const enriched = enrichCaseEntryForPersist(localRegistry, caseEntry);
  const review = getReview(localRegistry, enriched.id);

  if (isReviewCompleted(review)) {
    return persistCaseRename(caseEntry, { localRegistry, actor });
  }

  try {
    if (enriched.patientId && enriched.id) {
      await completeClinicianReviewApi(enriched.id, {
        report: enriched.report,
        intakeProfile: enriched.intakeProfile,
        recordVersion: enriched.recordVersion,
      });
      const { registry } = await loadRegistryFromServer({ includeArchived: true, includeDemo: true });
      saveRegistry(registry);
      if (String(caseEntry.name || "").trim()) {
        return persistCaseRename(caseEntry, { localRegistry: registry, actor });
      }
      return {
        registry,
        cases: listOpenCaseEntries(registry, { includeDemo: true }),
        serverSynced: true,
      };
    }
  } catch (err) {
    if (isReviewConflictError(err)) {
      return persistCaseRename(caseEntry, { localRegistry, actor });
    }
    // Fall back to local registry persistence below.
  }

  const { upsertClinicianCase } = await import("./clinicianCases.js");
  const cases = upsertClinicianCase(enriched, localRegistry);
  return {
    registry: loadRegistry(),
    cases,
    serverSynced: false,
  };
}

export async function persistCaseRename(caseEntry, { localRegistry, actor }) {
  let registry = localRegistry;
  let enriched = enrichCaseEntryForPersist(registry, caseEntry);
  let review = getReview(registry, enriched.id);
  let patientId = enriched.patientId || review?.patientId || null;

  if (!patientId) {
    try {
      const loaded = await loadRegistryFromServer({ includeArchived: true, includeDemo: true });
      registry = loaded.registry;
      enriched = enrichCaseEntryForPersist(registry, caseEntry);
      review = getReview(registry, enriched.id);
      patientId = enriched.patientId || review?.patientId || null;
    } catch {
      // Keep using the local registry snapshot.
    }
  }

  const renameArgs = {
    reviewId: enriched.id,
    name: enriched.name,
    patientId,
    actor,
  };

  if (!patientId) {
    const { upsertCompletedReview } = await import("./clinicianRegistry.js");
    const next = saveRegistry(upsertCompletedReview(registry, enriched, { actor }));
    const { MAX_CLINICIAN_CASES } = await import("./clinicianCases.js");
    return {
      registry: next,
      cases: listOpenCaseEntries(next, { includeDemo: true }).slice(0, MAX_CLINICIAN_CASES),
      serverSynced: false,
    };
  }

  registry = saveRegistry(renameCompletedCase(registry, renameArgs));
  let serverSynced = false;

  try {
    const displayName = String(enriched.name || "").trim();
    if (displayName) {
      const patient = getPatient(registry, patientId);
      const response = await patchPatientDisplayName(patientId, {
        displayName,
        recordVersion: enriched.patientRecordVersion ?? patient?.recordVersion ?? null,
      });
      serverSynced = true;
      if (response?.patient) {
        registry = saveRegistry(renameCompletedCase(
          mergePatientRecord(registry, response.patient),
          renameArgs,
        ));
      }
      try {
        const loaded = await loadRegistryFromServer({ includeArchived: true, includeDemo: true });
        registry = saveRegistry(renameCompletedCase(loaded.registry, renameArgs));
      } catch {
        // Keep the locally renamed registry from above.
      }
    }
  } catch {
    // Keep the locally renamed registry from above.
  }

  const { MAX_CLINICIAN_CASES } = await import("./clinicianCases.js");
  return {
    registry,
    cases: listOpenCaseEntries(registry, { includeDemo: true }).slice(0, MAX_CLINICIAN_CASES),
    serverSynced,
  };
}

export async function persistCaseSave(caseEntry, { localRegistry, actor }) {
  const registry = await hydrateRegistryForSave(localRegistry, caseEntry.id);
  const review = getReview(registry, caseEntry.id);
  if (isReviewCompleted(review)) {
    return persistCaseRename(caseEntry, { localRegistry: registry, actor });
  }
  return persistCompletedReview(caseEntry, { localRegistry: registry, actor });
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
