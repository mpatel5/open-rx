"""Role-based access control for unified platform authentication."""

from __future__ import annotations

from typing import Iterable

ROLES = frozenset({
    "patient",
    "clinician",
    "knowledge_viewer",
    "knowledge_editor",
    "knowledge_admin",
    "system_admin",
})

KNOWLEDGE_ROLES = frozenset({
    "knowledge_viewer",
    "knowledge_editor",
    "knowledge_admin",
    "system_admin",
})

INVITABLE_KNOWLEDGE_ROLES = frozenset({
    "knowledge_viewer",
    "knowledge_editor",
    "knowledge_admin",
})

ROLE_RANK = {
    "patient": 10,
    "clinician": 20,
    "knowledge_viewer": 30,
    "knowledge_editor": 40,
    "knowledge_admin": 50,
    "system_admin": 60,
}

PERM_KM_VIEW = "km:view"
PERM_KM_REVIEW = "km:review"
PERM_KM_PROMOTE = "km:promote"
PERM_KM_ACTIVATE = "km:activate"
PERM_KM_MANAGE_USERS = "km:manage_users"
PERM_SYSTEM_CONFIG = "system:config"

ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "patient": frozenset(),
    "clinician": frozenset(),
    "knowledge_viewer": frozenset({PERM_KM_VIEW}),
    "knowledge_editor": frozenset({PERM_KM_VIEW, PERM_KM_REVIEW}),
    "knowledge_admin": frozenset({
        PERM_KM_VIEW,
        PERM_KM_REVIEW,
        PERM_KM_PROMOTE,
        PERM_KM_ACTIVATE,
        PERM_KM_MANAGE_USERS,
    }),
    "system_admin": frozenset({
        PERM_KM_VIEW,
        PERM_KM_REVIEW,
        PERM_KM_PROMOTE,
        PERM_KM_ACTIVATE,
        PERM_KM_MANAGE_USERS,
        PERM_SYSTEM_CONFIG,
    }),
}


def effective_permissions(roles: Iterable[str]) -> set[str]:
    permissions: set[str] = set()
    for role in roles:
        permissions |= set(ROLE_PERMISSIONS.get(role, frozenset()))
    return permissions


def has_permission(roles: Iterable[str], permission: str) -> bool:
    role_list = list(roles)
    if permission.startswith("km:") and "patient" in role_list:
        return False
    return permission in effective_permissions(role_list)


def can_access_knowledge(roles: Iterable[str]) -> bool:
    role_list = list(roles)
    if "patient" in role_list:
        return False
    return any(role in KNOWLEDGE_ROLES for role in role_list)


def primary_workspace_route(roles: Iterable[str]) -> str:
    role_list = list(roles)
    if not role_list:
        return "/"
    ranked = sorted(role_list, key=lambda role: ROLE_RANK.get(role, 0), reverse=True)
    top = ranked[0]
    if top in KNOWLEDGE_ROLES or top == "system_admin":
        return "/knowledge-management"
    if top == "clinician":
        return "/clinician"
    if top == "patient":
        return "/patient"
    return "/"


def validate_role(role: str) -> str:
    clean = (role or "").strip().lower()
    if clean not in ROLES:
        raise ValueError(f"Unsupported role: {role}")
    return clean
