const PATIENT_SESSION_KEY = "openrx.patient_session";

export function loadPatientSession() {
  try {
    return JSON.parse(localStorage.getItem(PATIENT_SESSION_KEY)) || null;
  } catch {
    return null;
  }
}

export function savePatientSession(session) {
  try {
    localStorage.setItem(PATIENT_SESSION_KEY, JSON.stringify(session));
  } catch {
    // ignore quota
  }
}

export function clearPatientSession() {
  try {
    localStorage.removeItem(PATIENT_SESSION_KEY);
  } catch {
    // ignore quota
  }
}

export function buildPatientSessionFromAuth(result) {
  return {
    email: result?.patient?.email || "",
    name: result?.patient?.name || null,
    method: result?.method || "email",
    sessionToken: result?.session_token || null,
    signedInAt: new Date().toISOString(),
  };
}

/** Local-only email sign-in until patient email auth API ships. */
export function signInPatientLocal({ email, method = "email" }) {
  const session = {
    email: String(email || "").trim(),
    method,
    sessionToken: null,
    signedInAt: new Date().toISOString(),
  };
  savePatientSession(session);
  return session;
}
