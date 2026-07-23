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
    // ignore
  }
}

/** Local-only sign-in until patient auth API ships. */
export function signInPatientLocal({ email, method = "email" }) {
  const session = {
    email: String(email || "").trim(),
    method,
    signedInAt: new Date().toISOString(),
  };
  savePatientSession(session);
  return session;
}
