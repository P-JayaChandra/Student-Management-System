"""Attendance eligibility, condonation, and session-level consistency rules."""
from decimal import Decimal
from django.core.exceptions import ValidationError

def percentage(present, conducted):
    if present < 0 or conducted < 0 or present > conducted:
        raise ValidationError("Attendance counts are inconsistent.")
    return Decimal("0") if conducted == 0 else (Decimal(present) * 100 / Decimal(conducted)).quantize(Decimal("0.01"))

def required_future_sessions(present, conducted, target=75):
    target = Decimal(str(target))
    if not 0 < target <= 100:
        raise ValidationError("Target percentage must be above zero and at most 100.")
    if present > conducted or present < 0:
        raise ValidationError("Attendance counts are inconsistent.")
    if Decimal(present) / max(Decimal(conducted), Decimal("1")) >= target / 100:
        return 0
    # Solve (present + x) / (conducted + x) >= target.
    numerator = target * conducted - Decimal(100) * present
    denominator = Decimal(100) - target
    return int((numerator / denominator).to_integral_value(rounding="ROUND_CEILING"))

def sessions_that_may_be_missed(present, conducted, target=75):
    target = Decimal(str(target))
    if conducted == 0:
        return 0
    current = percentage(present, conducted)
    if current < target:
        return 0
    return max(int((Decimal(present) * 100 / target - conducted).to_integral_value(rounding="ROUND_FLOOR")), 0)

def eligibility_status(present, conducted, minimum=75, condonation_allowed=False):
    rate = percentage(present, conducted)
    minimum = Decimal(str(minimum))
    if rate >= minimum:
        status = "ELIGIBLE"
    elif condonation_allowed:
        status = "REVIEW"
    else:
        status = "SHORTAGE"
    return {"percentage": rate, "minimum": minimum, "status": status}

def validate_attendance_sheet(rows):
    errors, seen = [], set()
    for index, row in enumerate(rows, 1):
        student_id = row.get("student_id")
        if not student_id:
            errors.append({"row": index, "code": "MISSING_STUDENT"})
        elif student_id in seen:
            errors.append({"row": index, "code": "DUPLICATE_STUDENT"})
        seen.add(student_id)
        if not isinstance(row.get("present"), bool):
            errors.append({"row": index, "code": "INVALID_STATUS"})
    return errors
