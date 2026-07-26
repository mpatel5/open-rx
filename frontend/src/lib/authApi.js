const API_URL = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

let csrfToken = null;

export function getCsrfToken() {
  return csrfToken;
}

function readCookie(name) {
  const prefix = `${name}=`;
  const parts = document.cookie.split(";").map((part) => part.trim());
  const match = parts.find((part) => part.startsWith(prefix));
  return match ? decodeURIComponent(match.slice(prefix.length)) : null;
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
  return json;
}

async function authRequest(path, options = {}) {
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

function postJson(path, body) {
  return authRequest(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export async function loadAuthConfig() {
  const config = await authRequest("/api/auth/oauth-config");
  csrfToken = config.csrf_token || readCookie("openrx_csrf");
  return config;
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
  return postJson("/api/auth/logout", {});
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
