from django import forms
from .models import FeeInvoice,FeePayment,Book,BookLoan,Notice
class FeeInvoiceForm(forms.ModelForm):
 class Meta: model=FeeInvoice; fields=["student","title","amount","due_date"]; widgets={"due_date":forms.DateInput(attrs={"type":"date"})}
class FeePaymentForm(forms.ModelForm):
 class Meta: model=FeePayment; fields=["invoice","amount","paid_on","reference"]; widgets={"paid_on":forms.DateInput(attrs={"type":"date"})}
class BookForm(forms.ModelForm):
 class Meta: model=Book; fields=["isbn","title","author","total_copies","available_copies"]
class BookLoanForm(forms.ModelForm):
 class Meta: model=BookLoan; fields=["book","student","issued_on","due_on"]; widgets={"issued_on":forms.DateInput(attrs={"type":"date"}),"due_on":forms.DateInput(attrs={"type":"date"})}
class NoticeForm(forms.ModelForm):
 class Meta: model=Notice; fields=["title","message","audience"]
