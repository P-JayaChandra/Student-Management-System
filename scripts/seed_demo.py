import os
os.environ.setdefault("DJANGO_SETTINGS_MODULE","config.settings")
import django
django.setup()
from django.contrib.auth import get_user_model
from apps.academics.models import Department,AcademicYear,Course,Semester
U=get_user_model()
admin,created=U.objects.get_or_create(username="asmsadmin",defaults={"email":"admin@example.local","role":"ADMIN","is_staff":True,"is_superuser":True})
if created: admin.set_password("ChangeMe123!"); admin.save()
dept,_=Department.objects.get_or_create(code="CSE",defaults={"name":"Computer Science and Engineering"})
year,_=AcademicYear.objects.get_or_create(label="2026-27",defaults={"starts_on":"2026-06-01","ends_on":"2027-05-31","active":True})
course,_=Course.objects.get_or_create(code="BTECH-CSE",defaults={"name":"B.Tech Computer Science","department":dept})
Semester.objects.get_or_create(course=course,number=1,academic_year=year)
print("Demo administrator: asmsadmin / ChangeMe123! (change immediately)")
