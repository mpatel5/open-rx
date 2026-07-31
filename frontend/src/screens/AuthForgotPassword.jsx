import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { loadAuthConfig, platformForgotPassword } from "../lib/authApi";
import "../styles/sign-in.css";

export default function AuthForgotPassword() {
  const [email, setEmail] = useState("");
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
    setLoading(true);
    try {
      const result = await platformForgotPassword({ email });
      setMessage(result.message || "If an account exists for that email, a reset link has been sent.");
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="sign-in-page">
      <p className="sign-in-brand">OpenRx</p>
      <h1 className="sign-in-title">Forgot password</h1>
      <p className="muted">Enter your email address and we will send a reset link if an account exists.</p>

      <form className="sign-in-form" onSubmit={handleSubmit}>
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
        <button className="primary-button" type="submit" disabled={loading}>
          {loading ? "Sending…" : "Send reset link"}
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
