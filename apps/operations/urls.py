from django.urls import path
from . import views
urlpatterns=[path("fees/",views.fees,name="fees"),path("fees/new/",views.create_invoice,name="create_invoice"),
 path("library/",views.books,name="books"),path("library/add/",views.add_book,name="add_book"),
 path("notices/",views.notices,name="notices"),path("timetable/",views.timetable,name="timetable")]
