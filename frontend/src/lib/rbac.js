const KNOWLEDGE_ROLES = new Set([
  "knowledge_viewer",
  "knowledge_editor",
  "knowledge_admin",
  "system_admin",
]);

const ROLE_RANK = {
  patient: 10,
  clinician: 20,
  knowledge_viewer: 30,
  knowledge_editor: 40,
  knowledge_admin: 50,
  system_admin: 60,
};

const ROLE_PERMISSIONS = {
  patient: [],
  clinician: [],
  knowledge_viewer: ["km:view"],
  knowledge_editor: ["km:view", "km:review"],
  knowledge_admin: ["km:view", "km:review", "km:promote", "km:activate", "km:manage_users"],
  system_admin: [
    "km:view",
    "km:review",
    "km:promote",
    "km:activate",
    "km:manage_users",
    "system:config",
  ],
};

export function userRoles(user) {
  return Array.isArray(user?.roles) ? user.roles : [];
}

export function effectivePermissions(roles) {
  const permissions = new Set();
  for (const role of roles) {
    for (const permission of ROLE_PERMISSIONS[role] || []) {
      permissions.add(permission);
    }
  }
  return permissions;
}

export function hasPermission(roles, permission) {
  const roleList = Array.isArray(roles) ? roles : [];
  if (permission.startsWith("km:") && roleList.includes("patient")) {
    return false;
  }
  return effectivePermissions(roleList).has(permission);
}

export function canAccessKnowledge(roles) {
  const roleList = Array.isArray(roles) ? roles : [];
  if (roleList.includes("patient")) {
    return false;
  }
  return roleList.some((role) => KNOWLEDGE_ROLES.has(role));
}

export function primaryWorkspaceRoute(roles) {
  const roleList = Array.isArray(roles) ? roles : [];
  if (!roleList.length) return "/";
  const ranked = [...roleList].sort(
    (left, right) => (ROLE_RANK[right] || 0) - (ROLE_RANK[left] || 0),
  );
  const top = ranked[0];
  if (KNOWLEDGE_ROLES.has(top)) return "/knowledge-management";
  if (top === "clinician") return "/clinician";
  if (top === "patient") return "/patient";
  return "/";
}

export function formatRoleLabel(role) {
  return String(role || "")
    .split("_")
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

export function highestRoleLabel(roles) {
  const roleList = Array.isArray(roles) ? roles : [];
  if (!roleList.length) return "Signed in";
  const ranked = [...roleList].sort(
    (left, right) => (ROLE_RANK[right] || 0) - (ROLE_RANK[left] || 0),
  );
  return formatRoleLabel(ranked[0]);
}
