import { useEffect, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { loadAuthConfig, platformResetPassword } from "../lib/authApi";
import "../styles/sign-in.css";

function PasswordField({ label, value, onChange }) {
  const [visible, setVisible] = useState(false);
  return (
    <label className="field password-field">
      <span>{label}</span>
      <div className="password-field__control">
        <input
          type={visible ? "text" : "password"}
          autoComplete="new-password"
          value={value}
          onChange={onChange}
          minLength={8}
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

export default function AuthResetPassword() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const token = searchParams.get("token") || "";
  const [password, setPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(null);
  const [message, setMessage] = useState(null);

  useEffect(() => {
    loadAuthConfig().catch(() => {
      // Config load failure is surfaced on submit.
    });
  }, []);

  async function handleSubmit(event) {
    event.preventDefault();
    setError(null);
    setMessage(null);
    if (password !== confirmPassword) {
      setError("Passwords do not match.");
      return;
    }
    setLoading(true);
    try {
      const result = await platformResetPassword({ token, password });
      setMessage(result.message || "Password updated. You can now sign in.");
      setTimeout(() => navigate("/sign-in", { replace: true }), 1200);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  if (!token) {
    return (
      <div className="sign-in-page">
        <p className="sign-in-brand">OpenRx</p>
        <h1 className="sign-in-title">Reset password</h1>
        <p className="sign-in-status sign-in-status--error" role="alert">
          This reset link is invalid.
        </p>
        <p className="sign-in-footer">
          <Link to="/sign-in/forgot-password">Request a new reset link</Link>
        </p>
      </div>
    );
  }

  return (
    <div className="sign-in-page">
      <p className="sign-in-brand">OpenRx</p>
      <h1 className="sign-in-title">Reset password</h1>

      <form className="sign-in-form" onSubmit={handleSubmit}>
        <PasswordField
          label="New password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
        />
        <PasswordField
          label="Confirm password"
          value={confirmPassword}
          onChange={(event) => setConfirmPassword(event.target.value)}
        />
        <button className="primary-button" type="submit" disabled={loading}>
          {loading ? "Updating…" : "Update password"}
        </button>
      </form>

      <p className="sign-in-footer">
        <Link to="/sign-in">Back to sign in</Link>
      </p>

      {message && (
        <p className="sign-in-status sign-in-status--success" role="status">
          {message}
        </p>
      )}
      {error && (
        <p className="sign-in-status sign-in-status--error" role="alert">
          {error}
        </p>
      )}
    </div>
  );
}
