"""Student support case prioritization and follow-up scheduling."""
from datetime import date, timedelta
from django.core.exceptions import ValidationError

PRIORITY_WEIGHT = {"LOW": 1, "NORMAL": 2, "HIGH": 3, "URGENT": 4}

def support_priority(*, attendance_rate, assessment_average, wellbeing_flag=False):
    score = 0
    if attendance_rate < 60: score += 3
    elif attendance_rate < 75: score += 2
    if assessment_average < 35: score += 3
    elif assessment_average < 50: score += 2
    if wellbeing_flag: score += 4
    return "URGENT" if score >= 7 else "HIGH" if score >= 5 else "NORMAL" if score >= 2 else "LOW"

def next_follow_up(opened_on, priority):
    days = {"URGENT": 1, "HIGH": 3, "NORMAL": 7, "LOW": 14}
    if priority not in days:
        raise ValidationError("Unknown support priority.")
    return opened_on + timedelta(days=days[priority])

def overdue_cases(cases, as_of=None):
    as_of = as_of or date.today()
    return [case for case in cases if not case.get("closed") and case.get("follow_up_on") < as_of]

def support_case_summary(cases):
    result = {priority: 0 for priority in PRIORITY_WEIGHT}
    for case in cases:
        priority = case.get("priority", "NORMAL")
        if priority in result: result[priority] += 1
    result["total"] = sum(result.values())
    return result
