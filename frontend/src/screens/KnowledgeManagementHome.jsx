import { useAuth } from "../lib/authContext";
import { highestRoleLabel } from "../lib/rbac";
import "../styles/sign-in.css";

export default function KnowledgeManagementHome() {
  const { user, signOut } = useAuth();

  return (
    <div className="sign-in-page">
      <p className="sign-in-brand">OpenRx Knowledge Management</p>
      <h1 className="sign-in-title">Overview</h1>
      <p className="muted">
        Signed in as <strong>{user?.name || user?.email}</strong>
        {" · "}
        Role <strong>{highestRoleLabel(user?.roles)}</strong>
      </p>
      <p className="muted">
        The full Knowledge Management shell arrives in KM-1. This route is protected by role-based
        access control.
      </p>
      <div className="sign-in-actions">
        <button className="secondary-button" type="button" onClick={signOut}>
          Sign out
        </button>
      </div>
    </div>
  );
}
