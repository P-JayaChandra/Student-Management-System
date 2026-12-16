"""Attendance calculations, shortage detection and controlled bulk marking."""
from collections import defaultdict
from django.db import transaction
from django.core.exceptions import ValidationError
from apps.academics.models import Attendance, Student, Subject

DEFAULT_MINIMUM = 75.0

def attendance_summary(student, subject=None):
    records = Attendance.objects.filter(student=student)
    if subject is not None:
        records = records.filter(subject=subject)
    total = records.count()
    present = records.filter(present=True).count()
    absent = total - present
    return {"total": total, "present": present, "absent": absent,
            "percentage": round(present * 100 / total, 2) if total else 0.0}

def identify_shortage(students=None, *, minimum=DEFAULT_MINIMUM, subject=None):
    if not 0 <= minimum <= 100:
        raise ValueError("minimum must be between 0 and 100")
    students = students if students is not None else Student.objects.filter(active=True)
    result = []
    for student in students:
        summary = attendance_summary(student, subject)
        if summary["total"] and summary["percentage"] < minimum:
            result.append({"student": student, **summary, "required": minimum})
    return result

@transaction.atomic
def mark_attendance(*, subject, date, rows, marked_by):
    """Create or update one attendance row per student for a class session."""
    student_ids = [int(row["student_id"]) for row in rows]
    if len(student_ids) != len(set(student_ids)):
        raise ValidationError("A student appears more than once in this attendance sheet.")
    students = {s.pk: s for s in Student.objects.filter(pk__in=student_ids, active=True)}
    if set(student_ids) != set(students):
        raise ValidationError("One or more students are missing or inactive.")
    saved = []
    for row in rows:
        item, _ = Attendance.objects.update_or_create(
            student=students[int(row["student_id"])], subject=subject, date=date,
            defaults={"present": bool(row["present"]), "marked_by": marked_by})
        saved.append(item)
    return saved

def attendance_by_month(student, year):
    grouped = defaultdict(lambda: {"sessions": 0, "present": 0})
    for record in Attendance.objects.filter(student=student, date__year=year):
        bucket = grouped[record.date.month]
        bucket["sessions"] += 1
        bucket["present"] += int(record.present)
    return {month: {**values, "percentage": round(values["present"] * 100 / values["sessions"], 2)}
            for month, values in sorted(grouped.items())}
