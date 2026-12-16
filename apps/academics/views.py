from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.shortcuts import render,redirect,get_object_or_404
from django.db.models import Q
from .models import Student,Faculty,Department,Subject,Attendance,Examination,Mark
from .forms import StudentForm,AttendanceForm,MarkForm
@login_required
def students(request):
    q=request.GET.get("q","")
    rows=Student.objects.select_related("user","department","course","semester")
    if q: rows=rows.filter(Q(roll_number__icontains=q)|Q(user__first_name__icontains=q)|Q(user__last_name__icontains=q))
    return render(request,"academics/students.html",{"students":rows,"q":q})
@login_required
def student_add(request):
    if request.method=="POST":
        form=StudentForm(request.POST)
        if form.is_valid(): form.save(); messages.success(request,"Student record saved."); return redirect("students")
    else: form=StudentForm()
    return render(request,"academics/form.html",{"form":form,"heading":"Register student"})
@login_required
def attendance(request):
    form=AttendanceForm(request.POST or None)
    if request.method=="POST" and form.is_valid():
        item=form.save(commit=False); item.marked_by=request.user; item.save()
        messages.success(request,"Attendance saved."); return redirect("attendance")
    return render(request,"academics/attendance.html",{"form":form,"records":Attendance.objects.select_related("student","subject").order_by("-date")[:100]})
@login_required
def results(request):
    qs=Mark.objects.select_related("student","examination","examination__subject").order_by("-id")
    if request.user.role=="STUDENT":
        qs=qs.filter(student__user=request.user)
    return render(request,"academics/results.html",{"marks":qs})
