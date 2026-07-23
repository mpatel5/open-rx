import { useEffect, useState } from "react";
import {
  clinicianDevInfo,
  clinicianForgotPassword,
  clinicianLogin,
  clinicianRegister,
  clinicianResetPassword,
  clinicianVerifyEmail,
} from "../api";

function AuthShell({ title, subtitle, onBack, children }) {
  return (
    <div className="npi-gate">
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

export function ClinicianLogin({ onSignedIn, onRegister, onForgotPassword, onBack }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [devInfo, setDevInfo] = useState(null);

  useEffect(() => {
    let cancelled = false;
    clinicianDevInfo()
      .then((result) => {
        if (!cancelled) setDevInfo(result);
      })
      .catch(() => {
        // Production builds won't expose dev credentials.
      });
    return () => {
      cancelled = true;
    };
  }, []);

  function useDevAccount() {
    const account = devInfo?.dev_account;
    if (!account) return;
    setEmail(account.email);
    setPassword(account.password);
  }

  async function signInAsDev() {
    const account = devInfo?.dev_account;
    if (!account || loading) return;
    setError(null);
    setLoading(true);
    try {
      const result = await clinicianLogin({
        email: account.email,
        password: account.password,
      });
      onSignedIn(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  async function submit(event) {
    event.preventDefault();
    setError(null);
    setLoading(true);
    try {
      const result = await clinicianLogin({ email: email.trim(), password });
      onSignedIn(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthShell
      title="Clinician sign in"
      subtitle="Sign in with the email and password you used during registration."
      onBack={onBack}
    >
      {devInfo?.dev_account && (
        <div className="dev-auth-card">
          <p className="inline-findings-kicker">Local dev account</p>
          <p className="muted">
            Email <strong>{devInfo.dev_account.email}</strong>
            {" · "}
            Password <strong>{devInfo.dev_account.password}</strong>
          </p>
          <div className="dev-auth-card__actions">
            <button
              className="primary-button"
              type="button"
              onClick={signInAsDev}
              disabled={loading}
            >
              {loading ? "Signing in…" : "Sign in as dev"}
            </button>
            <button className="secondary-button" type="button" onClick={useDevAccount} disabled={loading}>
              Fill credentials
            </button>
          </div>
        </div>
      )}

      <form className="npi-form" onSubmit={submit}>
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

      {error && <div className="error-banner">{error}</div>}
    </AuthShell>
  );
}

export function ClinicianRegister({ onRegistered, onLogin, onBack }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [npi, setNpi] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [success, setSuccess] = useState(null);

  async function submit(event) {
    event.preventDefault();
    setError(null);
    setSuccess(null);
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setLoading(true);
    try {
      const result = await clinicianRegister({
        email: email.trim(),
        password,
        npi: npi.trim(),
      });
      setSuccess(result.message);
      onRegistered?.(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthShell
      title="Create clinician account"
      subtitle="Register with your email, password, and NPI. In local dev, use NPI 1000000001 and you can sign in immediately without email verification."
      onBack={onBack}
    >
      <form className="npi-form" onSubmit={submit}>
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
        <label className="field">
          <span>National Provider Identifier (NPI)</span>
          <input
            inputMode="numeric"
            autoComplete="off"
            placeholder="10-digit NPI"
            value={npi}
            onChange={(e) => setNpi(e.target.value)}
            maxLength={20}
            required
          />
        </label>
        <button
          className="primary-button"
          type="submit"
          disabled={loading || npi.replace(/\D/g, "").length < 10}
        >
          {loading ? "Creating account…" : "Create account"}
        </button>
      </form>

      <p className="muted">
        Already registered?{" "}
        <button className="link-button" type="button" onClick={onLogin}>
          Sign in
        </button>
      </p>

      {error && <div className="error-banner">{error}</div>}
      {success && <div className="success-banner">{success}</div>}
    </AuthShell>
  );
}

export function ClinicianVerifyEmail({ token, onVerified, onLogin }) {
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [message, setMessage] = useState(null);

  useEffect(() => {
    let cancelled = false;
    async function run() {
      if (!token) {
        setError("Verification link is missing a token.");
        setLoading(false);
        return;
      }
      try {
        const result = await clinicianVerifyEmail(token);
        if (!cancelled) {
          setMessage(result.message);
          onVerified?.(result);
        }
      } catch (err) {
        if (!cancelled) setError(err.message);
      } finally {
        if (!cancelled) setLoading(false);
      }
    }
    run();
    return () => {
      cancelled = true;
    };
  }, [token, onVerified]);

  return (
    <AuthShell title="Verify your email">
      {loading && <p className="muted">Verifying your email address…</p>}
      {!loading && message && <div className="success-banner">{message}</div>}
      {!loading && error && <div className="error-banner">{error}</div>}
      {!loading && (
        <button className="primary-button" type="button" onClick={onLogin}>
          Go to sign in
        </button>
      )}
    </AuthShell>
  );
}

export function ClinicianForgotPassword({ onLogin, onBack }) {
  const [email, setEmail] = useState("");
  const [npi, setNpi] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [message, setMessage] = useState(null);

  async function submit(event) {
    event.preventDefault();
    setError(null);
    setMessage(null);
    setLoading(true);
    try {
      const result = await clinicianForgotPassword({
        email: email.trim(),
        npi: npi.trim(),
      });
      setMessage(result.message);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthShell
      title="Reset your password"
      subtitle="Enter the email and NPI on your account. We will send a reset link to your verified email address."
      onBack={onBack}
    >
      <form className="npi-form" onSubmit={submit}>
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
          <span>NPI</span>
          <input
            inputMode="numeric"
            autoComplete="off"
            placeholder="10-digit NPI"
            value={npi}
            onChange={(e) => setNpi(e.target.value)}
            maxLength={20}
            required
          />
        </label>
        <button
          className="primary-button"
          type="submit"
          disabled={loading || npi.replace(/\D/g, "").length < 10}
        >
          {loading ? "Sending link…" : "Send reset link"}
        </button>
      </form>

      <p className="muted">
        <button className="link-button" type="button" onClick={onLogin}>
          Back to sign in
        </button>
      </p>

      {error && <div className="error-banner">{error}</div>}
      {message && <div className="success-banner">{message}</div>}
    </AuthShell>
  );
}

export function ClinicianResetPassword({ token, onReset, onLogin }) {
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [message, setMessage] = useState(null);

  async function submit(event) {
    event.preventDefault();
    setError(null);
    setMessage(null);
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    if (!token) {
      setError("Reset link is missing a token.");
      return;
    }
    setLoading(true);
    try {
      const result = await clinicianResetPassword({ token, password });
      setMessage(result.message);
      onReset?.(result);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <AuthShell
      title="Choose a new password"
      subtitle="Create a new password for your clinician account."
    >
      <form className="npi-form" onSubmit={submit}>
        <PasswordField
          label="New password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
        />
        <PasswordField
          label="Confirm new password"
          value={confirmPassword}
          onChange={(e) => setConfirmPassword(e.target.value)}
        />
        <button className="primary-button" type="submit" disabled={loading || !token}>
          {loading ? "Updating…" : "Update password"}
        </button>
      </form>

      {error && <div className="error-banner">{error}</div>}
      {message && (
        <>
          <div className="success-banner">{message}</div>
          <button className="primary-button" type="button" onClick={onLogin}>
            Go to sign in
          </button>
        </>
      )}
    </AuthShell>
  );
}
