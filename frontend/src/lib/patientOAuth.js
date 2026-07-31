const GOOGLE_SCRIPT_SRC = "https://accounts.google.com/gsi/client";
const APPLE_SCRIPT_SRC = "https://appleid.cdn-apple.com/appleauth/static/jsapi/appleid/1/en_US/appleid.auth.js";

let googleScriptPromise;
let appleScriptPromise;

function loadScript(src, checkReady) {
  if (checkReady?.()) {
    return Promise.resolve();
  }
  return new Promise((resolve, reject) => {
    const existing = document.querySelector(`script[src="${src}"]`);
    if (existing) {
      existing.addEventListener("load", () => resolve(), { once: true });
      existing.addEventListener("error", () => reject(new Error("Could not load sign-in script.")), { once: true });
      return;
    }
    const script = document.createElement("script");
    script.src = src;
    script.async = true;
    script.defer = true;
    script.onload = () => resolve();
    script.onerror = () => reject(new Error("Could not load sign-in script."));
    document.head.appendChild(script);
  });
}

export function loadGoogleIdentityScript() {
  if (!googleScriptPromise) {
    googleScriptPromise = loadScript(
      GOOGLE_SCRIPT_SRC,
      () => window.google?.accounts?.id,
    );
  }
  return googleScriptPromise;
}

export function loadAppleIdentityScript() {
  if (!appleScriptPromise) {
    appleScriptPromise = loadScript(
      APPLE_SCRIPT_SRC,
      () => window.AppleID?.auth,
    );
  }
  return appleScriptPromise;
}

export function mountGoogleSignInButton(container, { clientId, onCredential }) {
  if (!container || !clientId) {
    return () => {};
  }

  let cancelled = false;

  loadGoogleIdentityScript()
    .then(() => {
      if (cancelled || !window.google?.accounts?.id) return;
      container.replaceChildren();
      window.google.accounts.id.initialize({
        client_id: clientId,
        callback: (response) => onCredential?.(response.credential),
        auto_select: false,
        cancel_on_tap_outside: true,
      });
      window.google.accounts.id.renderButton(container, {
        type: "standard",
        theme: "outline",
        size: "large",
        text: "continue_with",
        width: Math.max(container.offsetWidth || 0, 280),
      });
    })
    .catch((error) => onCredential?.(null, error));

  return () => {
    cancelled = true;
    container.replaceChildren();
  };
}

export async function signInWithApple({ clientId, redirectUri }) {
  await loadAppleIdentityScript();
  if (!window.AppleID?.auth) {
    throw new Error("Apple sign-in is unavailable in this browser.");
  }

  window.AppleID.auth.init({
    clientId,
    scope: "name email",
    redirectURI: redirectUri || window.location.origin,
    usePopup: true,
  });

  const response = await window.AppleID.auth.signIn();
  const idToken = response?.authorization?.id_token;
  if (!idToken) {
    throw new Error("Apple sign-in did not return a token.");
  }

  const nameParts = response?.user?.name;
  const name = nameParts
    ? [nameParts.firstName, nameParts.lastName].filter(Boolean).join(" ").trim()
    : null;

  return { idToken, name };
}
