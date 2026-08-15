import { hasReportFindingsData } from "./clinicalMissionControl.js";
import { SPARC_DEMO_CASE_ID } from "./sparcDemoCase.js";

const REGISTRY_KEY = "openrx.clinician_registry";
const LEGACY_CASES_KEY = "openrx.clinician_cases";
const REGISTRY_VERSION = 3;

export const PATIENT_STATUS = {
  ACTIVE: "active",
  INACTIVE: "inactive",
  ARCHIVED: "archived",
  TRANSFERRED: "transferred",
  DECEASED: "deceased",
  MERGED: "merged",
};

export const REVIEW_STATUS = {
  DRAFT: "draft",
  RUNNING_ANALYSIS: "running_analysis",
  NEEDS_REVIEW: "needs_review",
  COMPLETED: "completed",
  ARCHIVED: "archived",
  SUPERSEDED: "superseded",
  FAILED: "failed",
};

export const WORKFLOW_BUCKET = {
  ACTIVE_PATIENTS: "active_patients",
  IN_PROGRESS_REVIEWS: "in_progress_reviews",
  NEEDS_CLINICIAN_REVIEW: "needs_clinician_review",
  RECENTLY_COMPLETED: "recently_completed",
  ARCHIVED_PATIENTS: "archived_patients",
  DEMO_PATIENTS: "demo_patients",
};

export const PATIENT_ENVIRONMENT = {
  PRODUCTION: "production",
  TEST: "test",
  DEMO: "demo",
};

export const REVIEW_STATUS_LABELS = {
  draft: "Draft",
  running_analysis: "Running analysis",
  needs_review: "Awaiting Review",
  completed: "Completed",
  archived: "Archived",
  superseded: "Superseded",
  failed: "Failed",
};

export const PATIENT_STATUS_LABELS = {
  active: "Active",
  inactive: "Inactive",
  archived: "Archived",
  transferred: "Transferred",
  deceased: "Deceased",
  merged: "Merged",
};

export const WORKFLOW_BUCKET_LABELS = {
  active_patients: "Active patients",
  in_progress_reviews: "Draft reviews",
  needs_clinician_review: "Review requested",
  recently_completed: "Completed reviews",
  archived_patients: "Archived patients",
  demo_patients: "Demo patients",
};

const TERMINAL_PATIENT_STATUSES = new Set([
  PATIENT_STATUS.ARCHIVED,
  PATIENT_STATUS.TRANSFERRED,
  PATIENT_STATUS.DECEASED,
  PATIENT_STATUS.MERGED,
]);

function emptyRegistry() {
  return {
    version: REGISTRY_VERSION,
    patients: [],
    reviews: [],
    auditLog: [],
  };
}

function nowIso() {
  return new Date().toISOString();
}

function newId(prefix) {
  return `${prefix}-${Date.now()}-${Math.random().toString(36).slice(2, 8)}`;
}

export function loadRegistry() {
  try {
    const raw = localStorage.getItem(REGISTRY_KEY);
    if (raw) {
      const parsed = JSON.parse(raw);
      return normalizeRegistry(parsed);
    }
  } catch {
    // fall through to migration
  }
  return migrateLegacyStorage();
}

export function saveRegistry(registry) {
  try {
    localStorage.setItem(REGISTRY_KEY, JSON.stringify(registry));
    return registry;
  } catch {
    return registry;
  }
}

function appendAudit(registry, entry) {
  const record = {
    id: newId("audit"),
    timestamp: nowIso(),
    ...entry,
  };
  return {
    ...registry,
    auditLog: [record, ...(registry.auditLog || [])].slice(0, 500),
  };
}

function patientDisplayName(patient, profile = null, report = null) {
  const fromReport = report?.summary?.patient?.name;
  if (fromReport && fromReport !== "Unknown patient") return fromReport;
  if (patient?.displayName) return patient.displayName;
  return "New patient";
}

function environmentForLegacyCase(caseId) {
  if (caseId === SPARC_DEMO_CASE_ID) return PATIENT_ENVIRONMENT.DEMO;
  return PATIENT_ENVIRONMENT.PRODUCTION;
}

export function migrateLegacyStorage() {
  let registry = emptyRegistry();
  try {
    const legacyCases = JSON.parse(localStorage.getItem(LEGACY_CASES_KEY) || "[]");
    for (const legacyCase of legacyCases || []) {
      registry = importLegacyCase(registry, legacyCase);
    }
  } catch {
    // ignore corrupt legacy data
  }
  return saveRegistry(registry);
}

function importLegacyCase(registry, legacyCase) {
  if (!legacyCase?.id) return registry;
  const profile = legacyCase.intakeProfile || legacyCase.report?.intakeProfile || null;
  const report = legacyCase.report || null;
  const patientId = legacyCase.patientId || `patient-${legacyCase.id}`;
  const patient = {
    id: patientId,
    displayName: legacyCase.name || patientDisplayName(null, profile, report),
    status: PATIENT_STATUS.ACTIVE,
    environment: environmentForLegacyCase(legacyCase.id),
    assignedClinician: null,
    createdAt: legacyCase.savedAt || nowIso(),
    updatedAt: legacyCase.savedAt || nowIso(),
    demographics: {
      age: profile?.age ?? report?.summary?.patient?.age ?? null,
      sex: profile?.sex ?? report?.summary?.patient?.sex ?? null,
    },
  };
  const review = {
    id: legacyCase.id,
    patientId,
    version: legacyCase.reviewVersion || 1,
    status: hasReportFindingsData(report) ? REVIEW_STATUS.COMPLETED : REVIEW_STATUS.DRAFT,
    report,
    intakeProfile: profile,
    workspace: null,
    savedAt: legacyCase.savedAt || nowIso(),
    completedAt: legacyCase.savedAt || null,
    readOnly: hasReportFindingsData(report),
    lifecycleNote: hasReportFindingsData(report) ? "Medication review completed" : "Draft intake",
  };
  return {
    ...registry,
    patients: [...registry.patients.filter((item) => item.id !== patientId), patient],
    reviews: [...registry.reviews.filter((item) => item.id !== review.id), review],
  };
}

function normalizePatientStatus(status) {
  const legacyMap = {
    in_progress: PATIENT_STATUS.ACTIVE,
    completed: PATIENT_STATUS.ACTIVE,
  };
  return legacyMap[status] || status || PATIENT_STATUS.ACTIVE;
}

function normalizeRegistry(registry) {
  return {
    ...emptyRegistry(),
    ...registry,
    version: REGISTRY_VERSION,
    patients: (registry.patients || []).map((patient) => ({
      ...patient,
      status: normalizePatientStatus(patient.status),
    })),
    reviews: registry.reviews || [],
    auditLog: registry.auditLog || [],
  };
}

export function getLatestReviewForPatient(reviews, { includeArchived = false } = {}) {
  const filtered = (reviews || []).filter((review) => (
    includeArchived || (review.status !== REVIEW_STATUS.ARCHIVED && review.status !== REVIEW_STATUS.SUPERSEDED)
  ));
  return filtered.sort(
    (a, b) => String(b.completedAt || b.savedAt || b.createdAt).localeCompare(String(a.completedAt || a.savedAt || a.createdAt))
  )[0] || null;
}

export function deriveWorkflowBucket(patient, reviews) {
  if (patient?.environment === PATIENT_ENVIRONMENT.DEMO) {
    return WORKFLOW_BUCKET.DEMO_PATIENTS;
  }
  if (TERMINAL_PATIENT_STATUSES.has(patient?.status) || patient?.archivedAt) {
    return WORKFLOW_BUCKET.ARCHIVED_PATIENTS;
  }

  const latest = getLatestReviewForPatient(reviews);
  if (!latest) {
    return patient?.status === PATIENT_STATUS.ACTIVE
      ? WORKFLOW_BUCKET.ACTIVE_PATIENTS
      : WORKFLOW_BUCKET.ARCHIVED_PATIENTS;
  }

  if (latest.status === REVIEW_STATUS.NEEDS_REVIEW || latest.status === REVIEW_STATUS.FAILED) {
    return WORKFLOW_BUCKET.NEEDS_CLINICIAN_REVIEW;
  }
  if (latest.status === REVIEW_STATUS.DRAFT || latest.status === REVIEW_STATUS.RUNNING_ANALYSIS) {
    return WORKFLOW_BUCKET.IN_PROGRESS_REVIEWS;
  }
  if (latest.status === REVIEW_STATUS.COMPLETED) {
    return WORKFLOW_BUCKET.RECENTLY_COMPLETED;
  }
  return WORKFLOW_BUCKET.ACTIVE_PATIENTS;
}

export function enrichPatientWithWorkflow(patient, reviews) {
  const latestReview = getLatestReviewForPatient(reviews);
  return {
    ...patient,
    latestReview,
    workflowBucket: deriveWorkflowBucket(patient, reviews),
  };
}

export function syncRegistryPatientStatuses(registry) {
  const patients = (registry.patients || []).map((patient) => {
    const reviews = (registry.reviews || []).filter((review) => review.patientId === patient.id);
    return enrichPatientWithWorkflow(patient, reviews);
  });
  return { ...registry, patients };
}

/** @deprecated Use deriveWorkflowBucket — patient status is independent of review status. */
export function derivePatientStatus(patient) {
  return patient?.status || PATIENT_STATUS.ACTIVE;
}

export function dashboardWorkflowCounts(registry, options = {}) {
  const patients = listPatients(registry, {
    includeArchived: true,
    includeDemo: options.includeDemo === true,
    includeTest: options.includeTest !== false,
  }).map((patient) => enrichPatientWithWorkflow(
    patient,
    (registry.reviews || []).filter((review) => review.patientId === patient.id)
  ));
  const counts = {
    active_patients: 0,
    in_progress_reviews: 0,
    needs_clinician_review: 0,
    recently_completed: 0,
    archived_patients: 0,
    demo_patients: 0,
  };
  for (const patient of patients) {
    const bucket = patient.workflowBucket || WORKFLOW_BUCKET.ACTIVE_PATIENTS;
    if (counts[bucket] != null) counts[bucket] += 1;
  }
  return counts;
}

/** @deprecated Use dashboardWorkflowCounts */
export function dashboardPatientCounts(registry, options = {}) {
  const counts = dashboardWorkflowCounts(registry, options);
  return {
    active: counts.active_patients,
    in_progress: counts.in_progress_reviews,
    completed: counts.recently_completed,
    archived: counts.archived_patients,
    demo: counts.demo_patients,
  };
}

export function listPatients(registry, options = {}) {
  const {
    workflowBucket = null,
    includeArchived = false,
    includeDemo = false,
    includeTest = true,
  } = options;
  const synced = syncRegistryPatientStatuses(registry);
  return synced.patients.filter((patient) => {
    if (!includeArchived && TERMINAL_PATIENT_STATUSES.has(patient.status)) return false;
    if (!includeDemo && patient.environment === PATIENT_ENVIRONMENT.DEMO) return false;
    if (!includeTest && patient.environment === PATIENT_ENVIRONMENT.TEST) return false;
    if (workflowBucket && patient.workflowBucket !== workflowBucket) return false;
    return true;
  });
}

export function getPatient(registry, patientId) {
  return (registry.patients || []).find((patient) => patient.id === patientId) || null;
}

export function getReview(registry, reviewId) {
  return (registry.reviews || []).find((review) => review.id === reviewId) || null;
}

export function enrichCaseEntryForPersist(registry, caseEntry) {
  const review = getReview(registry, caseEntry.id);
  const patientId = caseEntry.patientId || review?.patientId || null;
  const patient = patientId ? getPatient(registry, patientId) : null;
  return {
    ...caseEntry,
    patientId,
    recordVersion: caseEntry.recordVersion ?? review?.recordVersion ?? null,
    patientRecordVersion: caseEntry.patientRecordVersion ?? patient?.recordVersion ?? null,
  };
}

export function mergePatientRecord(registry, patientRecord) {
  if (!patientRecord?.id) return registry;
  const existing = getPatient(registry, patientRecord.id);
  const patients = existing
    ? (registry.patients || []).map((patient) => (
      patient.id === patientRecord.id ? { ...patient, ...patientRecord } : patient
    ))
    : [...(registry.patients || []), patientRecord];
  return syncRegistryPatientStatuses({ ...registry, patients });
}

export function mergeRegistryPatientNames(serverRegistry, localRegistry) {
  if (!localRegistry?.patients?.length) return serverRegistry;
  const localById = new Map(
    (localRegistry.patients || []).map((patient) => [patient.id, patient]),
  );
  const patients = (serverRegistry.patients || []).map((patient) => {
    const localPatient = localById.get(patient.id);
    if (!localPatient?.displayName || localPatient.displayName === patient.displayName) {
      return patient;
    }
    const localUpdated = Date.parse(localPatient.updatedAt || 0);
    const serverUpdated = Date.parse(patient.updatedAt || 0);
    if (Number.isFinite(localUpdated) && (!Number.isFinite(serverUpdated) || localUpdated >= serverUpdated)) {
      return { ...patient, displayName: localPatient.displayName };
    }
    return patient;
  });
  return syncRegistryPatientStatuses({ ...serverRegistry, patients });
}

export function renameCompletedCase(registry, {
  reviewId,
  name,
  patientId: patientIdOverride = null,
  actor = "clinician",
}) {
  const review = reviewId ? getReview(registry, reviewId) : null;
  const patientId = review?.patientId || patientIdOverride;
  if (!patientId) return registry;
  const displayName = String(name || "").trim();
  if (!displayName) return registry;

  const existingPatient = getPatient(registry, patientId);
  const profile = review?.intakeProfile || review?.report?.intakeProfile || null;
  const report = review?.report || null;
  const patients = existingPatient
    ? (registry.patients || []).map((patient) => (
      patient.id === patientId
        ? { ...patient, displayName, updatedAt: nowIso() }
        : patient
    ))
    : [
      ...(registry.patients || []),
      {
        id: patientId,
        displayName,
        status: PATIENT_STATUS.ACTIVE,
        environment: PATIENT_ENVIRONMENT.PRODUCTION,
        assignedClinician: null,
        createdAt: review?.savedAt || review?.completedAt || nowIso(),
        updatedAt: nowIso(),
        demographics: {
          age: profile?.age ?? report?.summary?.patient?.age ?? null,
          sex: profile?.sex ?? report?.summary?.patient?.sex ?? null,
        },
      },
    ];

  const next = { ...registry, patients };
  return appendAudit(syncRegistryPatientStatuses(next), {
    action: "patient_renamed",
    patientId,
    reviewId: reviewId || null,
    actor,
    details: { displayName },
  });
}

export function listReviewsForPatient(registry, patientId, { includeArchived = true } = {}) {
  return (registry.reviews || [])
    .filter((review) => review.patientId === patientId && (includeArchived || review.status !== REVIEW_STATUS.ARCHIVED))
    .sort((a, b) => String(b.savedAt).localeCompare(String(a.savedAt)));
}

export function createPatient(registry, {
  displayName,
  intakeProfile = null,
  environment = PATIENT_ENVIRONMENT.PRODUCTION,
  assignedClinician = null,
  actor = "system",
}) {
  const patient = {
    id: newId("patient"),
    displayName: displayName || patientDisplayName(null, intakeProfile) || "Patient",
    status: PATIENT_STATUS.ACTIVE,
    environment,
    assignedClinician,
    createdAt: nowIso(),
    updatedAt: nowIso(),
    demographics: {
      age: intakeProfile?.age ?? null,
      sex: intakeProfile?.sex ?? null,
    },
  };
  let next = {
    ...registry,
    patients: [patient, ...(registry.patients || [])],
  };
  next = appendAudit(next, {
    action: "patient_created",
    patientId: patient.id,
    actor,
    details: { displayName: patient.displayName, environment },
  });
  return { registry: syncRegistryPatientStatuses(next), patient };
}

export function createReview(registry, {
  patientId,
  status = REVIEW_STATUS.DRAFT,
  intakeProfile = null,
  workspace = null,
  intakeStep = null,
  report = null,
  actor = "system",
}) {
  const patientReviews = listReviewsForPatient(registry, patientId, { includeArchived: true });
  const version = patientReviews.length + 1;
  const review = {
    id: newId("review"),
    patientId,
    version,
    status,
    report,
    intakeProfile,
    workspace,
    intakeStep,
    savedAt: nowIso(),
    completedAt: status === REVIEW_STATUS.COMPLETED ? nowIso() : null,
    readOnly: status === REVIEW_STATUS.COMPLETED,
    lifecycleNote: REVIEW_STATUS_LABELS[status] || "Review",
  };
  let next = {
    ...registry,
    reviews: [review, ...(registry.reviews || [])],
    patients: (registry.patients || []).map((patient) => (
      patient.id === patientId
        ? { ...patient, updatedAt: nowIso() }
        : patient
    )),
  };
  next = appendAudit(next, {
    action: "review_created",
    patientId,
    reviewId: review.id,
    actor,
    details: { status, version },
  });
  return { registry: syncRegistryPatientStatuses(next), review };
}

export function saveReviewSnapshot(registry, reviewId, {
  report,
  intakeProfile,
  workspace = null,
  status = REVIEW_STATUS.COMPLETED,
  actor = "system",
}) {
  const existing = getReview(registry, reviewId);
  if (!existing) return registry;
  const review = {
    ...existing,
    report: report || existing.report,
    intakeProfile: intakeProfile || existing.intakeProfile,
    workspace: workspace ?? existing.workspace,
    status,
    savedAt: nowIso(),
    completedAt: status === REVIEW_STATUS.COMPLETED ? nowIso() : existing.completedAt,
    readOnly: status === REVIEW_STATUS.COMPLETED,
    lifecycleNote: status === REVIEW_STATUS.COMPLETED
      ? `Medication review completed · Version ${existing.version}`
      : REVIEW_STATUS_LABELS[status],
  };
  let next = {
    ...registry,
    reviews: (registry.reviews || []).map((item) => (item.id === reviewId ? review : item)),
  };
  next = appendAudit(next, {
    action: status === REVIEW_STATUS.COMPLETED ? "review_completed" : "review_updated",
    patientId: review.patientId,
    reviewId,
    actor,
    details: { status, version: review.version },
  });
  return syncRegistryPatientStatuses(next);
}

export function archivePatient(registry, patientId, { reason, actor = "clinician" }) {
  const patient = getPatient(registry, patientId);
  if (!patient) return registry;
  let next = {
    ...registry,
    patients: (registry.patients || []).map((item) => (
      item.id === patientId
        ? {
          ...item,
          status: PATIENT_STATUS.ARCHIVED,
          archivedAt: nowIso(),
          archiveReason: reason || "Archived by clinician",
          archivedBy: actor,
          updatedAt: nowIso(),
        }
        : item
    )),
  };
  next = appendAudit(next, {
    action: "patient_archived",
    patientId,
    actor,
    reason: reason || "Archived by clinician",
    details: { displayName: patient.displayName },
  });
  return syncRegistryPatientStatuses(next);
}

export function deletePatientRecord(registry, patientId, { actor = "clinician" } = {}) {
  const patient = getPatient(registry, patientId);
  if (!patient || patient.status !== PATIENT_STATUS.ARCHIVED) return registry;
  const next = {
    ...registry,
    patients: (registry.patients || []).filter((item) => item.id !== patientId),
    reviews: (registry.reviews || []).filter((item) => item.patientId !== patientId),
  };
  return appendAudit(next, {
    action: "patient_deleted",
    actor,
    details: { displayName: patient.displayName, deletedPatientId: patientId },
  });
}

export function restorePatient(registry, patientId, { actor = "clinician" }) {
  const patient = getPatient(registry, patientId);
  if (!patient) return registry;
  let next = {
    ...registry,
    patients: (registry.patients || []).map((item) => (
      item.id === patientId
        ? {
          ...item,
          status: PATIENT_STATUS.ACTIVE,
          archivedAt: null,
          archiveReason: null,
          archivedBy: null,
          restoredAt: nowIso(),
          restoredBy: actor,
          updatedAt: nowIso(),
        }
        : item
    )),
  };
  next = appendAudit(next, {
    action: "patient_restored",
    patientId,
    actor,
    details: { displayName: patient.displayName },
  });
  return syncRegistryPatientStatuses(next);
}

export function archiveReview(registry, reviewId, { reason, actor = "clinician" }) {
  const review = getReview(registry, reviewId);
  if (!review) return registry;
  let next = {
    ...registry,
    reviews: (registry.reviews || []).map((item) => (
      item.id === reviewId
        ? {
          ...item,
          status: REVIEW_STATUS.ARCHIVED,
          archivedAt: nowIso(),
          archiveReason: reason || "Archived by clinician",
          readOnly: true,
        }
        : item
    )),
  };
  next = appendAudit(next, {
    action: "review_archived",
    patientId: review.patientId,
    reviewId,
    actor,
    reason,
  });
  return syncRegistryPatientStatuses(next);
}

export function mergePatients(registry, sourcePatientId, targetPatientId, { actor = "clinician" }) {
  const source = getPatient(registry, sourcePatientId);
  const target = getPatient(registry, targetPatientId);
  if (!source || !target || sourcePatientId === targetPatientId) return registry;

  const movedReviews = (registry.reviews || []).map((review) => (
    review.patientId === sourcePatientId
      ? { ...review, patientId: targetPatientId, mergedFromPatientId: sourcePatientId }
      : review
  ));

  let next = {
    ...registry,
    reviews: movedReviews,
    patients: (registry.patients || []).map((patient) => {
      if (patient.id === sourcePatientId) {
        return {
          ...patient,
          status: PATIENT_STATUS.MERGED,
          mergedIntoPatientId: targetPatientId,
          archivedAt: nowIso(),
          archiveReason: `Merged into ${target.displayName}`,
          archivedBy: actor,
          updatedAt: nowIso(),
        };
      }
      if (patient.id === targetPatientId) {
        return { ...patient, updatedAt: nowIso() };
      }
      return patient;
    }),
  };
  next = appendAudit(next, {
    action: "patients_merged",
    patientId: targetPatientId,
    actor,
    details: {
      sourcePatientId,
      sourceName: source.displayName,
      targetName: target.displayName,
    },
  });
  return syncRegistryPatientStatuses(next);
}

export function createFollowUpReview(registry, sourceReviewId, { actor = "clinician", intakeProfile = null, workspace = null } = {}) {
  const source = getReview(registry, sourceReviewId);
  if (!source || source.status !== REVIEW_STATUS.COMPLETED) {
    return { registry, review: null };
  }
  const profile = intakeProfile || source.intakeProfile || source.report?.intakeProfile || null;
  const { registry: next, review } = createReview(registry, {
    patientId: source.patientId,
    status: REVIEW_STATUS.DRAFT,
    intakeProfile: profile,
    workspace,
    actor,
  });
  const linkedReview = {
    ...review,
    basedOnReviewId: sourceReviewId,
    lifecycleNote: `Follow-up review · Version ${review.version} · derived from v${source.version}`,
  };
  const withLink = {
    ...next,
    reviews: next.reviews.map((item) => (item.id === review.id ? linkedReview : item)),
  };
  const audited = appendAudit(withLink, {
    action: "review_follow_up_created",
    patientId: source.patientId,
    reviewId: review.id,
    actor,
    details: { basedOnReviewId: sourceReviewId, version: review.version },
  });
  return { registry: syncRegistryPatientStatuses(audited), review: linkedReview };
}

export function buildCaseEntryFromReview(registry, reviewId) {
  const review = getReview(registry, reviewId);
  if (!review) return null;
  const patient = getPatient(registry, review.patientId);
  const profile = review.intakeProfile || review.report?.intakeProfile || null;
  const report = review.report || null;
  return {
    id: review.id,
    patientId: review.patientId,
    reviewId: review.id,
    reviewVersion: review.version,
    reviewStatus: review.status,
    savedAt: review.completedAt || review.savedAt,
    name: patient?.displayName || patientDisplayName(patient, profile, report),
    medCount: report?.summary?.medication_count ?? profile?.medications?.length ?? null,
    risk: report?.summary?.risk?.display || null,
    report: profile ? { ...report, intakeProfile: profile } : report,
    intakeProfile: profile,
    patientRecord: patient,
    reviewRecord: review,
  };
}

export function listOpenCaseEntries(registry, options = {}) {
  return listSavedReviewEntries(registry, {
    ...options,
    requireFindingsData: true,
  });
}

export function listSavedReviewEntries(registry, options = {}) {
  const {
    requireFindingsData = false,
    includeDemo = true,
    includeTest = true,
  } = options;
  const repaired = repairRegistryPatientLinks(registry);
  const patients = listPatients(repaired, {
    includeArchived: false,
    includeDemo,
    includeTest,
  });
  const patientIds = new Set(patients.map((patient) => patient.id));

  return (repaired.reviews || [])
    .filter((review) => (
      review.patientId
      && patientIds.has(review.patientId)
      && review.status === REVIEW_STATUS.COMPLETED
      && review.report
      && (!requireFindingsData || hasReportFindingsData(review.report))
    ))
    .sort((a, b) => String(b.completedAt || b.savedAt).localeCompare(String(a.completedAt || a.savedAt)))
    .map((review) => buildCaseEntryFromReview(repaired, review.id))
    .filter(Boolean);
}

export function repairRegistryPatientLinks(registry) {
  const patients = [...(registry.patients || [])];
  const patientIds = new Set(patients.map((patient) => patient.id));
  let changed = false;

  for (const review of registry.reviews || []) {
    if (!review.patientId || patientIds.has(review.patientId)) continue;
    const profile = review.intakeProfile || review.report?.intakeProfile || null;
    const report = review.report || null;
    patients.push({
      id: review.patientId,
      displayName: patientDisplayName(null, profile, report),
      status: PATIENT_STATUS.ACTIVE,
      environment: PATIENT_ENVIRONMENT.PRODUCTION,
      createdAt: review.savedAt || nowIso(),
      updatedAt: review.completedAt || review.savedAt || nowIso(),
    });
    patientIds.add(review.patientId);
    changed = true;
  }

  if (!changed) return registry;
  return syncRegistryPatientStatuses({ ...registry, patients });
}

export function upsertCompletedReview(registry, caseLikeEntry, { actor = "clinician" } = {}) {
  const reviewId = caseLikeEntry.id;
  const existingReview = getReview(registry, reviewId);
  if (existingReview) {
    let next = saveReviewSnapshot(registry, reviewId, {
      report: caseLikeEntry.report,
      intakeProfile: caseLikeEntry.intakeProfile,
      status: REVIEW_STATUS.COMPLETED,
      actor,
    });
    if (caseLikeEntry.name && existingReview.patientId) {
      const nextName = String(caseLikeEntry.name || "").trim();
      const reportPatientName = String(
        caseLikeEntry.report?.summary?.patient?.name || ""
      ).trim();
      const meds = (caseLikeEntry.intakeProfile?.medications
        || caseLikeEntry.report?.intakeProfile?.medications
        || [])
        .map((item) => (typeof item === "string" ? item : item?.name))
        .filter(Boolean);
      const medPreview = meds.length
        ? (meds.length > 2
          ? `${meds.slice(0, 2).join(", ")} +${meds.length - 2}`
          : meds.slice(0, 2).join(", "))
        : "";
      const isMedicationAutoLabel = Boolean(
        nextName
        && medPreview
        && nextName === medPreview
        && (!reportPatientName || reportPatientName === "Unknown patient")
      );
      // Completing analysis must not rename "New patient" / custom names to a med label.
      if (nextName && !isMedicationAutoLabel) {
        next = renameCompletedCase(next, {
          reviewId,
          name: nextName,
          patientId: existingReview.patientId,
          actor,
        });
      } else {
        next = syncRegistryPatientStatuses(next);
      }
    } else {
      next = syncRegistryPatientStatuses(next);
    }
    return next;
  }

  const profile = caseLikeEntry.intakeProfile || caseLikeEntry.report?.intakeProfile || null;
  const report = caseLikeEntry.report || null;
  const displayName = caseLikeEntry.name || patientDisplayName(null, profile, report);
  const environment = caseLikeEntry.id === SPARC_DEMO_CASE_ID
    ? PATIENT_ENVIRONMENT.DEMO
    : PATIENT_ENVIRONMENT.PRODUCTION;

  let patientId = caseLikeEntry.patientId;
  let next = registry;
  if (!patientId || !getPatient(next, patientId)) {
    const created = createPatient(next, {
      displayName,
      intakeProfile: profile,
      environment,
      actor,
    });
    next = created.registry;
    patientId = created.patient.id;
  }

  const review = {
    id: reviewId,
    patientId,
    version: listReviewsForPatient(next, patientId, { includeArchived: true }).length + 1,
    status: REVIEW_STATUS.COMPLETED,
    report,
    intakeProfile: profile,
    workspace: null,
    savedAt: caseLikeEntry.savedAt || nowIso(),
    completedAt: caseLikeEntry.savedAt || nowIso(),
    readOnly: true,
    lifecycleNote: `Medication review completed · Version ${listReviewsForPatient(next, patientId).length + 1}`,
  };

  next = {
    ...next,
    reviews: [review, ...(next.reviews || []).filter((item) => item.id !== review.id)],
  };
  next = appendAudit(next, {
    action: "review_completed",
    patientId,
    reviewId,
    actor,
    details: { version: review.version },
  });
  return syncRegistryPatientStatuses(next);
}

export function importDemoPatient(registry, demoCaseEntry, { actor = "system" } = {}) {
  const existingPatient = (registry.patients || []).find(
    (patient) => patient.environment === PATIENT_ENVIRONMENT.DEMO
      && patient.displayName?.includes("John Smith")
  );
  if (existingPatient) {
    const existingReview = (registry.reviews || []).find(
      (review) => review.id === demoCaseEntry.id || review.patientId === existingPatient.id
    );
    if (existingReview) return registry;
  }
  return upsertCompletedReview(registry, {
    ...demoCaseEntry,
    patientId: existingPatient?.id,
  }, { actor });
}

export function updateReviewDraft(registry, reviewId, {
  intakeProfile,
  workspace,
  intakeStep,
  actor = "clinician",
}) {
  const existing = getReview(registry, reviewId);
  if (!existing) return registry;
  const review = {
    ...existing,
    intakeProfile: intakeProfile ?? existing.intakeProfile,
    workspace: workspace ?? existing.workspace,
    intakeStep: intakeStep ?? existing.intakeStep,
    status: REVIEW_STATUS.DRAFT,
    savedAt: nowIso(),
    readOnly: false,
    lifecycleNote: intakeStep ? `Step: ${intakeStep}` : existing.lifecycleNote,
  };
  let next = {
    ...registry,
    reviews: (registry.reviews || []).map((item) => (item.id === reviewId ? review : item)),
  };
  next = appendAudit(next, {
    action: "review_draft_updated",
    patientId: review.patientId,
    reviewId,
    actor,
    details: { intakeStep: review.intakeStep },
  });
  return syncRegistryPatientStatuses(next);
}

export function sortAuditLog(registry) {
  return [...(registry.auditLog || [])].sort(
    (a, b) => String(b.timestamp).localeCompare(String(a.timestamp))
  );
}
