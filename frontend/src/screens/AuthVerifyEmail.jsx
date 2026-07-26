import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { loadAuthConfig, platformVerifyEmail } from "../lib/authApi";
import "../styles/sign-in.css";

export default function AuthVerifyEmail() {
  const [status, setStatus] = useState("loading");
  const [message, setMessage] = useState("");

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    const token = params.get("token");
    if (!token) {
      setStatus("error");
      setMessage("This verification link is invalid.");
      return;
    }

    let cancelled = false;
    loadAuthConfig()
      .then(() => platformVerifyEmail(token))
      .then((result) => {
        if (cancelled) return;
        setStatus("success");
        setMessage(result.message || "Email verified. You can now sign in.");
      })
      .catch((err) => {
        if (cancelled) return;
        setStatus("error");
        setMessage(err.message || "This verification link is invalid or expired.");
      });

    return () => {
      cancelled = true;
    };
  }, []);

  return (
    <div className="sign-in-page">
      <p className="sign-in-brand">OpenRx</p>
      <h1 className="sign-in-title">Verify email</h1>

      {status === "loading" && <p className="muted">Verifying your email…</p>}

      {status === "success" && (
        <p className="sign-in-status sign-in-status--success" role="status">
          {message}
        </p>
      )}

      {status === "error" && (
        <p className="sign-in-status sign-in-status--error" role="alert">
          {message}
        </p>
      )}

      <p className="sign-in-footer">
        <Link to="/sign-in">Go to sign in</Link>
      </p>
    </div>
  );
}
