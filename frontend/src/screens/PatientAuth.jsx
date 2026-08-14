import { useState } from "react";
import PatientOAuthButtons from "../components/PatientOAuthButtons";
import { usePatientOAuth } from "../lib/usePatientOAuth";
import { patientEmailLogin, patientEmailRegister } from "../api";
import { buildPatientSessionFromAuth } from "../lib/patientSession";

function AuthShell({ title, subtitle, onBack, children }) {
  return (
    <div className="auth-screen">
      {onBack && (
        <button className="link-button" type="button" onClick={onBack}>
          ← Back
        </button>
      )}
      <h2>{title}</h2>
      {subtitle && <p className="muted">{subtitle}</p>}
      {children}
    </div>
  );
}

function PasswordField({
  label,
  value,
  onChange,
  autoComplete = "new-password",
  minLength = 8,
  required = true,
}) {
  const [visible, setVisible] = useState(false);
  return (
    <label className="field password-field">
      <span>{label}</span>
      <div className="password-field__control">
        <input
          type={visible ? "text" : "password"}
          autoComplete={autoComplete}
          value={value}
          onChange={onChange}
          minLength={minLength}
          required={required}
        />
        <button
          type="button"
          className="password-field__toggle"
          onClick={() => setVisible((current) => !current)}
          aria-label={visible ? "Hide password" : "Show password"}
          aria-pressed={visible}
        >
          {visible ? "Hide" : "Show"}
        </button>
      </div>
    </label>
  );
}

function PatientDevCard({ devAccount, loading, onSignInAsDev, onFillCredentials }) {
  if (!devAccount) return null;
  return (
    <div className="dev-auth-card">
      <p className="inline-findings-kicker">Local dev account</p>
      <p className="muted">
        Email <strong>{devAccount.email}</strong>
        {" · "}
        Password <strong>{devAccount.password}</strong>
      </p>
      <div className="dev-auth-card__actions">
        <button
          className="primary-button"
          type="button"
          onClick={onSignInAsDev}
          disabled={loading}
        >
          {loading ? "Signing in…" : "Sign in as dev"}
        </button>
        <button
          className="secondary-button"
          type="button"
          onClick={onFillCredentials}
          disabled={loading}
        >
          Fill credentials
        </button>
      </div>
    </div>
  );
}

export function PatientAuthHub({
  onEmailSignIn,
  onClinicianSignIn,
  onSignedIn,
  onContinueAsGuest,
  onBack,
}) {
  const oauth = usePatientOAuth(onSignedIn);

  return (
    <AuthShell
      title="Sign in"
      subtitle="Save reviews across devices, or continue without an account."
      onBack={onBack}
    >
      <PatientOAuthButtons
        configReady={oauth.configReady}
        devOAuth={oauth.devOAuth}
        googleUsesDev={oauth.googleUsesDev}
        appleUsesDev={oauth.appleUsesDev}
        loadingProvider={oauth.loadingProvider}
        googleButtonRef={oauth.googleButtonRef}
        onGoogleClick={oauth.handleGoogleClick}
        onAppleClick={oauth.handleAppleSignIn}
        showEmailButton
        onEmailSignIn={onEmailSignIn}
      />

      {onContinueAsGuest && (
        <button type="button" className="link-button auth-guest-button" onClick={onContinueAsGuest}>
          Continue as a guest
        </button>
      )}

      {oauth.configError && (
        <p className="muted auth-notice" role="status">
          Could not reach sign-in service. Using local dev sign-in.
        </p>
      )}
      {oauth.error && <div className="error-banner">{oauth.error}</div>}

      <p className="muted auth-footer-link">
        Are you a clinician?{" "}
        <button className="link-button" type="button" onClick={onClinicianSignIn}>
          Clinician sign in
        </button>
      </p>
    </AuthShell>
  );
}

export function PatientLogin({ onSignedIn, onRegister, onForgotPassword, onBack }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const oauth = usePatientOAuth(onSignedIn);

  async function submit(event) {
    event.preventDefault();
    setError(null);
    setLoading(true);
    try {
      if (!password.trim()) {
        throw new Error("Enter your password.");
      }
      const result = await patientEmailLogin({ email: email.trim(), password });
      onSignedIn(buildPatientSessionFromAuth(result));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  function fillDevCredentials() {
    const account = oauth.oauthConfig?.dev_account;
    if (!account) return;
    setEmail(account.email);
    setPassword(account.password || "");
  }

  return (
    <AuthShell
      title="Sign in with email"
      subtitle="Use the email and password for your OpenRx account."
      onBack={onBack}
    >
      <PatientDevCard
        devAccount={oauth.oauthConfig?.dev_account}
        loading={oauth.loadingProvider === "patient"}
        onSignInAsDev={oauth.signInAsDev}
        onFillCredentials={fillDevCredentials}
      />

      <form className="auth-form" onSubmit={submit}>
        <label className="field">
          <span>Email address</span>
          <input
            type="email"
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
        </label>
        <label className="field">
          <span>Password</span>
          <input
            type="password"
            autoComplete="current-password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            required
          />
        </label>
        <button className="primary-button" type="submit" disabled={loading}>
          {loading ? "Signing in…" : "Sign in"}
        </button>
      </form>

      <p className="muted">
        <button className="link-button" type="button" onClick={onForgotPassword}>
          Forgot password?
        </button>
      </p>
      <p className="muted">
        Need an account?{" "}
        <button className="link-button" type="button" onClick={onRegister}>
          Register
        </button>
      </p>

      {oauth.error && <div className="error-banner">{oauth.error}</div>}
      {error && <div className="error-banner">{error}</div>}
    </AuthShell>
  );
}

export function PatientRegister({ onSignedIn, onLogin, onBack }) {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);

  async function submit(event) {
    event.preventDefault();
    setError(null);
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setLoading(true);
    try {
      const result = await patientEmailRegister({
        email: email.trim(),
        password,
        name: name.trim(),
      });
      onSignedIn(buildPatientSessionFromAuth(result));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthShell
      title="Create free account"
      subtitle="Save medication reviews, chats, and uploads across devices."
      onBack={onBack}
    >
      <form className="auth-form" onSubmit={submit}>
        <label className="field">
          <span>Name</span>
          <input
            type="text"
            autoComplete="name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            maxLength={120}
            required
          />
        </label>
        <label className="field">
          <span>Email address</span>
          <input
            type="email"
            autoComplete="email"
            value={email}
            onChange={(e) => setEmail(e.target.value)}
            required
          />
        </label>
        <PasswordField
          label="Password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <PasswordField
          label="Confirm password"
          value={confirmPassword}
          onChange={(e) => setConfirmPassword(e.target.value)}
        />
        <button className="primary-button" type="submit" disabled={loading}>
          {loading ? "Creating account…" : "Create free account"}
        </button>
      </form>

      <p className="muted">
        Already have an account?{" "}
        <button className="link-button" type="button" onClick={onLogin}>
          Sign in
        </button>
      </p>

      {error && <div className="error-banner">{error}</div>}
    </AuthShell>
  );
}

export function PatientForgotPassword({ onLogin, onBack }) {
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);

  function submit(event) {
    event.preventDefault();
    setSent(true);
  }

  return (
    <AuthShell
      title="Forgot password?"
      subtitle="We'll email a reset link when password recovery is enabled for patient accounts."
      onBack={onBack}
    >
      {sent ? (
        <div className="success-banner">
          If an account exists for {email.trim()}, you&apos;ll receive reset instructions soon.
        </div>
      ) : (
        <form className="auth-form" onSubmit={submit}>
          <label className="field">
            <span>Email address</span>
            <input
              type="email"
              autoComplete="email"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              required
            />
          </label>
          <button className="primary-button" type="submit">
            Send reset link
          </button>
        </form>
      )}

      <p className="muted">
        <button className="link-button" type="button" onClick={onLogin}>
          Back to sign in
        </button>
      </p>
    </AuthShell>
  );
}
