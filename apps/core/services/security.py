"""Role checks, safe redirect validation and audit event helpers."""
from urllib.parse import urlparse
from django.core.exceptions import PermissionDenied
from django.utils.http import url_has_allowed_host_and_scheme
from apps.operations.models import AuditLog

ROLE_HIERARCHY = {"STUDENT": 1, "PARENT": 1, "FACULTY": 2, "ADMIN": 3, "SUPERADMIN": 4}

def require_role(user, *roles):
    if not user.is_authenticated or user.role not in roles:
        raise PermissionDenied("You do not have permission to perform this action.")
    return True

def require_minimum_role(user, minimum):
    actual = ROLE_HIERARCHY.get(getattr(user, "role", ""), 0)
    required = ROLE_HIERARCHY.get(minimum, 99)
    if not user.is_authenticated or actual < required:
        raise PermissionDenied("Insufficient role privileges.")
    return True

def safe_next_url(request, candidate, fallback="/dashboard/"):
    if candidate and url_has_allowed_host_and_scheme(candidate, allowed_hosts={request.get_host()}):
        return candidate
    return fallback

def record_audit(*, actor, action, detail=""):
    if not action or len(action) > 120:
        raise ValueError("Audit action must contain 1 to 120 characters.")
    return AuditLog.objects.create(actor=actor, action=action, detail=detail[:4000])

def redact_sensitive_mapping(values):
    hidden = {"password", "password1", "password2", "token", "secret", "authorization"}
    return {key: ("[REDACTED]" if key.lower() in hidden else value)
            for key, value in values.items()}
