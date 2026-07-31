import { patchJson, request, postJson } from "../api.js";

export function fetchClinicianRegistrySnapshot(options = {}) {
  const params = new URLSearchParams();
  if (options.includeDemo === false) params.set("include_demo", "false");
  if (options.includeArchived === false) params.set("include_archived", "false");
  if (options.auditLimit) params.set("audit_limit", String(options.auditLimit));
  const query = params.toString();
  return request(`/api/clinician/registry${query ? `?${query}` : ""}`);
}

export function fetchClinicianPatients(options = {}) {
  const params = new URLSearchParams();
  if (options.includeDemo === false) params.set("include_demo", "false");
  if (options.includeArchived === false) params.set("include_archived", "false");
  const query = params.toString();
  return request(`/api/clinician/patients${query ? `?${query}` : ""}`);
}

export function fetchClinicianPatient(patientId) {
  return request(`/api/clinician/patients/${encodeURIComponent(patientId)}`);
}

export function updateClinicianPatientApi(patientId, payload) {
  const displayName = String(payload.displayName || "").trim();
  const recordVersion = payload.recordVersion;
  return patchJson(`/api/clinician/patients/${encodeURIComponent(patientId)}`, {
    display_name: displayName,
    record_version: recordVersion != null ? Number(recordVersion) : null,
  });
}

export function createClinicianPatient(payload) {
  return postJson("/api/clinician/patients", {
    display_name: payload.displayName,
    environment: payload.environment || "production",
    assigned_clinician: payload.assignedClinician || null,
    demographics: payload.demographics || null,
    date_of_birth: payload.dateOfBirth || null,
    medical_record_number: payload.medicalRecordNumber || null,
    contact: payload.contact || null,
  });
}

export function deleteClinicianPatientApi(patientId, { recordVersion } = {}) {
  const params = recordVersion != null ? `?record_version=${recordVersion}` : "";
  return request(`/api/clinician/patients/${encodeURIComponent(patientId)}${params}`, {
    method: "DELETE",
  });
}

export function archiveClinicianPatientApi(patientId, { reason, recordVersion }) {
  return postJson(`/api/clinician/patients/${encodeURIComponent(patientId)}/archive`, {
    reason,
    record_version: recordVersion ?? null,
  });
}

export function restoreClinicianPatientApi(patientId, { recordVersion } = {}) {
  const params = recordVersion != null ? `?record_version=${recordVersion}` : "";
  return request(`/api/clinician/patients/${encodeURIComponent(patientId)}/restore${params}`, {
    method: "POST",
  });
}

export function mergeClinicianPatientsApi({
  sourcePatientId,
  targetPatientId,
  sourceVersion,
  targetVersion,
}) {
  return postJson("/api/clinician/patients/merge", {
    source_patient_id: sourcePatientId,
    target_patient_id: targetPatientId,
    source_version: sourceVersion ?? null,
    target_version: targetVersion ?? null,
  });
}

export function createClinicianReviewApi(patientId, payload) {
  return postJson(`/api/clinician/patients/${encodeURIComponent(patientId)}/reviews`, {
    status: payload.status || "draft",
    intake_profile: payload.intakeProfile || null,
    workspace: payload.workspace || null,
    intake_step: payload.intakeStep || null,
    report: payload.report || null,
    based_on_review_id: payload.basedOnReviewId || null,
    review_id: payload.reviewId || null,
  });
}

export function completeClinicianReviewApi(reviewId, payload) {
  return postJson(`/api/clinician/reviews/${encodeURIComponent(reviewId)}/complete`, {
    report: payload.report,
    intake_profile: payload.intakeProfile || null,
    workspace: payload.workspace || null,
    record_version: payload.recordVersion ?? null,
  });
}

export function updateClinicianReviewDraftApi(reviewId, payload) {
  return postJson(`/api/clinician/reviews/${encodeURIComponent(reviewId)}/draft`, {
    intake_profile: payload.intakeProfile || null,
    workspace: payload.workspace || null,
    intake_step: payload.intakeStep || null,
    record_version: payload.recordVersion ?? null,
  });
}

export function createFollowUpReviewApi(reviewId) {
  return request(`/api/clinician/reviews/${encodeURIComponent(reviewId)}/follow-up`, {
    method: "POST",
  });
}

export function fetchClinicianAuditEvents({ limit = 50, offset = 0, action = null } = {}) {
  const params = new URLSearchParams({ limit: String(limit), offset: String(offset) });
  if (action) params.set("action", action);
  return request(`/api/clinician/audit-events?${params}`);
}
