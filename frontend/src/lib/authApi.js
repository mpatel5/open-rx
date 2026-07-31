const API_URL = import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? "" : "http://127.0.0.1:8000");

let csrfToken = null;
let authConfigPromise = null;

export function getCsrfToken() {
  return csrfToken;
}

function readCookie(name) {
  const prefix = `${name}=`;
  const parts = document.cookie.split(";").map((part) => part.trim());
  const match = parts.find((part) => part.startsWith(prefix));
  return match ? decodeURIComponent(match.slice(prefix.length)) : null;
}

function syncCsrfToken(token) {
  if (token) {
    csrfToken = token;
  }
}

function captureCsrfFromPayload(json) {
  syncCsrfToken(json?.csrf_token);
}

async function parseResponse(response) {
  let json = null;
  try {
    json = await response.json();
  } catch {
    // Non-JSON body.
  }
  if (!response.ok) {
    const detail = json?.detail || `Request failed with status ${response.status}`;
    throw new Error(detail);
  }
  captureCsrfFromPayload(json);
  return json;
}

export async function loadAuthConfig() {
  if (authConfigPromise) {
    return authConfigPromise;
  }

  authConfigPromise = authRequest("/api/auth/oauth-config")
    .then((config) => {
      syncCsrfToken(config.csrf_token);
      return config;
    })
    .finally(() => {
      authConfigPromise = null;
    });

  return authConfigPromise;
}

export async function ensureCsrfToken() {
  await loadAuthConfig();
  return csrfToken;
}

async function sendAuthRequest(path, options = {}) {
  const headers = {
    ...(options.headers || {}),
  };
  const token = csrfToken || readCookie("openrx_csrf");
  if (token) {
    headers["X-CSRF-Token"] = token;
  }

  let response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...options,
      headers,
      credentials: "include",
    });
  } catch {
    throw new Error(
      "Could not reach the OpenRx API. Is the backend running? (uvicorn backend.api:app)",
    );
  }

  return parseResponse(response);
}

export async function authRequest(path, options = {}) {
  const method = (options.method || "GET").toUpperCase();
  const isMutation = method !== "GET" && method !== "HEAD";

  if (isMutation) {
    await ensureCsrfToken();
  }

  try {
    return await sendAuthRequest(path, options);
  } catch (err) {
    if (isMutation && err.message === "CSRF validation failed.") {
      csrfToken = null;
      await loadAuthConfig();
      return sendAuthRequest(path, options);
    }
    throw err;
  }
}

function postJson(path, body) {
  return authRequest(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export function platformMe() {
  return authRequest("/api/auth/me");
}

export function platformLogin({ email, password }) {
  return postJson("/api/auth/login", { email, password });
}

export function platformOAuthLogin({ provider, idToken, name }) {
  return postJson("/api/auth/oauth", {
    provider,
    id_token: idToken,
    name: name || null,
  });
}

export function platformDevOAuthLogin(provider) {
  return postJson("/api/auth/oauth/dev", { provider });
}

export function platformLogout() {
  return postJson("/api/auth/logout", {}).then((payload) => {
    csrfToken = null;
    return payload;
  });
}

export function platformForgotPassword({ email }) {
  return postJson("/api/auth/forgot-password", { email });
}

export function platformResetPassword({ token, password }) {
  return postJson("/api/auth/reset-password", { token, password });
}

export function platformVerifyEmail(token) {
  const params = new URLSearchParams({ token });
  return authRequest(`/api/auth/verify-email?${params.toString()}`);
}

export function platformDevInfo() {
  return authRequest("/api/auth/dev-info");
}

export function sanitizeReturnTo(value) {
  if (!value || typeof value !== "string") return null;
  const trimmed = value.trim();
  if (!trimmed.startsWith("/") || trimmed.startsWith("//")) return null;
  if (trimmed.includes("://")) return null;
  return trimmed;
}
