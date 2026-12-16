"""Data quality checks for student, faculty, and academic master data."""
import re
from collections import Counter
from datetime import date

PHONE_PATTERN = re.compile(r"^[0-9+() .-]{7,20}$")
ROLL_PATTERN = re.compile(r"^[A-Za-z0-9/-]{3,24}$")
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

def normalize_whitespace(value):
    return " ".join(str(value or "").split())

def normalize_phone(value):
    return re.sub(r"[^0-9+]", "", str(value or ""))

def validate_phone(value):
    return bool(PHONE_PATTERN.fullmatch(normalize_whitespace(value)))

def validate_email(value):
    return bool(EMAIL_PATTERN.fullmatch(normalize_whitespace(value).lower()))

def validate_roll_number(value):
    return bool(ROLL_PATTERN.fullmatch(normalize_whitespace(value)))

def duplicate_values(values, normalizer=str.casefold):
    normalized = [normalizer(str(value).strip()) for value in values if value is not None]
    return sorted(value for value, count in Counter(normalized).items() if count > 1)

def missing_required_fields(row, required_fields):
    return [field for field in required_fields if row.get(field) in (None, "")]

def validate_date_of_birth(value, today=None, minimum_age=10, maximum_age=100):
    today = today or date.today()
    if not isinstance(value, date):
        return False
    years = today.year - value.year - ((today.month, today.day) < (value.month, value.day))
    return minimum_age <= years <= maximum_age

def inspect_student_record(row):
    issues = []
    if not validate_roll_number(row.get("roll_number", "")):
        issues.append("INVALID_ROLL_NUMBER")
    if not validate_email(row.get("email", "")):
        issues.append("INVALID_EMAIL")
    if row.get("phone") and not validate_phone(row["phone"]):
        issues.append("INVALID_PHONE")
    if missing_required_fields(row, ("first_name", "last_name", "department", "course")):
        issues.append("MISSING_REQUIRED_DATA")
    return issues

def quality_report(rows, validator):
    results = [{"row": index + 1, "issues": validator(row)} for index, row in enumerate(rows)]
    invalid = [item for item in results if item["issues"]]
    return {"total": len(results), "valid": len(results) - len(invalid),
            "invalid": len(invalid), "details": invalid}

def normalize_import_row(row):
    return {str(key).strip().lower(): normalize_whitespace(value) if isinstance(value, str) else value
            for key, value in row.items()}
