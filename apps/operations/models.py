from django.conf import settings
from django.db import models
from django.core.validators import MinValueValidator
from apps.academics.models import Student,Subject
class FeeInvoice(models.Model):
 student=models.ForeignKey(Student,on_delete=models.CASCADE,related_name="invoices")
 title=models.CharField(max_length=100)
 amount=models.DecimalField(max_digits=10,decimal_places=2,validators=[MinValueValidator(0)])
 due_date=models.DateField()
 created_at=models.DateTimeField(auto_now_add=True)
 @property
 def paid_amount(self): return sum((p.amount for p in self.payments.all()),start=0)
 @property
 def balance(self): return max(self.amount-self.paid_amount,0)
class FeePayment(models.Model):
 invoice=models.ForeignKey(FeeInvoice,on_delete=models.CASCADE,related_name="payments")
 amount=models.DecimalField(max_digits=10,decimal_places=2,validators=[MinValueValidator(0.01)])
 paid_on=models.DateField()
 reference=models.CharField(max_length=60,blank=True)
 received_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
class Classroom(models.Model):
 name=models.CharField(max_length=40,unique=True)
 capacity=models.PositiveSmallIntegerField(default=60)
 is_lab=models.BooleanField(default=False)
 def __str__(self): return self.name
class TimetableEntry(models.Model):
 DAYS=[(i,d) for i,d in enumerate(["Monday","Tuesday","Wednesday","Thursday","Friday","Saturday"])]
 subject=models.ForeignKey(Subject,on_delete=models.CASCADE)
 classroom=models.ForeignKey(Classroom,on_delete=models.PROTECT)
 day=models.PositiveSmallIntegerField(choices=DAYS)
 starts_at=models.TimeField()
 ends_at=models.TimeField()
 semester=models.ForeignKey("academics.Semester",on_delete=models.CASCADE)
 class Meta: indexes=[models.Index(fields=["day","starts_at"])]
 def clean(self):
  from django.core.exceptions import ValidationError
  from django.db.models import Q
  clash=TimetableEntry.objects.filter(day=self.day,starts_at__lt=self.ends_at,ends_at__gt=self.starts_at).exclude(pk=self.pk)
  if clash.filter(Q(classroom=self.classroom)|Q(subject__faculty=self.subject.faculty)|Q(semester=self.semester)).exists():
   raise ValidationError("Scheduling conflict: room, faculty or semester is already allocated.")
class Book(models.Model):
 isbn=models.CharField(max_length=20,unique=True)
 title=models.CharField(max_length=200)
 author=models.CharField(max_length=120)
 total_copies=models.PositiveSmallIntegerField(default=1)
 available_copies=models.PositiveSmallIntegerField(default=1)
 def __str__(self): return self.title
class BookLoan(models.Model):
 book=models.ForeignKey(Book,on_delete=models.PROTECT)
 student=models.ForeignKey(Student,on_delete=models.CASCADE)
 issued_on=models.DateField()
 due_on=models.DateField()
 returned_on=models.DateField(null=True,blank=True)
 fine_per_day=models.DecimalField(max_digits=6,decimal_places=2,default=2)
 @property
 def fine(self):
  from datetime import date
  end=self.returned_on or date.today()
  return max((end-self.due_on).days,0)*self.fine_per_day
class Notice(models.Model):
 title=models.CharField(max_length=160)
 message=models.TextField()
 audience=models.CharField(max_length=20,default="ALL")
 created_by=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.PROTECT)
 created_at=models.DateTimeField(auto_now_add=True)
class Message(models.Model):
 sender=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name="sent_messages")
 recipient=models.ForeignKey(settings.AUTH_USER_MODEL,on_delete=models.CASCADE,related_name="received_messages")
 subject=models.CharField(max_length=160)
 body=models.TextField()
 sent_at=models.DateTimeField(auto_now_add=True)
 read_at=models.DateTimeField(null=True,blank=True)
class AuditLog(models.Model):
 actor=models.ForeignKey(settings.AUTH_USER_MODEL,null=True,on_delete=models.SET_NULL)
 action=models.CharField(max_length=120)
 detail=models.TextField(blank=True)
 created_at=models.DateTimeField(auto_now_add=True)
