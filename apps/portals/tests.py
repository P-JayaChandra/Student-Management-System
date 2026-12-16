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
