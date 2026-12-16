from django.urls import path
from . import views
urlpatterns=[path("attendance.csv",views.attendance_csv,name="attendance_csv"),path("results.csv",views.results_csv,name="results_csv")]
