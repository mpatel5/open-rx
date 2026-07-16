const API_URL = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

async function request(path, options = {}) {
  let response;
  try {
    response = await fetch(`${API_URL}${path}`, options);
  } catch {
    throw new Error(
      "Could not reach the OpenRx API. Is the backend running? (uvicorn backend.api:app)"
    );
  }

  let json = null;
  try {
    json = await response.json();
  } catch {
    // Non-JSON body; fall through to the status-based error below.
  }

  if (!response.ok) {
    const detail = json?.detail || `Request failed with status ${response.status}`;
    throw new Error(detail);
  }

  return json;
}

function postJson(path, body) {
  return request(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function analyzeFile(file) {
  const formData = new FormData();
  formData.append("file", file);
  return request("/api/analyze", { method: "POST", body: formData });
}

export function analyzeManual(intake) {
  return postJson("/api/analyze/manual", intake);
}

export function extractCase(text) {
  return postJson("/api/extract/case", { text });
}

export function verifyNpi(npi) {
  return postJson("/api/npi/verify", { npi });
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

export function askAssistant({ question, context, audience }) {
  return postJson("/api/assistant", { question, context, audience });
}
