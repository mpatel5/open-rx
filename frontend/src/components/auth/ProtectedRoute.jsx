import { Navigate, useLocation } from "react-router-dom";
import { useAuth } from "../../lib/authContext";
import { canAccessKnowledge, hasPermission } from "../../lib/rbac";

function LoadingState() {
  return (
    <div className="sign-in-page">
      <p className="muted">Checking access…</p>
    </div>
  );
}

export default function ProtectedRoute({
  children,
  requireKnowledge = false,
  permission = null,
}) {
  const { user, loading, isAuthenticated } = useAuth();
  const location = useLocation();
  const roles = user?.roles || [];

  if (loading) {
    return <LoadingState />;
  }

  if (!isAuthenticated) {
    const returnTo = `${location.pathname}${location.search}`;
    return (
      <Navigate
        to={`/sign-in?return_to=${encodeURIComponent(returnTo)}`}
        replace
      />
    );
  }

  if (requireKnowledge && !canAccessKnowledge(roles)) {
    return <Navigate to="/access-denied" replace />;
  }

  if (permission && !hasPermission(roles, permission)) {
    return <Navigate to="/access-denied" replace />;
  }

  return children;
}
