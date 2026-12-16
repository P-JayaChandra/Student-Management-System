from datetime import date
from django.test import TestCase
from django.contrib.auth import get_user_model
from .models import Department,AcademicYear,Course,Semester,Subject,Student,Attendance,Examination,Mark
class AcademicTests(TestCase):
 def setUp(self):
  U=get_user_model()
  self.user=U.objects.create_user(username="s1",password="TestPass123!")
  self.dept=Department.objects.create(code="ECE",name="Electronics")
  self.year=AcademicYear.objects.create(label="2026-27",starts_on=date(2026,6,1),ends_on=date(2027,5,31))
  self.course=Course.objects.create(code="ECE-BT",name="B.Tech ECE",department=self.dept)
  self.sem=Semester.objects.create(course=self.course,number=1,academic_year=self.year)
  self.subject=Subject.objects.create(semester=self.sem,code="EC101",name="Circuits")
  self.student=Student.objects.create(user=self.user,roll_number="ECE001",department=self.dept,course=self.course,semester=self.sem,admission_date=date(2026,6,1))
 def test_attendance_percentage(self):
  Attendance.objects.create(student=self.student,subject=self.subject,date=date(2026,7,1),present=True,marked_by=self.user)
  Attendance.objects.create(student=self.student,subject=self.subject,date=date(2026,7,2),present=False,marked_by=self.user)
  self.assertEqual(Attendance.percentage(self.student),50)
 def test_grade(self):
  exam=Examination.objects.create(title="Mid",semester=self.sem,subject=self.subject,exam_date=date(2026,8,1),max_marks=100)
  mark=Mark.objects.create(examination=exam,student=self.student,score=86)
  self.assertEqual(mark.grade(),"A+")
 def test_grade_boundaries(self):
  exam = Examination.objects.create(title="Final", semester=self.sem, subject=self.subject, exam_date=date(2026, 11, 10), max_marks=100)
  for score, expected in [(95, "O"), (82, "A+"), (73, "A"), (64, "B"), (52, "C"), (30, "F")]:
   mark = Mark(examination=exam, student=self.student, score=score)
   self.assertEqual(mark.grade(), expected)
 def test_attendance_percentage_filtered_by_subject(self):
  other_subj = Subject.objects.create(semester=self.sem, code="EC102", name="Signals")
  Attendance.objects.create(student=self.student, subject=self.subject, date=date(2026, 7, 3), present=True, marked_by=self.user)
  Attendance.objects.create(student=self.student, subject=other_subj, date=date(2026, 7, 3), present=False, marked_by=self.user)
  self.assertEqual(Attendance.percentage(self.student, subject=self.subject), 100)
  self.assertEqual(Attendance.percentage(self.student, subject=other_subj), 0)
 def test_academics_views_render_for_authenticated_user(self):
  from django.urls import reverse
  self.client.force_login(self.user)
  for name in ("students", "attendance", "results"):
   resp = self.client.get(reverse(name))
   self.assertEqual(resp.status_code, 200)
 def test_academic_utils_helpers(self):
  from .utils import grade_to_point, meets_attendance_threshold
  self.assertEqual(grade_to_point("O"), 10)
  self.assertEqual(grade_to_point("F"), 0)
  self.assertTrue(meets_attendance_threshold(75.0))
  self.assertFalse(meets_attendance_threshold(74.9))
 def test_faculty_and_semester_string_representations(self):
  from .models import Faculty
  fac = Faculty.objects.create(user=self.user, employee_id="EMP001", department=self.dept)
  self.assertEqual(str(fac), "EMP001")
  self.assertEqual(str(self.sem), "ECE-BT - Sem 1")
 def test_attendance_and_mark_forms(self):
  from .forms import AttendanceForm, MarkForm
  att_form = AttendanceForm(data={"student": self.student.pk, "subject": self.subject.pk, "date": "2026-07-10", "present": True})
  self.assertTrue(att_form.is_valid())
  exam = Examination.objects.create(title="Quiz", semester=self.sem, subject=self.subject, exam_date=date(2026, 7, 20))
  mark_form = MarkForm(data={"examination": exam.pk, "student": self.student.pk, "score": "88.50"})
  self.assertTrue(mark_form.is_valid())
