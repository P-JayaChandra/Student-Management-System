"""Public facade for extended ASMS domain operations.

Import domain modules explicitly to keep dependencies visible and avoid
implicit model writes from utility functions.
"""
from importlib import import_module

DOMAINS = (
    "admissions", "academics", "attendance", "assessments", "fees",
    "timetable", "library", "transport", "hostel", "placements",
    "faculty", "parents", "notifications", "documents", "inventory",
    "events", "grievances", "scholarships",
)


def get_domain_operations(domain: str):
    """Resolve a supported domain operation module by its stable name."""
    normalized = str(domain).strip().lower()
    if normalized not in DOMAINS:
        raise LookupError(f"Unsupported ASMS domain: {domain}")
    return import_module(f"apps.core.services.extended.{normalized}_operations")


def list_domain_operations():
    """Return supported domain names in deterministic order."""
    return tuple(sorted(DOMAINS))
