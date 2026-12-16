from django.urls import path
from . import views
urlpatterns=[path("students/",views.students,name="students"),path("students/add/",views.student_add,name="student_add"),
 path("attendance/",views.attendance,name="attendance"),path("results/",views.results,name="results")]
