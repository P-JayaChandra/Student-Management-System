"""Guardian access helpers. Linking is explicit and never inferred from names."""
from django.core.exceptions import PermissionDenied, ValidationError
from apps.academics.models import Student
from apps.accounts.models import User

def link_guardian_to_student(guardian, student, *, verified=False):
    if guardian.role != User.Role.PARENT:
        raise PermissionDenied("Only parent accounts can be linked as guardians.")
    if not verified:
        raise ValidationError("Guardian relationship must be verified by an administrator.")
    student.guardian_name = guardian.get_full_name()
    student.guardian_phone = guardian.phone
    student.save(update_fields=["guardian_name", "guardian_phone"])
    return student

def guardian_student_queryset(guardian):
    if guardian.role != User.Role.PARENT:
        raise PermissionDenied("Parent role required.")
    return Student.objects.filter(guardian_name=guardian.get_full_name(),
                                  guardian_phone=guardian.phone, active=True)

def can_view_student(guardian, student):
    return guardian_student_queryset(guardian).filter(pk=student.pk).exists()
