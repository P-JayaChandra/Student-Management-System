"""Admission, enrollment, promotion, transfer and graduation workflows."""
from django.db import transaction
from django.core.exceptions import ValidationError
from django.utils import timezone
from apps.academics.models import Student, Course, Semester, Department

def validate_admission(data):
    required = ("roll_number", "department", "course", "semester", "admission_date")
    missing = [field for field in required if not data.get(field)]
    if missing:
        raise ValidationError({field: "This field is required." for field in missing})
    if Student.objects.filter(roll_number=data["roll_number"]).exists():
        raise ValidationError({"roll_number": "This roll number is already registered."})
    course = data["course"]
    semester = data["semester"]
    if semester.course_id != course.pk:
        raise ValidationError({"semester": "Semester does not belong to the selected course."})
    if course.department_id != data["department"].pk:
        raise ValidationError({"department": "Course and department do not match."})
    return True

@transaction.atomic
def register_student(*, user, roll_number, department, course, semester, admission_date, **extra):
    payload = dict(roll_number=roll_number, department=department, course=course,
                   semester=semester, admission_date=admission_date)
    validate_admission(payload)
    return Student.objects.create(user=user, **payload, **extra)

@transaction.atomic
def promote_student(student, next_semester):
    if not student.active:
        raise ValidationError("Inactive students cannot be promoted.")
    if next_semester.course_id != student.course_id:
        raise ValidationError("A student cannot be promoted into another course.")
    if next_semester.number <= student.semester.number:
        raise ValidationError("Promotion must move to a higher semester.")
    student.semester = next_semester
    student.save(update_fields=["semester"])
    return student

@transaction.atomic
def transfer_student(student, *, department, course, semester, reason):
    if not reason or not reason.strip():
        raise ValidationError("A transfer reason is required.")
    if semester.course_id != course.pk or course.department_id != department.pk:
        raise ValidationError("The selected academic structure is inconsistent.")
    student.department, student.course, student.semester = department, course, semester
    student.save(update_fields=["department", "course", "semester"])
    return student

@transaction.atomic
def graduate_student(student):
    if not student.active:
        raise ValidationError("Student is already inactive.")
    student.active = False
    student.save(update_fields=["active"])
    return student
