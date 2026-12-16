from django.contrib import admin
from .models import *
for model in [Department,AcademicYear,Course,Semester,Subject,Student,Faculty,Attendance,Examination,Mark]:
 admin.site.register(model)
