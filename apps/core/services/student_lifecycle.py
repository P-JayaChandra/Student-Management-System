"""Student lifecycle transitions and record completeness rules."""
from datetime import date
from django.core.exceptions import ValidationError

LIFECYCLE = {
    "APPLICANT": {"ADMITTED", "REJECTED"},
    "ADMITTED": {"ENROLLED", "WITHDRAWN"},
    "ENROLLED": {"ON_LEAVE", "SUSPENDED", "GRADUATED", "WITHDRAWN"},
    "ON_LEAVE": {"ENROLLED", "WITHDRAWN"},
    "SUSPENDED": {"ENROLLED", "WITHDRAWN"},
    "GRADUATED": set(),
    "REJECTED": set(),
    "WITHDRAWN": set(),
}

def validate_lifecycle_transition(current, target):
    if target not in LIFECYCLE.get(current, set()):
        raise ValidationError(f"Lifecycle transition {current} -> {target} is not permitted.")
    return target

def lifecycle_options(current):
    return sorted(LIFECYCLE.get(current, set()))

def student_record_completeness(record):
    required = ("roll_number", "department", "course", "semester", "admission_date")
    completed = [field for field in required if record.get(field) not in (None, "")]
    missing = [field for field in required if field not in completed]
    return {"completed": completed, "missing": missing,
            "percentage": round(len(completed) * 100 / len(required), 2)}

def graduation_eligibility(*, credits_earned, credits_required, pending_dues,
                           pending_examinations, disciplinary_hold=False):
    reasons = []
    if credits_earned < credits_required: reasons.append("CREDIT_REQUIREMENT_PENDING")
    if pending_dues: reasons.append("FINANCIAL_DUES_PENDING")
    if pending_examinations: reasons.append("EXAMINATIONS_PENDING")
    if disciplinary_hold: reasons.append("DISCIPLINARY_HOLD")
    return {"eligible": not reasons, "reasons": reasons}

def calculate_year_of_study(semester_number):
    if semester_number < 1:
        raise ValidationError("Semester number must be positive.")
    return (semester_number + 1) // 2
