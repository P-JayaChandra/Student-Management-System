from django.conf import settings
from django.db import models
from django.core.validators import MinValueValidator,MaxValueValidator
class Department(models.Model):
 code=models.CharField(max_length=12,unique=True)
 name=models.CharField(max_length=120)
 hod=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name="headed_departments")
 def __str__(self): return f"{self.code} - {self.name}"
class AcademicYear(models.Model):
 label=models.CharField(max_length=20,unique=True)
 starts_on=models.DateField()
 ends_on=models.DateField()
 active=models.BooleanField(default=False)
 def __str__(self): return self.label
class Course(models.Model):
 name=models.CharField(max_length=100)
 code=models.CharField(max_length=15,unique=True)
 department=models.ForeignKey(Department,on_delete=models.PROTECT,related_name="courses")
 duration_years=models.PositiveSmallIntegerField(default=4)
 def __str__(self): return self.name
class Semester(models.Model):
 course=models.ForeignKey(Course,on_delete=models.CASCADE,related_name="semesters")
 number=models.PositiveSmallIntegerField(validators=[MinValueValidator(1),MaxValueValidator(12)])
 academic_year=models.ForeignKey(AcademicYear,on_delete=models.PROTECT)
 class Meta: unique_together=("course","number","academic_year")
 def __str__(self): return f"{self.course.code} - Sem {self.number}"
class Subject(models.Model):
 semester=models.ForeignKey(Semester,on_delete=models.CASCADE,related_name="subjects")
 code=models.CharField(max_length=15,unique=True)
 name=models.CharField(max_length=120)
 credits=models.PositiveSmallIntegerField(default=3)
 faculty=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.SET_NULL,related_name="teaching_subjects")
 def __str__(self): return f"{self.code} - {self.name}"
class Student(models.Model):
 user=models.OneToOneField(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name="student_record")
 roll_number=models.CharField(max_length=24,unique=True)
 department=models.ForeignKey(Department,on_delete=models.PROTECT)
 course=models.ForeignKey(Course,on_delete=models.PROTECT)
 semester=models.ForeignKey(Semester,on_delete=models.PROTECT)
 admission_date=models.DateField()
 guardian_name=models.CharField(max_length=120,blank=True)
 guardian_phone=models.CharField(max_length=20,blank=True)
 date_of_birth=models.DateField(null=True,blank=True)
 address=models.TextField(blank=True)
 active=models.BooleanField(default=True)
 def __str__(self): return f"{self.roll_number} - {self.user.get_full_name() or self.user.username}"
class Faculty(models.Model):
 user=models.OneToOneField(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name="faculty_record")
 employee_id=models.CharField(max_length=20,unique=True)
 department=models.ForeignKey(Department,on_delete=models.PROTECT)
 designation=models.CharField(max_length=80,default="Assistant Professor")
 joined_on=models.DateField(null=True,blank=True)
 def __str__(self): return self.employee_id
class Attendance(models.Model):
 student=models.ForeignKey(Student,on_delete=models.CASCADE,related_name="attendance")
 subject=models.ForeignKey(Subject,on_delete=models.CASCADE)
 date=models.DateField()
 present=models.BooleanField(default=True)
 marked_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
 class Meta:
  constraints=[models.UniqueConstraint(fields=["student","subject","date"],name="unique_student_subject_day")]
  indexes=[models.Index(fields=["date","subject"])]
 @classmethod
 def percentage(cls,student,subject=None):
  qs=cls.objects.filter(student=student)
  if subject: qs=qs.filter(subject=subject)
  total=qs.count()
  return round(qs.filter(present=True).count()*100/total,2) if total else 0
class Examination(models.Model):
 title=models.CharField(max_length=120)
 semester=models.ForeignKey(Semester,on_delete=models.CASCADE)
 subject=models.ForeignKey(Subject,on_delete=models.CASCADE)
 exam_date=models.DateField()
 max_marks=models.PositiveSmallIntegerField(default=100)
 pass_marks=models.PositiveSmallIntegerField(default=35)
 def __str__(self): return self.title
class Mark(models.Model):
 examination=models.ForeignKey(Examination,on_delete=models.CASCADE,related_name="marks")
 student=models.ForeignKey(Student,on_delete=models.CASCADE)
 score=models.DecimalField(max_digits=6,decimal_places=2,validators=[MinValueValidator(0)])
 class Meta: unique_together=("examination","student")
 def grade(self):
  p=float(self.score)/self.examination.max_marks*100
  return "O" if p>=90 else "A+" if p>=80 else "A" if p>=70 else "B" if p>=60 else "C" if p>=50 else "F"
