"""Internal communication validation and audience resolution."""
from django.core.exceptions import ValidationError

AUDIENCES = {"ALL", "STUDENTS", "FACULTY", "PARENTS", "DEPARTMENT", "COURSE"}
MAX_SUBJECT_LENGTH = 160
MAX_BODY_LENGTH = 12000

def validate_message(subject, body, audience):
    errors = {}
    if not subject or len(subject.strip()) > MAX_SUBJECT_LENGTH:
        errors["subject"] = "Subject is required and must be at most 160 characters."
    if not body or len(body.strip()) > MAX_BODY_LENGTH:
        errors["body"] = "Message body is required and must be at most 12000 characters."
    if audience not in AUDIENCES:
        errors["audience"] = "Unsupported audience."
    if errors:
        raise ValidationError(errors)
    return True

def resolve_audience(users, audience, department_id=None, course_id=None):
    if audience == "ALL": return list(users)
    if audience == "STUDENTS": return [u for u in users if u.role == "STUDENT"]
    if audience == "FACULTY": return [u for u in users if u.role == "FACULTY"]
    if audience == "PARENTS": return [u for u in users if u.role == "PARENT"]
    if audience == "DEPARTMENT":
        return [u for u in users if getattr(getattr(u, "student_record", None), "department_id", None) == department_id]
    if audience == "COURSE":
        return [u for u in users if getattr(getattr(u, "student_record", None), "course_id", None) == course_id]
    raise ValidationError("Unsupported audience.")

def chunk_recipients(recipients, size=100):
    if size < 1:
        raise ValueError("Chunk size must be positive.")
    for start in range(0, len(recipients), size):
        yield recipients[start:start + size]
