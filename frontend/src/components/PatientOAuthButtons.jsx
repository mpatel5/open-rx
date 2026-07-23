function GoogleIcon() {
  return (
    <svg className="auth-oauth-icon" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z"
      />
      <path
        fill="#34A853"
        d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z"
      />
      <path
        fill="#FBBC05"
        d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z"
      />
      <path
        fill="#EA4335"
        d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z"
      />
    </svg>
  );
}

function AppleIcon() {
  return (
    <svg className="auth-oauth-icon" viewBox="0 0 24 24" aria-hidden="true">
      <path
        fill="currentColor"
        d="M17.05 20.28c-.98.95-2.05 1.88-3.51 1.88-1.41 0-1.79-.89-3.35-.89-1.56 0-2 .87-3.27.87-1.37 0-2.46-1.25-3.39-2.55C2.12 17.54 1.2 14.27 2.9 11.5c.86-1.48 2.45-2.41 4.13-2.43 1.29-.02 2.5.87 3.28.87.78 0 2.24-1.07 3.78-.91.64.03 2.45.26 3.6 1.98-.09.06-2.15 1.26-2.13 3.75.02 2.98 2.6 3.97 2.63 3.99-.02.07-.41 1.42-1.28 2.77M12.03 7.25c-.15-2.23 1.66-4.07 3.74-4.25.29 2.58-2.34 4.5-3.74 4.25"
      />
    </svg>
  );
}

export default function PatientOAuthButtons({
  configReady,
  devOAuth = false,
  googleUsesDev,
  appleUsesDev,
  loadingProvider,
  googleButtonRef,
  onGoogleClick,
  onAppleClick,
  showEmailButton = false,
  onEmailSignIn,
}) {
  const googleLoading = loadingProvider === "google";
  const appleLoading = loadingProvider === "apple";
  const googleLabel = googleLoading
    ? (googleUsesDev ? "Signing in…" : "Opening Google sign-in…")
    : (googleUsesDev ? "Continue with Google (dev)" : "Continue with Google");
  const appleLabel = appleLoading
    ? (appleUsesDev ? "Signing in…" : "Opening Apple sign-in…")
    : (appleUsesDev ? "Continue with Apple (dev)" : "Continue with Apple");

  return (
    <div className="auth-oauth-stack">
      {!configReady ? (
        <p className="muted auth-oauth-loading">Loading sign-in options…</p>
      ) : (
        <>
          <p className="muted auth-oauth-hint" id="patient-oauth-hint">
            {devOAuth
              ? "Local dev mode: these buttons sign you in instantly without opening Google or Apple."
              : "Google and Apple will open their own secure sign-in window so you can choose your account."}
          </p>

          {googleUsesDev ? (
            <button
              type="button"
              className="auth-oauth-button"
              onClick={onGoogleClick}
              disabled={googleLoading}
              aria-describedby="patient-oauth-hint"
            >
              <GoogleIcon />
              <span>{googleLabel}</span>
            </button>
          ) : (
            <div className="auth-oauth-button-wrap">
              <button
                type="button"
                className="auth-oauth-button auth-oauth-button--decorative"
                tabIndex={-1}
                aria-hidden="true"
                disabled={googleLoading}
              >
                <GoogleIcon />
                <span>{googleLabel}</span>
              </button>
              <div
                ref={googleButtonRef}
                className="auth-oauth-button-overlay"
                aria-label="Continue with Google"
                aria-describedby="patient-oauth-hint"
              />
            </div>
          )}

          <button
            type="button"
            className="auth-oauth-button"
            onClick={onAppleClick}
            disabled={appleLoading}
            aria-describedby="patient-oauth-hint"
          >
            <AppleIcon />
            <span>{appleLabel}</span>
          </button>

          {showEmailButton && (
            <button type="button" className="primary-button auth-email-button" onClick={onEmailSignIn}>
              Email &amp; Password
            </button>
          )}
        </>
      )}
    </div>
  );
}
