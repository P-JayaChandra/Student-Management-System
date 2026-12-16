from django.test import TestCase
from django.contrib.auth import get_user_model
class AccountTests(TestCase):
 def test_default_role_is_student(self):
  user=get_user_model().objects.create_user(username="learner",password="TestPass123!")
  self.assertEqual(user.role,"STUDENT")
