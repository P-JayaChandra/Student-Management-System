from django.contrib import admin
from django.urls import path, include
from apps.portals import views
urlpatterns = [
 path("admin/", admin.site.urls), path("", views.home, name="home"),
 path("accounts/", include("apps.accounts.urls")),
 path("dashboard/", views.dashboard, name="dashboard"),
 path("academics/", include("apps.academics.urls")),
 path("operations/", include("apps.operations.urls")),
 path("reports/", include("apps.reports.urls")),
]
