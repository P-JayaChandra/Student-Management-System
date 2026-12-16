from datetime import date
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from apps.academics.models import AcademicYear, Course, Department, Semester, Student
from apps.operations.models import FeeInvoice
from .utils import summarize_invoice_totals


class PortalViewTests(TestCase):
    def test_anonymous_home_renders_landing_page(self):
        resp = self.client.get(reverse("home"))
        self.assertEqual(resp.status_code, 200)

    def test_authenticated_home_redirects_to_dashboard(self):
        User = get_user_model()
        user = User.objects.create_user(username="adm", password="TestPass123!", role="ADMIN")
        self.client.force_login(user)
        resp = self.client.get(reverse("home"))
        self.assertRedirects(resp, reverse("dashboard"))
class StudentPortalContextTests(TestCase):
    def test_student_dashboard_includes_student_context(self):
        User = get_user_model()
        user = User.objects.create_user(username="s_portal", password="TestPass123!", role="STUDENT")
        dept = Department.objects.create(code="ME", name="Mechanical")
        year = AcademicYear.objects.create(label="2026-27", starts_on=date(2026, 6, 1), ends_on=date(2027, 5, 31))
        course = Course.objects.create(code="ME-BT", name="B.Tech ME", department=dept)
        sem = Semester.objects.create(course=course, number=1, academic_year=year)
        student = Student.objects.create(user=user, roll_number="ME001", department=dept, course=course, semester=sem, admission_date=date(2026, 6, 1))
        self.client.force_login(user)
        resp = self.client.get(reverse("dashboard"))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context["student"], student)
class PortalUtilsTests(TestCase):
    def test_summarize_invoice_totals(self):
        class FakeInv:
            def __init__(self, amount, paid_amount):
                self.amount = amount
                self.paid_amount = paid_amount
                self.balance = max(amount - paid_amount, 0)

        summary = summarize_invoice_totals([FakeInv(1000, 400), FakeInv(500, 500)])
        self.assertEqual(summary, {"billed": 1500.0, "paid": 900.0, "balance": 600.0})
