"""Role-aware dashboard data aggregation."""
from django.db.models import Count, Avg
from apps.academics.models import Student, Faculty, Attendance, Mark
from apps.operations.models import FeeInvoice, BookLoan, Notice

def administrator_dashboard():
    return {
        "active_students": Student.objects.filter(active=True).count(),
        "faculty": Faculty.objects.count(),
        "attendance_sessions": Attendance.objects.count(),
        "marks_recorded": Mark.objects.count(),
        "unreturned_books": BookLoan.objects.filter(returned_on__isnull=True).count(),
        "announcements": Notice.objects.count(),
        "department_enrollment": list(Student.objects.filter(active=True)
            .values("department__name").annotate(total=Count("id")).order_by("department__name")),
    }

def student_dashboard(student):
    marks = Mark.objects.filter(student=student).select_related("examination")
    invoices = FeeInvoice.objects.filter(student=student).prefetch_related("payments")
    attendance = Attendance.objects.filter(student=student)
    total = attendance.count()
    present = attendance.filter(present=True).count()
    return {
        "attendance_percentage": round(present * 100 / total, 2) if total else 0,
        "recent_marks": marks.order_by("-id")[:10],
        "fee_invoices": invoices.order_by("-created_at")[:10],
        "unpaid_balance": sum((invoice.balance for invoice in invoices), 0),
    }

def faculty_dashboard(faculty):
    from apps.academics.models import Subject
    subjects = Subject.objects.filter(faculty=faculty.user).select_related("semester")
    return {"subjects": subjects, "subject_count": subjects.count(),
            "recent_attendance": Attendance.objects.filter(subject__in=subjects).order_by("-date")[:20]}
