"""Examination validation, grading, SGPA and CGPA calculations."""
from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from django.core.exceptions import ValidationError
from apps.academics.models import Mark, Examination

GRADE_POINTS = ((90, "O", 10), (80, "A+", 9), (70, "A", 8),
                (60, "B+", 7), (50, "B", 6), (40, "C", 5), (0, "F", 0))

def grade_for_percentage(value):
    for threshold, grade, points in GRADE_POINTS:
        if value >= threshold:
            return grade, points
    return "F", 0

def validate_score(examination, score):
    score = Decimal(str(score))
    if score < 0 or score > examination.max_marks:
        raise ValidationError(f"Score must be between 0 and {examination.max_marks}.")
    return score

@transaction.atomic
def record_mark(*, examination, student, score):
    score = validate_score(examination, score)
    mark, _ = Mark.objects.update_or_create(
        examination=examination, student=student, defaults={"score": score})
    return mark

def result_for_mark(mark):
    percent = Decimal(mark.score) * Decimal(100) / Decimal(mark.examination.max_marks)
    grade, points = grade_for_percentage(float(percent))
    return {"score": mark.score, "percentage": percent.quantize(Decimal("0.01")),
            "grade": grade, "grade_points": points,
            "passed": mark.score >= mark.examination.pass_marks}

def semester_gpa(marks):
    weighted, credits = Decimal("0"), Decimal("0")
    for mark in marks:
        subject = mark.examination.subject
        result = result_for_mark(mark)
        credit = Decimal(subject.credits)
        weighted += Decimal(result["grade_points"]) * credit
        credits += credit
    return (weighted / credits).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if credits else Decimal("0")

def student_result_sheet(student, semester):
    marks = list(Mark.objects.filter(student=student, examination__semester=semester)
                 .select_related("examination", "examination__subject"))
    rows = [{"subject": m.examination.subject, **result_for_mark(m)} for m in marks]
    return {"student": student, "semester": semester, "subjects": rows,
            "sgpa": semester_gpa(marks), "total_subjects": len(rows),
            "passed_subjects": sum(row["passed"] for row in rows)}
