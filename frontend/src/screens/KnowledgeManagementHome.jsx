import { Link, Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "../lib/authContext";
import { highestRoleLabel } from "../lib/rbac";
import KnowledgeSourcesPage from "./KnowledgeSourcesPage";
import SubstanceManualIntakePage from "./SubstanceManualIntakePage";
import "../styles/knowledge-management.css";
import "../styles/sign-in.css";

function KnowledgeOverview() {
  const { user, signOut } = useAuth();

  return (
    <div className="km-shell">
      <div className="km-header">
        <div>
          <p className="km-muted">OpenRx Knowledge Management</p>
          <h1>Overview</h1>
          <p className="km-muted">
            Signed in as <strong>{user?.name || user?.email}</strong>
            {" · "}
            Role <strong>{highestRoleLabel(user?.roles)}</strong>
          </p>
        </div>
        <button className="km-button" type="button" onClick={signOut}>
          Sign out
        </button>
      </div>

      <nav className="km-nav">
        <Link className="active" to="/knowledge-management">
          Overview
        </Link>
        <Link to="/knowledge-management/sources">Knowledge Sources</Link>
        <Link to="/knowledge-management/substance-intake">Substance Intake</Link>
      </nav>

      <p className="km-muted">
        Review governed knowledge source provenance, verify publication URLs, and manage the
        knowledge lifecycle from this workspace.
      </p>
    </div>
  );
}

export default function KnowledgeManagementHome() {
  return (
    <Routes>
      <Route index element={<KnowledgeOverview />} />
      <Route path="sources" element={<KnowledgeSourcesPage />} />
      <Route path="substance-intake" element={<SubstanceManualIntakePage />} />
      <Route path="*" element={<Navigate to="/knowledge-management" replace />} />
    </Routes>
  );
}
