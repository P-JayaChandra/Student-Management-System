from datetime import date, timedelta
from decimal import Decimal
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from apps.academics.models import AcademicYear, Course, Department, Semester, Student, Subject
from .forms import BookForm, FeeInvoiceForm, NoticeForm
from .models import AuditLog, Book, BookLoan, Classroom, FeeInvoice, FeePayment, Message, Notice, TimetableEntry
from .utils import calculate_overdue_days, invoice_status


class OperationsBaseMixin:
    def _create_academic_context(self):
        User = get_user_model()
        self.staff = User.objects.create_user(username="staff1", password="TestPass123!", role="ADMIN")
        self.student_user = User.objects.create_user(username="stud1", password="TestPass123!", role="STUDENT")
        self.dept = Department.objects.create(code="CSE", name="Computer Science")
        self.year = AcademicYear.objects.create(label="2026-27", starts_on=date(2026, 6, 1), ends_on=date(2027, 5, 31))
        self.course = Course.objects.create(code="CSE-BT", name="B.Tech CSE", department=self.dept)
        self.sem = Semester.objects.create(course=self.course, number=1, academic_year=self.year)
        self.subject = Subject.objects.create(semester=self.sem, code="CS101", name="Programming", faculty=self.staff)
        self.student = Student.objects.create(user=self.student_user, roll_number="CSE001", department=self.dept, course=self.course, semester=self.sem, admission_date=date(2026, 6, 1))


class FeeModelTests(OperationsBaseMixin, TestCase):
    def setUp(self):
        self._create_academic_context()

    def test_invoice_paid_and_balance_properties(self):
        inv = FeeInvoice.objects.create(student=self.student, title="Tuition", amount=Decimal("50000.00"), due_date=date(2026, 7, 15))
        self.assertEqual(inv.paid_amount, 0)
        self.assertEqual(inv.balance, Decimal("50000.00"))
        FeePayment.objects.create(invoice=inv, amount=Decimal("20000.00"), paid_on=date(2026, 7, 10), reference="TXN1", received_by=self.staff)
        self.assertEqual(inv.paid_amount, Decimal("20000.00"))
        self.assertEqual(inv.balance, Decimal("30000.00"))
class TimetableConflictTests(OperationsBaseMixin, TestCase):
    def setUp(self):
        self._create_academic_context()
        self.room = Classroom.objects.create(name="LH-101", capacity=60)
        TimetableEntry.objects.create(
            subject=self.subject,
            classroom=self.room,
            day=0,
            starts_at="09:00",
            ends_at="10:00",
            semester=self.sem,
        )

    def test_overlapping_room_raises_validation_error(self):
        entry = TimetableEntry(
            subject=self.subject,
            classroom=self.room,
            day=0,
            starts_at="09:30",
            ends_at="10:30",
            semester=self.sem,
        )
        with self.assertRaises(ValidationError):
            entry.clean()
class LibraryLoanTests(OperationsBaseMixin, TestCase):
    def setUp(self):
        self._create_academic_context()
        self.book = Book.objects.create(isbn="978-0131103627", title="C Programming", author="Kernighan & Ritchie", total_copies=3, available_copies=3)

    def test_returned_late_fine_calculation(self):
        due = date(2026, 8, 10)
        loan = BookLoan.objects.create(book=self.book, student=self.student, issued_on=date(2026, 8, 1), due_on=due, returned_on=due + timedelta(days=5))
        self.assertEqual(loan.fine, Decimal("10.00"))

    def test_returned_on_time_has_zero_fine(self):
        due = date(2026, 8, 10)
        loan = BookLoan.objects.create(book=self.book, student=self.student, issued_on=date(2026, 8, 1), due_on=due, returned_on=due)
        self.assertEqual(loan.fine, 0)
class OperationsViewTests(OperationsBaseMixin, TestCase):
    def setUp(self):
        self._create_academic_context()
        self.client.force_login(self.staff)

    def test_operations_pages_render_for_authenticated_user(self):
        for url_name in ("fees", "books", "notices", "timetable"):
            resp = self.client.get(reverse(url_name))
            self.assertEqual(resp.status_code, 200)

    def test_student_only_sees_own_invoices(self):
        User = get_user_model()
        other_u = User.objects.create_user(username="stud2", password="TestPass123!", role="STUDENT")
        other_s = Student.objects.create(user=other_u, roll_number="CSE002", department=self.dept, course=self.course, semester=self.sem, admission_date=date(2026, 6, 1))
        FeeInvoice.objects.create(student=self.student, title="Own Fee", amount=Decimal("100.00"), due_date=date(2026, 8, 1))
        FeeInvoice.objects.create(student=other_s, title="Other Fee", amount=Decimal("200.00"), due_date=date(2026, 8, 1))
        self.client.force_login(self.student_user)
        resp = self.client.get(reverse("fees"))
        self.assertContains(resp, "Own Fee")
        self.assertNotContains(resp, "Other Fee")
class OperationsFormTests(OperationsBaseMixin, TestCase):
    def setUp(self):
        self._create_academic_context()

    def test_valid_fee_invoice_and_book_forms(self):
        inv_form = FeeInvoiceForm(data={"student": self.student.pk, "title": "Lab Fee", "amount": "1500.00", "due_date": "2026-09-01"})
        self.assertTrue(inv_form.is_valid())
        book_form = BookForm(data={"isbn": "978-0201633610", "title": "Design Patterns", "author": "Gamma", "total_copies": 2, "available_copies": 2})
        self.assertTrue(book_form.is_valid())
        notice_form = NoticeForm(data={"title": "Orientation", "message": "Monday 9 AM", "audience": "ALL"})
        self.assertTrue(notice_form.is_valid())
class OperationsUtilsTests(TestCase):
    def test_calculate_overdue_days(self):
        self.assertEqual(calculate_overdue_days(date(2026, 8, 10), returned_on=date(2026, 8, 14)), 4)
        self.assertEqual(calculate_overdue_days(date(2026, 8, 10), returned_on=date(2026, 8, 8)), 0)

    def test_invoice_status(self):
        self.assertEqual(invoice_status(Decimal("100"), Decimal("100")), "PAID")
        self.assertEqual(invoice_status(Decimal("100"), Decimal("40")), "PARTIAL")
        self.assertEqual(invoice_status(Decimal("100"), Decimal("0")), "UNPAID")
class CommunicationAndAuditModelTests(OperationsBaseMixin, TestCase):
    def setUp(self):
        self._create_academic_context()

    def test_notice_message_and_audit_creation(self):
        notice = Notice.objects.create(title="Exam Schedule", message="Starts next week", created_by=self.staff)
        msg = Message.objects.create(sender=self.staff, recipient=self.student_user, subject="Welcome", body="Hello!")
        log = AuditLog.objects.create(actor=self.staff, action="CREATE_NOTICE", detail=notice.title)
        self.assertEqual(notice.audience, "ALL")
        self.assertIsNone(msg.read_at)
        self.assertEqual(log.action, "CREATE_NOTICE")
