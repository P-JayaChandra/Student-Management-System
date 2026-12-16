"""Central role permission matrix for menu and action-level checks."""
from django.core.exceptions import PermissionDenied

ROLE_ORDER = {"STUDENT": 10, "PARENT": 10, "FACULTY": 20, "ADMIN": 30, "SUPERADMIN": 40}
PERMISSIONS = {
    "student.read.self": {"STUDENT", "PARENT", "FACULTY", "ADMIN", "SUPERADMIN"},
    "student.read.department": {"FACULTY", "ADMIN", "SUPERADMIN"},
    "student.write": {"ADMIN", "SUPERADMIN"},
    "attendance.mark": {"FACULTY", "ADMIN", "SUPERADMIN"},
    "attendance.read": {"STUDENT", "PARENT", "FACULTY", "ADMIN", "SUPERADMIN"},
    "marks.write": {"FACULTY", "ADMIN", "SUPERADMIN"},
    "fees.collect": {"ADMIN", "SUPERADMIN"},
    "fees.read": {"STUDENT", "PARENT", "ADMIN", "SUPERADMIN"},
    "users.manage": {"ADMIN", "SUPERADMIN"},
    "system.configure": {"SUPERADMIN"},
    "audit.read": {"ADMIN", "SUPERADMIN"},
    "reports.export": {"FACULTY", "ADMIN", "SUPERADMIN"},
}

def has_permission(role, permission):
    return role in PERMISSIONS.get(permission, set())

def require_permission(user, permission):
    if not getattr(user, "is_authenticated", False):
        raise PermissionDenied("Authentication is required.")
    if not has_permission(getattr(user, "role", ""), permission):
        raise PermissionDenied("Permission denied for this action.")
    return True

def permissions_for(role):
    return sorted(permission for permission, roles in PERMISSIONS.items() if role in roles)

def role_at_least(role, minimum):
    return ROLE_ORDER.get(role, 0) >= ROLE_ORDER.get(minimum, 10_000)

def validate_permission_matrix():
    invalid = []
    for permission, roles in PERMISSIONS.items():
        if not permission or not roles or roles - ROLE_ORDER.keys():
            invalid.append(permission)
    return invalid
