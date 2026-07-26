# Knowledge Management Authentication

**Status:** KM-AUTH-1 (authentication foundation)  
**API prefix:** `/api/auth/*`  
**Sign-in route:** `/sign-in`

Unified OpenRx authentication for the Knowledge Management application and future platform workspaces. Patient and clinician legacy bearer-token flows remain available during migration.

## Session model

Authentication uses **server-managed HTTP-only cookies**, not browser storage.

| Cookie | Purpose | JavaScript access |
|--------|---------|-------------------|
| `openrx_session` | Opaque session identifier | No (`HttpOnly`) |
| `openrx_csrf` | CSRF double-submit token | Yes (required for mutations) |

All authenticated API requests from the browser must use `credentials: "include"`. Mutating requests (`POST`, etc.) must include the `X-CSRF-Token` header matching the `openrx_csrf` cookie.

Session tokens are **never** returned in JSON response bodies.

## Sign-in methods

| Method | Endpoint | Notes |
|--------|----------|-------|
| Google | `POST /api/auth/oauth` | Verified `id_token` from Google Identity Services |
| Microsoft | `POST /api/auth/oauth` | Verified `id_token` from Microsoft Entra ID |
| Email/password | `POST /api/auth/login` | Requires verified email |
| Dev OAuth | `POST /api/auth/oauth/dev` | Local development only |

Public self-registration for privileged Knowledge Management roles is **not** enabled. Account creation for KM users will be handled by bootstrap (KM-AUTH-3) and invitation (KM-AUTH-4) checkpoints.

## Environment variables

| Variable | Purpose |
|----------|---------|
| `OPENRX_GOOGLE_CLIENT_ID` | Google OAuth client ID |
| `OPENRX_MICROSOFT_CLIENT_ID` | Microsoft Entra application (client) ID |
| `OPENRX_PLATFORM_AUTH_DB` | SQLite path for platform accounts (default: `data/platform_accounts.db`) |
| `OPENRX_AUTH_DEV_MODE` | `1` enables dev OAuth and seed account |
| `OPENRX_DEV_PLATFORM_EMAIL` | Dev seed account email |
| `OPENRX_DEV_PLATFORM_PASSWORD` | Dev seed account password |
| `OPENRX_APP_BASE_URL` | Base URL for verification and reset email links |
| `OPENRX_SESSION_SECURE` | Force `Secure` cookie flag (`1` / `true`) |

## Role-based access control (KM-AUTH-2)

Roles are stored in `platform_account_roles` and returned on `/api/auth/me` as `user.roles`.

| Role | Knowledge Management access |
|------|---------------------------|
| `knowledge_viewer` | Read-only KM APIs |
| `knowledge_editor` | Viewer + candidate review |
| `knowledge_admin` | Editor + promote + activate/rollback |
| `system_admin` | Full platform access |
| `clinician` | No automatic KM access |
| `patient` | Never allowed KM access |

Knowledge API routes (`/api/knowledge/*`) require a platform session cookie and the appropriate permission. Clinician bearer tokens no longer authorize Knowledge Management endpoints.

Frontend route `/knowledge-management` is protected by `ProtectedRoute` and redirects unauthorized users to `/access-denied`.

## Bootstrap administrator

> Implemented in KM-AUTH-3 (`OPENRX_BOOTSTRAP_ADMIN_EMAIL`).

## Invitation workflow

> Implemented in KM-AUTH-4.

## Related modules

- `backend/services/identity/platform_auth.py` — accounts, OAuth, password auth
- `backend/services/identity/platform_sessions.py` — cookie session helpers
- `backend/services/identity/platform_csrf.py` — CSRF protection
- `frontend/src/lib/authApi.js` — browser API client (cookie + CSRF)
- `frontend/src/screens/SignIn.jsx` — unified sign-in page
