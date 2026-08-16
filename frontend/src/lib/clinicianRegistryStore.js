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
  blockReviewDrafting,
  isReviewDraftingBlocked,
  runSerializedReviewMutation,
  unblockReviewDrafting,
} from "./clinicianReviewMutations.js";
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
export {
  blockReviewDrafting,
  isReviewDraftingBlocked,
  unblockReviewDrafting,
} from "./clinicianReviewMutations.js";

function isReviewCompleted(review) {
  if (!review) return false;
  return review.status === REVIEW_STATUS.COMPLETED
    || review.readOnly === true
    || Boolean(review.completedAt);
}

function isReviewImmutableError(err) {
  const message = String(err?.message || "");
  return /immutable|Cannot modify a completed review/i.test(message);
}

function isVersionConflictError(err) {
  if (Number(err?.status) === 409) {
    const message = String(err?.message || err?.detail || "");
    return /modified by another session/i.test(message);
  }
  const message = String(err?.message || "");
  return /modified by another session/i.test(message);
}

function isOfflineError(err) {
  const message = String(err?.message || "");
  return /Could not reach the OpenRx API/i.test(message);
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

async function reloadRegistryFromServer() {
  const loaded = await loadRegistryFromServer({ includeArchived: true, includeDemo: true });
  saveRegistry(loaded.registry);
  return loaded.registry;
}

async function updateReviewDraftOnServer(reviewId, patch) {
  try {
    await updateClinicianReviewDraftApi(reviewId, patch);
    return reloadRegistryFromServer();
  } catch (err) {
    if (isVersionConflictError(err) && patch.recordVersion != null) {
      const registry = await reloadRegistryFromServer();
      const review = getReview(registry, reviewId);
      if (isReviewCompleted(review)) {
        return registry;
      }
      await updateClinicianReviewDraftApi(reviewId, {
        ...patch,
        recordVersion: review?.recordVersion ?? null,
      });
      return reloadRegistryFromServer();
    }
    if (isReviewImmutableError(err)) {
      return reloadRegistryFromServer();
    }
    throw err;
  }
}

async function completeReviewOnServer(reviewId, payload) {
  try {
    await completeClinicianReviewApi(reviewId, payload);
    return reloadRegistryFromServer();
  } catch (err) {
    if (isVersionConflictError(err) && payload.recordVersion != null) {
      const registry = await reloadRegistryFromServer();
      const review = getReview(registry, reviewId);
      if (isReviewCompleted(review)) {
        return registry;
      }
      await completeClinicianReviewApi(reviewId, {
        ...payload,
        recordVersion: review?.recordVersion ?? null,
      });
      return reloadRegistryFromServer();
    }
    if (isReviewImmutableError(err)) {
      return reloadRegistryFromServer();
    }
    throw err;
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
  } catch (error) {
    // Server explicitly rejected the delete (not archived, version conflict, auth).
    // Don't hide that behind a local fallback — the patient would reappear on refresh.
    if (error?.status) throw error;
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
  if (!reviewId || isReviewDraftingBlocked(reviewId)) {
    return localRegistry;
  }
  const localReview = getReview(localRegistry, reviewId);
  if (isReviewCompleted(localReview)) {
    return localRegistry;
  }

  return runSerializedReviewMutation(reviewId, async () => {
    if (isReviewDraftingBlocked(reviewId)) {
      return localRegistry;
    }
    // Resolve version inside the chain so queued autosaves do not reuse a
    // stale recordVersion captured before earlier saves committed.
    const currentRegistry = loadRegistry();
    const currentReview = getReview(currentRegistry, reviewId);
    if (isReviewCompleted(currentReview)) {
      return currentRegistry;
    }
    try {
      return await updateReviewDraftOnServer(reviewId, {
        intakeProfile: patch.intakeProfile,
        workspace: patch.workspace,
        intakeStep: patch.intakeStep,
        recordVersion: currentReview?.recordVersion ?? null,
      });
    } catch (err) {
      if (isOfflineError(err)) {
        const { saveDraftReview } = await import("./clinicianCases.js");
        return saveDraftReview(localRegistry, reviewId, patch, { actor });
      }
      throw err;
    }
  });
}

export async function persistCompletedReview(caseEntry, { localRegistry, actor }) {
  let registry = await hydrateRegistryForSave(localRegistry, caseEntry.id);
  let enriched = enrichCaseEntryForPersist(registry, caseEntry);
  let review = getReview(registry, enriched.id);

  if (isReviewCompleted(review)) {
    return persistCaseRename(caseEntry, { localRegistry: registry, actor });
  }

  if (!enriched.patientId || !enriched.id) {
    const { upsertClinicianCase } = await import("./clinicianCases.js");
    const cases = upsertClinicianCase(enriched, registry);
    return {
      registry: loadRegistry(),
      cases,
      serverSynced: false,
    };
  }

  return runSerializedReviewMutation(enriched.id, async () => {
    registry = await hydrateRegistryForSave(registry, enriched.id);
    enriched = enrichCaseEntryForPersist(registry, caseEntry);
    review = getReview(registry, enriched.id);
    if (isReviewCompleted(review)) {
      return persistCaseRename(caseEntry, { localRegistry: registry, actor });
    }

    blockReviewDrafting(enriched.id);
    try {
      registry = await completeReviewOnServer(enriched.id, {
        report: enriched.report,
        intakeProfile: enriched.intakeProfile,
        recordVersion: enriched.recordVersion,
      });
      const proposedName = String(caseEntry.name || "").trim();
      const patient = enriched.patientId ? getPatient(registry, enriched.patientId) : null;
      const currentName = String(patient?.displayName || "").trim();
      // Completing a review must keep "New patient" (or any existing name).
      // Only rename when the clinician explicitly chose a different patient name.
      const shouldRename = Boolean(
        proposedName
        && proposedName !== "New patient"
        && proposedName !== "Saved case"
        && proposedName !== currentName
        && proposedName !== "Unknown patient"
      );
      if (shouldRename) {
        return persistCaseRename(caseEntry, { localRegistry: registry, actor });
      }
      return {
        registry,
        cases: listOpenCaseEntries(registry, { includeDemo: true }),
        serverSynced: true,
      };
    } catch (err) {
      if (isReviewImmutableError(err)) {
        const freshRegistry = await reloadRegistryFromServer().catch(() => registry);
        return persistCaseRename(caseEntry, { localRegistry: freshRegistry, actor });
      }
      if (isOfflineError(err)) {
        const { upsertClinicianCase } = await import("./clinicianCases.js");
        const cases = upsertClinicianCase(enriched, registry);
        return {
          registry: loadRegistry(),
          cases,
          serverSynced: false,
        };
      }
      throw err;
    } finally {
      unblockReviewDrafting(enriched.id);
    }
  });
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
