"""Admission eligibility, application scoring, and document checklist rules."""
from decimal import Decimal
from django.core.exceptions import ValidationError

REQUIRED_DOCUMENTS = {"PHOTO", "IDENTITY", "QUALIFICATION", "TRANSFER_CERTIFICATE"}

def validate_application(data):
    errors = {}
    for field in ("applicant_name", "email", "phone", "course_code"):
        if not data.get(field):
            errors[field] = "This field is required."
    if data.get("percentage") is not None and not 0 <= float(data["percentage"]) <= 100:
        errors["percentage"] = "Percentage must be between zero and one hundred."
    if errors:
        raise ValidationError(errors)
    return True

def document_checklist(submitted):
    submitted = set(submitted)
    return {"received": sorted(submitted & REQUIRED_DOCUMENTS),
            "missing": sorted(REQUIRED_DOCUMENTS - submitted),
            "complete": REQUIRED_DOCUMENTS <= submitted}

def merit_score(*, qualifying_percentage, entrance_score=0, interview_score=0,
                weights=(0.7, 0.2, 0.1)):
    values = [Decimal(str(qualifying_percentage)), Decimal(str(entrance_score)),
              Decimal(str(interview_score))]
    if any(value < 0 or value > 100 for value in values):
        raise ValidationError("All admission scores must be percentages.")
    if len(weights) != 3 or sum(weights) != 1:
        raise ValidationError("Admission weights must sum to one.")
    return sum(value * Decimal(str(weight)) for value, weight in zip(values, weights)).quantize(Decimal("0.01"))

def shortlist(applications, minimum_score):
    accepted = [item for item in applications if Decimal(str(item["score"])) >= Decimal(str(minimum_score))]
    return sorted(accepted, key=lambda item: (-Decimal(str(item["score"])), item["submitted_at"]))
