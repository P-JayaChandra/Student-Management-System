from django.test import TestCase
from django.contrib.auth import get_user_model
class AccountTests(TestCase):
 def test_default_role_is_student(self):
  user=get_user_model().objects.create_user(username="learner",password="TestPass123!")
  self.assertEqual(user.role,"STUDENT")
 def test_is_staff_role_helper(self):
  User = get_user_model()
  faculty = User.objects.create_user(username="fac1", password="TestPass123!", role="FACULTY")
  parent = User.objects.create_user(username="par1", password="TestPass123!", role="PARENT")
  self.assertTrue(faculty.is_staff_role())
  self.assertFalse(parent.is_staff_role())
