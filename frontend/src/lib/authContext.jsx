import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import {
  loadAuthConfig,
  platformLogout,
  platformMe,
} from "./authApi";
import { canAccessKnowledge, hasPermission, primaryWorkspaceRoute } from "./rbac";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null);
  const [workspaceRoute, setWorkspaceRoute] = useState("/");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const refresh = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      await loadAuthConfig();
      const result = await platformMe();
      setUser(result.user || null);
      setWorkspaceRoute(
        result.workspace_route || primaryWorkspaceRoute(result.user?.roles || []),
      );
    } catch (err) {
      setUser(null);
      setWorkspaceRoute("/");
      if (err.message !== "Not signed in.") {
        setError(err.message);
      }
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      await refresh();
      if (cancelled) return;
    })();
    return () => {
      cancelled = true;
    };
  }, [refresh]);

  const signOut = useCallback(async () => {
    try {
      await platformLogout();
    } catch {
      // Ignore network errors on sign-out.
    }
    setUser(null);
    setWorkspaceRoute("/");
  }, []);

  const roles = user?.roles || [];

  const value = useMemo(
    () => ({
      user,
      roles,
      workspaceRoute,
      loading,
      error,
      refresh,
      signOut,
      isAuthenticated: Boolean(user),
      canAccessKnowledge: canAccessKnowledge(roles),
      hasPermission: (permission) => hasPermission(roles, permission),
    }),
    [user, roles, workspaceRoute, loading, error, refresh, signOut],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (!context) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return context;
}
