import { Link } from "react-router-dom";
import { useAuth } from "../lib/authContext";
import "../styles/sign-in.css";

export default function AccessDenied() {
  const { user, signOut } = useAuth();

  return (
    <div className="sign-in-page">
      <p className="sign-in-brand">OpenRx</p>
      <h1 className="sign-in-title">Access denied</h1>
      <p className="muted">
        {user?.email
          ? `Signed in as ${user.email}, but this workspace is not available for your account.`
          : "You do not have permission to view this page."}
      </p>
      <div className="sign-in-actions">
        <Link className="primary-button" to="/">
          Go to OpenRx home
        </Link>
        <button className="secondary-button" type="button" onClick={signOut}>
          Sign out
        </button>
      </div>
    </div>
  );
}
