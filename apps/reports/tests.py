from datetime import date
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from apps.academics.models import AcademicYear, Attendance, Course, Department, Examination, Mark, Semester, Student, Subject
from .utils import sanitize_csv_cell


class ReportsCsvTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.admin = User.objects.create_user(username="rep_adm", password="TestPass123!", role="ADMIN")
        self.s_user = User.objects.create_user(username="rep_s1", first_name="Asha", last_name="Rao", password="TestPass123!", role="STUDENT")
        self.dept = Department.objects.create(code="IT", name="Information Technology")
        self.year = AcademicYear.objects.create(label="2026-27", starts_on=date(2026, 6, 1), ends_on=date(2027, 5, 31))
        self.course = Course.objects.create(code="IT-BT", name="B.Tech IT", department=self.dept)
        self.sem = Semester.objects.create(course=self.course, number=1, academic_year=self.year)
        self.subj = Subject.objects.create(semester=self.sem, code="IT101", name="Databases")
        self.student = Student.objects.create(user=self.s_user, roll_number="IT001", department=self.dept, course=self.course, semester=self.sem, admission_date=date(2026, 6, 1))
        Attendance.objects.create(student=self.student, subject=self.subj, date=date(2026, 7, 1), present=True, marked_by=self.admin)
        exam = Examination.objects.create(title="EndSem", semester=self.sem, subject=self.subj, exam_date=date(2026, 11, 1))
        Mark.objects.create(examination=exam, student=self.student, score=92)

    def test_attendance_csv_export(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse("attendance_csv"))
        self.assertEqual(resp.status_code, 200)
        self.assertIn("text/csv", resp["Content-Type"])
        self.assertIn("IT001", resp.content.decode())
