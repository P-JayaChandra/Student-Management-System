from django.contrib import admin
from .models import FeeInvoice,FeePayment,Classroom,TimetableEntry,Book,BookLoan,Notice,Message,AuditLog
for model in [FeeInvoice,FeePayment,Classroom,TimetableEntry,Book,BookLoan,Notice,Message,AuditLog]:
 admin.site.register(model)
