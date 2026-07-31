import { loadGoogleIdentityScript, mountGoogleSignInButton } from "./patientOAuth";

const MSAL_SCRIPT_SRC = "https://alcdn.msauth.net/browser/2.38.3/js/msal-browser.min.js";

let msalScriptPromise;

function loadMsalScript() {
  if (window.msal?.PublicClientApplication) {
    return Promise.resolve();
  }
  if (!msalScriptPromise) {
    msalScriptPromise = new Promise((resolve, reject) => {
      const existing = document.querySelector(`script[src="${MSAL_SCRIPT_SRC}"]`);
      if (existing) {
        existing.addEventListener("load", () => resolve(), { once: true });
        existing.addEventListener("error", () => reject(new Error("Could not load Microsoft sign-in.")), {
          once: true,
        });
        return;
      }
      const script = document.createElement("script");
      script.src = MSAL_SCRIPT_SRC;
      script.async = true;
      script.defer = true;
      script.onload = () => resolve();
      script.onerror = () => reject(new Error("Could not load Microsoft sign-in."));
      document.head.appendChild(script);
    });
  }
  return msalScriptPromise;
}

export { mountGoogleSignInButton, loadGoogleIdentityScript };

export async function signInWithMicrosoft({ clientId }) {
  await loadMsalScript();
  if (!window.msal?.PublicClientApplication) {
    throw new Error("Microsoft sign-in is unavailable in this browser.");
  }

  const app = new window.msal.PublicClientApplication({
    auth: {
      clientId,
      authority: "https://login.microsoftonline.com/common",
      redirectUri: window.location.origin,
    },
    cache: {
      cacheLocation: "sessionStorage",
      storeAuthStateInCookie: false,
    },
  });

  await app.initialize();
  const result = await app.loginPopup({
    scopes: ["openid", "profile", "email"],
    prompt: "select_account",
  });
  const idToken = result?.idToken;
  if (!idToken) {
    throw new Error("Microsoft sign-in did not return a token.");
  }
  return { idToken, name: result.account?.name || null };
}
