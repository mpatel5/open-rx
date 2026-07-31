import { useEffect, useRef, useState } from "react";
import {
  patientDevOAuthLogin,
  patientOAuthConfig,
  patientOAuthLogin,
  setPatientAuthToken,
} from "../api";
import { mountGoogleSignInButton, signInWithApple } from "./patientOAuth";
import { buildPatientSessionFromAuth } from "./patientSession";

const DEV_OAUTH_FALLBACK = {
  dev_oauth: true,
  google_client_id: null,
  apple_client_id: null,
  google_enabled: true,
  apple_enabled: true,
  dev_account: {
    email: "dev@openrx.local",
    password: "password123",
    name: "Dev Patient",
  },
};

export function usePatientOAuth(onSignedIn) {
  const [oauthConfig, setOauthConfig] = useState(null);
  const [configError, setConfigError] = useState(null);
  const [loadingProvider, setLoadingProvider] = useState(null);
  const [error, setError] = useState(null);
  const googleButtonRef = useRef(null);
  const googleCredentialRef = useRef(null);

  useEffect(() => {
    let cancelled = false;
    patientOAuthConfig()
      .then((config) => {
        if (!cancelled) {
          setOauthConfig(config);
          setConfigError(null);
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setConfigError(err.message);
          setOauthConfig(DEV_OAUTH_FALLBACK);
        }
      });
    return () => {
      cancelled = true;
    };
  }, []);

  async function completeOAuthSignIn(result) {
    const session = buildPatientSessionFromAuth(result);
    if (session.sessionToken) {
      setPatientAuthToken(session.sessionToken);
    }
    onSignedIn?.(session);
  }

  async function handleDevOAuth(provider) {
    setLoadingProvider(provider);
    setError(null);
    try {
      const result = await patientDevOAuthLogin(provider);
      await completeOAuthSignIn(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingProvider(null);
    }
  }

  async function signInAsDev() {
    if (loadingProvider) return;
    await handleDevOAuth("patient");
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
      const result = await patientOAuthLogin({
        provider: "google",
        idToken: credential,
      });
      await completeOAuthSignIn(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoadingProvider(null);
    }
  }

  googleCredentialRef.current = handleGoogleCredential;

  async function handleGoogleClick() {
    if (!oauthConfig) return;
    if (oauthConfig.dev_oauth && !oauthConfig.google_client_id) {
      await handleDevOAuth("google");
      return;
    }
    setError("Google sign-in is not available. Use email sign-in or try again.");
  }

  async function handleAppleSignIn() {
    if (!oauthConfig) return;
    if (oauthConfig.dev_oauth && !oauthConfig.apple_client_id) {
      await handleDevOAuth("apple");
      return;
    }

    setLoadingProvider("apple");
    setError(null);
    try {
      const redirectUri = import.meta.env.VITE_APPLE_REDIRECT_URI || window.location.origin;
      const { idToken, name } = await signInWithApple({
        clientId: oauthConfig.apple_client_id,
        redirectUri,
      });
      const result = await patientOAuthLogin({
        provider: "apple",
        idToken,
        name,
      });
      await completeOAuthSignIn(result);
    } catch (err) {
      if (err?.error !== "popup_closed_by_user") {
        setError(err.message || "Apple sign-in was cancelled.");
      }
    } finally {
      setLoadingProvider(null);
    }
  }

  useEffect(() => {
    if (!oauthConfig?.google_client_id || !googleButtonRef.current) {
      return undefined;
    }
    return mountGoogleSignInButton(googleButtonRef.current, {
      clientId: oauthConfig.google_client_id,
      onCredential: (...args) => googleCredentialRef.current?.(...args),
    });
  }, [oauthConfig?.google_client_id]);

  const configReady = oauthConfig !== null;
  const googleUsesDev = configReady && oauthConfig.dev_oauth && !oauthConfig.google_client_id;
  const appleUsesDev = configReady && oauthConfig.dev_oauth && !oauthConfig.apple_client_id;
  const devOAuth = configReady && oauthConfig.dev_oauth && googleUsesDev && appleUsesDev;

  return {
    oauthConfig,
    configReady,
    configError,
    devOAuth,
    loadingProvider,
    error,
    googleButtonRef,
    googleUsesDev,
    appleUsesDev,
    handleGoogleClick,
    handleAppleSignIn,
    signInAsDev,
  };
}
