const API_URL = import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? "" : "http://127.0.0.1:8000");
const AUTH_TOKEN_KEY = "openrx.clinician_auth_token";
const PATIENT_AUTH_TOKEN_KEY = "openrx.patient_auth_token";

export function getClinicianAuthToken() {
  try {
    return localStorage.getItem(AUTH_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setClinicianAuthToken(token) {
  try {
    if (token) localStorage.setItem(AUTH_TOKEN_KEY, token);
    else localStorage.removeItem(AUTH_TOKEN_KEY);
  } catch {
    // ignore quota
  }
}

export function getPatientAuthToken() {
  try {
    return localStorage.getItem(PATIENT_AUTH_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setPatientAuthToken(token) {
  try {
    if (token) localStorage.setItem(PATIENT_AUTH_TOKEN_KEY, token);
    else localStorage.removeItem(PATIENT_AUTH_TOKEN_KEY);
  } catch {
    // ignore quota
  }
}

export async function request(path, options = {}) {
  const { timeoutMs = 0, ...fetchOptions } = options;
  const headers = { ...(options.headers || {}) };
  const clinicianToken = getClinicianAuthToken();
  const patientToken = getPatientAuthToken();
  if (!headers.Authorization) {
    if (path.startsWith("/api/patient/") && patientToken) {
      headers.Authorization = `Bearer ${patientToken}`;
    } else if (path.startsWith("/api/clinician/") && clinicianToken) {
      headers.Authorization = `Bearer ${clinicianToken}`;
    } else if (clinicianToken) {
      headers.Authorization = `Bearer ${clinicianToken}`;
    } else if (patientToken) {
      headers.Authorization = `Bearer ${patientToken}`;
    }
  }

  const timeoutController = timeoutMs > 0 && !fetchOptions.signal
    ? new AbortController()
    : null;
  const timeoutId = timeoutController
    ? window.setTimeout(() => timeoutController.abort(), timeoutMs)
    : null;

  let response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...fetchOptions,
      headers,
      credentials: path.startsWith("/api/knowledge/") ? "include" : options.credentials,
      signal: fetchOptions.signal || timeoutController?.signal,
    });
  } catch {
    if (timeoutController?.signal.aborted) {
      throw new Error(
        "The medication review is taking longer than expected. Your answers are still here — please try again."
      );
    }
    throw new Error(
      "Could not reach the OpenRx API. Is the backend running? (uvicorn backend.api:app)"
    );
  } finally {
    if (timeoutId !== null) window.clearTimeout(timeoutId);
  }

  let json = null;
  try {
    json = await response.json();
  } catch {
    // Non-JSON body; fall through to the status-based error below.
  }

  if (!response.ok) {
    const detail = json?.detail || `Request failed with status ${response.status}`;
    let message = typeof detail === "string" ? detail : JSON.stringify(detail);
    if (response.status === 502 || response.status === 503 || response.status === 504) {
      message = "Could not reach the OpenRx API. Is the backend running on port 8000?";
    } else if (detail === "instrument_unavailable") {
      message = "This screening is unavailable in the active knowledge snapshot.";
    }
    const error = new Error(message);
    error.status = response.status;
    error.detail = detail;
    throw error;
  }

  return json;
}

export function postJson(path, body) {
  return request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function patchJson(path, body) {
  return request(path, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function fetchKnowledgeDashboard() {
  return request("/api/knowledge/dashboard");
}

export function fetchKnowledgeRegistry() {
  return request("/api/knowledge/registry");
}

export function fetchKnowledgeSnapshots() {
  return request("/api/knowledge/snapshots");
}

export function activateKnowledgeSnapshot(snapshotId) {
  return postJson("/api/knowledge/snapshots/activate", { snapshot_id: snapshotId });
}

export function rollbackKnowledgeSnapshot() {
  return request("/api/knowledge/snapshots/rollback", { method: "POST" });
}

export function fetchKnowledgeCandidates() {
  return request("/api/knowledge/candidates");
}

export function fetchKnowledgeCandidateDetail(guidelineId, candidateId) {
  return request(`/api/knowledge/candidates/${encodeURIComponent(guidelineId)}/${encodeURIComponent(candidateId)}`);
}

export function reviewKnowledgeCandidate(guidelineId, candidateId, disposition) {
  return postJson(
    `/api/knowledge/candidates/${encodeURIComponent(guidelineId)}/${encodeURIComponent(candidateId)}/review`,
    { disposition },
  );
}

export function promoteKnowledgeCandidates(payload) {
  return postJson("/api/knowledge/promote", payload);
}

export function fetchKnowledgeProvenance(criterionId) {
  return request(`/api/knowledge/provenance/${encodeURIComponent(criterionId)}`);
}

export function analyzeFile(file) {
  const formData = new FormData();
  formData.append("file", file);
  return request("/api/analyze", { method: "POST", body: formData });
}

export function extractMedicationsFile(file) {
  const formData = new FormData();
  formData.append("file", file);
  return request("/api/extract/medications-file", { method: "POST", body: formData });
}

export function analyzeManual(intake) {
  return request("/api/analyze/manual", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(intake),
    timeoutMs: 600_000,
  });
}

export function extractCase(text) {
  return postJson("/api/extract/case", { text });
}

export function disambiguateMedication(name, maxCandidates = 5) {
  return postJson("/api/rxnorm/disambiguate", { name, max_candidates: maxCandidates });
}

/** Regimen-level allergy questionnaire chips from DailyMed labels only. */
export function fetchAllergyOptions(medications) {
  return postJson("/api/intake/allergy-options", { medications: medications || [] });
}

/** RxNorm autocomplete for Other allergy — prefer ingredient/brand concepts. */
export function autocompleteAllergyAllergens(query, limit = 8) {
  const params = new URLSearchParams({
    q: query || "",
    limit: String(limit),
  });
  return request(`/api/rxnorm/allergy-autocomplete?${params.toString()}`);
}

export function autocompleteMedications(query, limit = 600) {
  const params = new URLSearchParams({
    q: query || "",
    limit: String(limit),
  });
  return request(`/api/medications/autocomplete?${params.toString()}`);
}

export function fetchSideEffectSymptoms(medication) {
  const params = new URLSearchParams({
    medication: medication || "",
  });
  return request(`/api/medication/side-effect-symptoms?${params.toString()}`);
}

export function fetchCostplusOptions(query, { strength, form } = {}) {
  const params = new URLSearchParams({ q: query || "" });
  if (strength) params.set("strength", strength);
  if (form) params.set("form", form);
  return request(`/api/costplus/options?${params}`);
}

/** DailyMed-driven adaptive interview branches (labs + follow-ups). */
export function evaluateAdaptiveIntake(snapshot) {
  return postJson("/api/intake/adaptive", snapshot);
}

export function verifyNpi(npi) {
  return postJson("/api/npi/verify", { npi });
}

export function clinicianDevInfo() {
  return request("/api/clinician/auth/dev-info");
}

export function patientOAuthConfig() {
  return request("/api/patient/auth/oauth-config");
}

export function patientOAuthLogin({ provider, idToken, name }) {
  return postJson("/api/patient/auth/oauth", {
    provider,
    id_token: idToken,
    name: name || null,
  });
}

export function patientDevOAuthLogin(provider) {
  return postJson("/api/patient/auth/oauth/dev", { provider });
}

export function patientEmailRegister({ email, password, name }) {
  return postJson("/api/patient/auth/register", {
    email,
    password,
    name: name || null,
  });
}

export function patientEmailLogin({ email, password }) {
  return postJson("/api/patient/auth/login", { email, password });
}

export function patientMe() {
  return request("/api/patient/auth/me");
}

export function patientLogout() {
  return request("/api/patient/auth/logout", { method: "POST" });
}

export function listPatientReviews() {
  return request("/api/patient/reviews");
}

export function upsertPatientReview(reviewId, entry) {
  return request(`/api/patient/reviews/${encodeURIComponent(reviewId)}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ entry }),
  });
}

export function deletePatientReview(reviewId) {
  return request(`/api/patient/reviews/${encodeURIComponent(reviewId)}`, {
    method: "DELETE",
  });
}

function bearerHeaders(token) {
  return token ? { Authorization: `Bearer ${token}` } : {};
}

export function listPatientClinicians(query = "", patientToken = null) {
  const params = new URLSearchParams();
  if (String(query || "").trim()) params.set("q", String(query).trim());
  const suffix = params.toString() ? `?${params.toString()}` : "";
  return request(`/api/patient/clinicians${suffix}`, {
    headers: bearerHeaders(patientToken),
  });
}

export function submitPatientReviewToClinician(reviewId, clinicianId, consent, patientToken = null) {
  return request(`/api/patient/reviews/${encodeURIComponent(reviewId)}/submissions`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...bearerHeaders(patientToken),
    },
    body: JSON.stringify({
      clinician_id: Number(clinicianId),
      consent: Boolean(consent),
    }),
  });
}

export function listPatientSubmissions(patientToken = null) {
  return request("/api/patient/submissions", {
    headers: bearerHeaders(patientToken),
  });
}

export function fetchPatientSubmissionMessages(submissionId, patientToken = null) {
  return request(`/api/patient/submissions/${encodeURIComponent(submissionId)}/messages`, {
    headers: bearerHeaders(patientToken),
  });
}

export function sendPatientSubmissionMessage(submissionId, body, patientToken = null) {
  return request(`/api/patient/submissions/${encodeURIComponent(submissionId)}/messages`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...bearerHeaders(patientToken),
    },
    body: JSON.stringify({ body }),
  });
}

export function listPatientSubmissionMessages(submissionId) {
  return request(`/api/patient/submissions/${encodeURIComponent(submissionId)}/messages`);
}

export function postPatientSubmissionMessage(submissionId, body) {
  return postJson(`/api/patient/submissions/${encodeURIComponent(submissionId)}/messages`, {
    body,
  });
}

export function fetchClinicianSubmissionInbox() {
  return request("/api/clinician/inbox");
}

export function deleteClinicianInboxSubmission(submissionId) {
  return request(`/api/clinician/inbox/${encodeURIComponent(submissionId)}`, {
    method: "DELETE",
  });
}

export function fetchClinicianSubmission(submissionId) {
  return request(`/api/clinician/inbox/${encodeURIComponent(submissionId)}`);
}

export function markClinicianSubmissionViewed(submissionId) {
  return request(`/api/clinician/inbox/${encodeURIComponent(submissionId)}/view`, {
    method: "POST",
  });
}

export function decideClinicianSubmission(submissionId, action, note = null) {
  return postJson(`/api/clinician/inbox/${encodeURIComponent(submissionId)}/decision`, {
    action,
    note,
  });
}

export function completeClinicianSubmission(submissionId, note) {
  return postJson(`/api/clinician/inbox/${encodeURIComponent(submissionId)}/complete`, { note });
}

async function downloadAuthorizedPdf(path, fallbackName) {
  const headers = {};
  const clinicianToken = getClinicianAuthToken();
  const patientToken = getPatientAuthToken();
  if (path.startsWith("/api/patient/") && patientToken) {
    headers.Authorization = `Bearer ${patientToken}`;
  } else if (path.startsWith("/api/clinician/") && clinicianToken) {
    headers.Authorization = `Bearer ${clinicianToken}`;
  } else if (clinicianToken) {
    headers.Authorization = `Bearer ${clinicianToken}`;
  } else if (patientToken) {
    headers.Authorization = `Bearer ${patientToken}`;
  }

  const response = await fetch(`${API_URL}${path}`, { headers });
  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`;
    try {
      const json = await response.json();
      if (json?.detail) detail = typeof json.detail === "string" ? json.detail : JSON.stringify(json.detail);
    } catch {
      // non-JSON error body
    }
    throw new Error(detail);
  }
  const blob = await response.blob();
  const disposition = response.headers.get("content-disposition") || "";
  const match = /filename="?([^"]+)"?/i.exec(disposition);
  const filename = match?.[1] || fallbackName;
  const url = URL.createObjectURL(blob);
  try {
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = filename;
    anchor.rel = "noopener";
    document.body.appendChild(anchor);
    anchor.click();
    anchor.remove();
  } finally {
    URL.revokeObjectURL(url);
  }
  return { ok: true, filename };
}

export function downloadPatientCompletionPdf(submissionId) {
  return downloadAuthorizedPdf(
    `/api/patient/submissions/${encodeURIComponent(submissionId)}/completion-pdf`,
    `openrx-clinician-note-${submissionId}.pdf`,
  );
}

export function downloadClinicianCompletionPdf(submissionId) {
  return downloadAuthorizedPdf(
    `/api/clinician/inbox/${encodeURIComponent(submissionId)}/completion-pdf`,
    `openrx-clinician-note-${submissionId}.pdf`,
  );
}

export function fetchClinicianSubmissionMessages(submissionId) {
  return request(`/api/clinician/inbox/${encodeURIComponent(submissionId)}/messages`);
}

export function sendClinicianSubmissionMessage(submissionId, body) {
  return postJson(`/api/clinician/inbox/${encodeURIComponent(submissionId)}/messages`, { body });
}

export function clinicianRegister({ email, password, npi }) {
  return postJson("/api/clinician/auth/register", { email, password, npi });
}

export function clinicianVerifyEmail(token) {
  const params = new URLSearchParams({ token });
  return request(`/api/clinician/auth/verify-email?${params.toString()}`);
}

export function clinicianLogin({ email, password }) {
  return postJson("/api/clinician/auth/login", { email, password });
}

export function clinicianMe() {
  return request("/api/clinician/auth/me");
}

export function clinicianLogout() {
  return request("/api/clinician/auth/logout", { method: "POST" });
}

export function clinicianForgotPassword({ email, npi }) {
  return postJson("/api/clinician/auth/forgot-password", { email, npi });
}

export function clinicianResetPassword({ token, password }) {
  return postJson("/api/clinician/auth/reset-password", { token, password });
}

export function fetchDemoCases() {
  return request("/api/demo-cases");
}

export function analyzeDemo(caseId) {
  return request(`/api/analyze/demo/${caseId}`, { method: "POST" });
}

export function draftNote({ result, noteType, selectedMedications, polish, draft }) {
  return postJson("/api/note", {
    result,
    note_type: noteType,
    selected_medications: selectedMedications,
    polish: Boolean(polish),
    draft: draft || null,
  });
}

/** Shared SSE reader for polish / assistant streams. */
async function readSseStream(response, { onDelta, onDone } = {}) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let full = "";
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split("\n\n");
    buffer = parts.pop() || "";
    for (const part of parts) {
      const line = part.split("\n").find((l) => l.startsWith("data: "));
      if (!line) continue;
      const payload = JSON.parse(line.slice(6));
      if (payload.error) throw new Error(payload.error);
      if (payload.delta) {
        full += payload.delta;
        onDelta?.(payload.delta, full);
      }
      if (payload.done) {
        onDone?.(payload);
      }
    }
  }
  return full;
}

async function postSse(path, body, { onDelta, onDone, signal } = {}) {
  let response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal,
    });
  } catch {
    throw new Error(
      "Could not reach the OpenRx API. Is the backend running? (uvicorn backend.api:app)"
    );
  }
  if (!response.ok) {
    let detail = `Request failed with status ${response.status}`;
    try {
      const json = await response.json();
      detail = json?.detail || detail;
    } catch {
      // ignore
    }
    throw new Error(detail);
  }
  return readSseStream(response, { onDelta, onDone });
}

/** Stream AI polish deltas over a deterministic draft (SSE). */
export async function streamPolishNote(draft, { onDelta, signal } = {}) {
  return postSse("/api/note/polish/stream", { draft }, { onDelta, signal });
}

export function askAssistant({ question, context, audience }) {
  return postJson("/api/assistant", { question, context, audience });
}

/** Stream assistant answer grounded only in review context. */
export async function streamAssistant({ question, context, audience }, { onDelta, onDone, signal } = {}) {
  return postSse(
    "/api/assistant/stream",
    { question, context, audience },
    { onDelta, onDone, signal }
  );
}

/** Stream a question-driven single-medication answer (not a full review). */
export async function streamMedicationQuestion(
  { medication, question, facts, questionId },
  { onDelta, onDone, signal } = {}
) {
  return postSse(
    "/api/medication/question/stream",
    {
      medication,
      question,
      facts: facts || {},
      question_id: questionId || null,
    },
    { onDelta, onDone, signal }
  );
}

function screeningHeaders(ownerToken) {
  return ownerToken ? { "Screening-Session-Token": ownerToken } : {};
}

export function getScreeningAvailability(instrumentId) {
  return request(`/api/screening/instruments/${encodeURIComponent(instrumentId)}/availability`);
}

export function getScreeningSession({ sessionId, ownerToken }) {
  return request(`/api/screening/sessions/${encodeURIComponent(sessionId)}`, {
    headers: screeningHeaders(ownerToken),
  });
}

export function startScreeningSession({
  instrumentId,
  guestSessionId,
  clinicianReviewId,
  consentOrAcknowledgment = false,
  demographicSex = null,
  patientFacts = null,
}) {
  return postJson("/api/screening/sessions", {
    instrument_id: instrumentId,
    guest_session_id: guestSessionId || null,
    clinician_review_id: clinicianReviewId || null,
    consent_or_acknowledgment: consentOrAcknowledgment,
    demographic_sex: demographicSex || null,
    patient_facts: patientFacts || null,
  });
}

export function declineScreeningOffer({
  instrumentId,
  guestSessionId,
  clinicianReviewId,
}) {
  return postJson("/api/screening/offers/decline", {
    instrument_id: instrumentId,
    guest_session_id: guestSessionId || null,
    clinician_review_id: clinicianReviewId || null,
  });
}

export function clinicianOfferScreening({
  instrumentId,
  offerKind = "initial_offer",
  guestSessionId,
  clinicianReviewId,
  patientId,
  actorId,
  actorDisplayName,
}) {
  return postJson("/api/screening/offers/clinician", {
    instrument_id: instrumentId,
    offer_kind: offerKind,
    guest_session_id: guestSessionId || null,
    clinician_review_id: clinicianReviewId || null,
    patient_id: patientId || null,
    actor_id: actorId || null,
    actor_display_name: actorDisplayName || null,
    actor_role: "clinician",
  });
}

export function submitScreeningResponse({ sessionId, ownerToken, questionId, response }) {
  return request(`/api/screening/sessions/${encodeURIComponent(sessionId)}/responses`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...screeningHeaders(ownerToken),
    },
    body: JSON.stringify({ question_id: questionId, response }),
  });
}

export function completeScreeningSession({ sessionId, ownerToken, finalConfirmation = true }) {
  return request(`/api/screening/sessions/${encodeURIComponent(sessionId)}/complete`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...screeningHeaders(ownerToken),
    },
    body: JSON.stringify({ final_confirmation: finalConfirmation }),
  });
}

export function declineScreeningSession({ sessionId, ownerToken }) {
  return request(`/api/screening/sessions/${encodeURIComponent(sessionId)}/decline`, {
    method: "POST",
    headers: screeningHeaders(ownerToken),
  });
}
