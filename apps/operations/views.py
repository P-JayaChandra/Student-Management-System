from django.contrib.auth.decorators import login_required
from django.shortcuts import render,redirect
from django.contrib import messages
from .models import FeeInvoice,FeePayment,Book,BookLoan,Notice,TimetableEntry
from .forms import FeeInvoiceForm,FeePaymentForm,BookForm,BookLoanForm,NoticeForm
@login_required
def fees(request):
    invoices=FeeInvoice.objects.select_related("student","student__user").prefetch_related("payments")
    if request.user.role=="STUDENT": invoices=invoices.filter(student__user=request.user)
    return render(request,"operations/fees.html",{"invoices":invoices})
@login_required
def create_invoice(request):
    form=FeeInvoiceForm(request.POST or None)
    if request.method=="POST" and form.is_valid(): form.save(); messages.success(request,"Invoice created."); return redirect("fees")
    return render(request,"operations/form.html",{"form":form,"heading":"Create fee invoice"})
@login_required
def books(request):
    return render(request,"operations/books.html",{"books":Book.objects.all()})
@login_required
def add_book(request):
    form=BookForm(request.POST or None)
    if request.method=="POST" and form.is_valid(): form.save(); messages.success(request,"Book added."); return redirect("books")
    return render(request,"operations/form.html",{"form":form,"heading":"Add library book"})
@login_required
def notices(request):
    form=NoticeForm(request.POST or None)
    if request.method=="POST" and form.is_valid():
        item=form.save(commit=False); item.created_by=request.user; item.save(); messages.success(request,"Announcement published."); return redirect("notices")
    return render(request,"operations/notices.html",{"form":form,"items":Notice.objects.order_by("-created_at")})
@login_required
def timetable(request):
    return render(request,"operations/timetable.html",{"entries":TimetableEntry.objects.select_related("subject","classroom","semester").order_by("day","starts_at")})
