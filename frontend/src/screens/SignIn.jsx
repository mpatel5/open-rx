import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import PlatformOAuthButtons, { usePlatformOAuth } from "../components/PlatformOAuthButtons";
import { useAuth } from "../lib/authContext";
import { platformDevInfo, platformLogin, sanitizeReturnTo } from "../lib/authApi";
import { primaryWorkspaceRoute } from "../lib/rbac";
import "../styles/sign-in.css";

function PasswordField({
  label,
  value,
  onChange,
  autoComplete = "current-password",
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
          required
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

export default function SignIn() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { refresh, isAuthenticated, user, workspaceRoute } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [devInfo, setDevInfo] = useState(null);
  const returnTo = sanitizeReturnTo(searchParams.get("return_to"));

  const oauth = usePlatformOAuth(async () => {
    await refresh();
  });

  useEffect(() => {
    if (!isAuthenticated || !user) return;
    const destination = returnTo || primaryWorkspaceRoute(user.roles) || workspaceRoute || "/";
    navigate(destination, { replace: true });
  }, [isAuthenticated, user, navigate, returnTo, workspaceRoute]);

  useEffect(() => {
    let cancelled = false;
    platformDevInfo()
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

  async function handleEmailSignIn(event) {
    event.preventDefault();
    setError(null);
    setLoading(true);
    try {
      await platformLogin({ email, password });
      await refresh();
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  function fillDevCredentials() {
    const account = devInfo?.dev_account;
    if (!account) return;
    setEmail(account.email);
    setPassword(account.password);
  }

  const displayError = error || oauth.error;

  return (
    <div className="sign-in-page">
      <p className="sign-in-brand">OpenRx</p>
      <h1 className="sign-in-title">Sign in to OpenRx</h1>

      <PlatformOAuthButtons oauth={oauth} />

      <div className="sign-in-divider" aria-hidden="true">
        or
      </div>

      <form className="sign-in-form" onSubmit={handleEmailSignIn}>
        <label className="field">
          <span>Email address</span>
          <input
            type="email"
            autoComplete="email"
            value={email}
            onChange={(event) => setEmail(event.target.value)}
            required
          />
        </label>

        <PasswordField
          label="Password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />

        <div className="sign-in-actions">
          <button className="primary-button" type="submit" disabled={loading}>
            {loading ? "Signing in…" : "Sign in"}
          </button>
        </div>
      </form>

      <p className="sign-in-footer">
        <Link to={`/sign-in/forgot-password${returnTo ? `?return_to=${encodeURIComponent(returnTo)}` : ""}`}>
          Forgot password?
        </Link>
      </p>

      {devInfo?.dev_account && (
        <div className="dev-auth-card">
          <p className="inline-findings-kicker">Local dev account</p>
          <p className="muted">
            Email <strong>{devInfo.dev_account.email}</strong>
            {" · "}
            Password <strong>{devInfo.dev_account.password}</strong>
          </p>
          <div className="dev-auth-card__actions">
            <button className="secondary-button" type="button" onClick={fillDevCredentials}>
              Fill credentials
            </button>
          </div>
        </div>
      )}

      {displayError && (
        <p className="sign-in-status sign-in-status--error" role="alert">
          {displayError}
        </p>
      )}
    </div>
  );
}
