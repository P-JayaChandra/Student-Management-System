"""Local fee ledger with transactional receipts and overdue tracking."""
from decimal import Decimal
from django.db import transaction
from django.core.exceptions import ValidationError
from django.utils import timezone
from apps.operations.models import FeeInvoice, FeePayment

@transaction.atomic
def collect_payment(*, invoice, amount, paid_on, received_by, reference=""):
    amount = Decimal(str(amount))
    if amount <= 0:
        raise ValidationError("Payment amount must be greater than zero.")
    invoice = FeeInvoice.objects.select_for_update().get(pk=invoice.pk)
    balance = Decimal(str(invoice.balance))
    if amount > balance:
        raise ValidationError("Payment cannot exceed the outstanding balance.")
    return FeePayment.objects.create(invoice=invoice, amount=amount, paid_on=paid_on,
                                     received_by=received_by, reference=reference)

def invoice_statement(invoice):
    payments = list(invoice.payments.order_by("paid_on", "pk"))
    paid = sum((Decimal(p.amount) for p in payments), Decimal("0"))
    return {"invoice": invoice, "payments": payments, "paid": paid,
            "balance": max(Decimal(invoice.amount) - paid, Decimal("0")),
            "is_settled": paid >= Decimal(invoice.amount)}

def overdue_invoices(as_of=None):
    as_of = as_of or timezone.localdate()
    return [invoice for invoice in FeeInvoice.objects.select_related("student")
            .prefetch_related("payments")
            if invoice.due_date < as_of and invoice.balance > 0]

def student_fee_position(student):
    invoices = list(FeeInvoice.objects.filter(student=student).prefetch_related("payments"))
    total = sum((Decimal(i.amount) for i in invoices), Decimal("0"))
    paid = sum((Decimal(i.paid_amount) for i in invoices), Decimal("0"))
    return {"invoices": invoices, "total": total, "paid": paid,
            "balance": max(total - paid, Decimal("0"))}
