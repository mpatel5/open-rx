import { useEffect, useRef, useState } from "react";
import {
  loadAuthConfig,
  platformDevOAuthLogin,
  platformOAuthLogin,
} from "../lib/authApi";
import { mountGoogleSignInButton, signInWithMicrosoft } from "../lib/platformOAuth";

function GoogleIcon() {
  return (
    <svg className="auth-oauth-icon" viewBox="0 0 24 24" aria-hidden="true">
      <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
      <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
      <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l2.85-2.22.81-.62z" />
      <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" />
    </svg>
  );
}

function MicrosoftIcon() {
  return (
    <svg className="auth-oauth-icon" viewBox="0 0 24 24" aria-hidden="true">
      <rect x="1" y="1" width="10" height="10" fill="#F25022" />
      <rect x="13" y="1" width="10" height="10" fill="#7FBA00" />
      <rect x="1" y="13" width="10" height="10" fill="#00A4EF" />
      <rect x="13" y="13" width="10" height="10" fill="#FFB900" />
    </svg>
  );
}

export function usePlatformOAuth(onSignedIn) {
  const [oauthConfig, setOauthConfig] = useState(null);
  const [configError, setConfigError] = useState(null);
  const [loadingProvider, setLoadingProvider] = useState(null);
  const [error, setError] = useState(null);
  const googleButtonRef = useRef(null);

  useEffect(() => {
    let cancelled = false;
    loadAuthConfig()
      .then((config) => {
        if (!cancelled) {
          setOauthConfig(config);
          setConfigError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setConfigError(err.message);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  const devOAuth = Boolean(oauthConfig?.dev_oauth);
  const googleUsesDev = devOAuth && !oauthConfig?.google_client_id;
  const microsoftUsesDev = devOAuth && !oauthConfig?.microsoft_client_id;
  const configReady = Boolean(oauthConfig);

  async function completeSignIn(result) {
    await onSignedIn?.(result.user);
  }

  async function handleDevOAuth(provider) {
    setLoadingProvider(provider);
    setError(null);
    try {
      const result = await platformDevOAuthLogin(provider);
      await completeSignIn(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingProvider(null);
    }
  }

  async function handleGoogleCredential(credential, mountError) {
    if (mountError) {
      setError(mountError.message);
      return;
    }
    if (!credential) return;
    setLoadingProvider("google");
    setError(null);
    try {
      const result = await platformOAuthLogin({ provider: "google", idToken: credential });
      await completeSignIn(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingProvider(null);
    }
  }

  async function handleGoogleClick() {
    if (googleUsesDev) {
      await handleDevOAuth("google");
    }
  }

  async function handleMicrosoftClick() {
    setLoadingProvider("microsoft");
    setError(null);
    try {
      if (microsoftUsesDev) {
        await handleDevOAuth("microsoft");
        return;
      }
      const { idToken, name } = await signInWithMicrosoft({
        clientId: oauthConfig.microsoft_client_id,
      });
      const result = await platformOAuthLogin({
        provider: "microsoft",
        idToken,
        name,
      });
      await completeSignIn(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingProvider(null);
    }
  }

  useEffect(() => {
    if (!oauthConfig?.google_client_id || googleUsesDev) return undefined;
    return mountGoogleSignInButton(googleButtonRef.current, {
      clientId: oauthConfig.google_client_id,
      onCredential: handleGoogleCredential,
    });
  }, [oauthConfig, googleUsesDev]);

  return {
    oauthConfig,
    configError,
    configReady,
    devOAuth,
    googleUsesDev,
    microsoftUsesDev,
    loadingProvider,
    error,
    setError,
    googleButtonRef,
    handleGoogleClick,
    handleMicrosoftClick,
    signInAsDev: () => handleDevOAuth("platform"),
  };
}

export default function PlatformOAuthButtons({
  oauth,
  googleEnabled = true,
  microsoftEnabled = true,
}) {
  const googleLoading = oauth.loadingProvider === "google";
  const microsoftLoading = oauth.loadingProvider === "microsoft";

  return (
    <div className="auth-oauth-stack">
      {!oauth.configReady ? (
        <p className="muted auth-oauth-loading">Loading sign-in options…</p>
      ) : (
        <>
          {googleEnabled && oauth.oauthConfig?.google_enabled && (
            oauth.googleUsesDev ? (
              <button
                type="button"
                className="auth-oauth-button"
                onClick={oauth.handleGoogleClick}
                disabled={googleLoading}
              >
                <GoogleIcon />
                <span>{googleLoading ? "Signing in…" : "Continue with Google"}</span>
              </button>
            ) : (
              <div className="auth-oauth-button-wrap" ref={oauth.googleButtonRef} />
            )
          )}

          {microsoftEnabled && oauth.oauthConfig?.microsoft_enabled && (
            <button
              type="button"
              className="auth-oauth-button"
              onClick={oauth.handleMicrosoftClick}
              disabled={microsoftLoading}
            >
              <MicrosoftIcon />
              <span>{microsoftLoading ? "Signing in…" : "Continue with Microsoft"}</span>
            </button>
          )}
        </>
      )}
    </div>
  );
}
