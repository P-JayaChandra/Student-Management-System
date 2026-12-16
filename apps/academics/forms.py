from django import forms
from .models import Student,Attendance,Mark
class StudentForm(forms.ModelForm):
 class Meta:
  model=Student
  fields="user roll_number department course semester admission_date guardian_name guardian_phone date_of_birth address active".split()
  widgets={"admission_date":forms.DateInput(attrs={"type":"date"}),"date_of_birth":forms.DateInput(attrs={"type":"date"})}
class AttendanceForm(forms.ModelForm):
 class Meta:
  model=Attendance
  fields=["student","subject","date","present"]
  widgets={"date":forms.DateInput(attrs={"type":"date"})}
class MarkForm(forms.ModelForm):
 class Meta:
  model=Mark
  fields=["examination","student","score"]
