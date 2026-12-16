from django.contrib.auth.decorators import login_required
from django.shortcuts import render,redirect
from django.db.models import Count
from apps.academics.models import Student,Faculty,Attendance,Mark,Department
from apps.operations.models import FeeInvoice,Book,Notice
def home(request):
    if request.user.is_authenticated: return redirect("dashboard")
    return render(request,"home.html")
@login_required
def dashboard(request):
    role=request.user.role
    context={"role":role,"student_count":Student.objects.count(),"faculty_count":Faculty.objects.count(),
      "department_count":Department.objects.count(),"attendance_count":Attendance.objects.count(),
      "book_count":Book.objects.count(),"notices":Notice.objects.order_by("-created_at")[:5]}
    if role=="STUDENT":
        student=Student.objects.filter(user=request.user).first()
        context["student"]=student
        if student:
            context["attendance_pct"]=Attendance.percentage(student)
            context["marks"]=Mark.objects.filter(student=student).select_related("examination")[:5]
            context["invoices"]=FeeInvoice.objects.filter(student=student).prefetch_related("payments")
    return render(request,"dashboard.html",context)
