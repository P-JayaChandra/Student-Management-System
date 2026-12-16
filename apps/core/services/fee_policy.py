"""Fee plan calculations, installment schedules, concessions, and ageing."""
from decimal import Decimal, ROUND_HALF_UP
from datetime import date, timedelta
from django.core.exceptions import ValidationError

CENT = Decimal("0.01")

def money(value):
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)

def calculate_installments(total, count, first_due, interval_days=30):
    total = money(total)
    if total < 0 or count < 1 or interval_days < 1:
        raise ValidationError("Fee amount, installment count, and interval are invalid.")
    base = (total / count).quantize(CENT, rounding=ROUND_HALF_UP)
    amounts = [base] * count
    amounts[-1] += total - sum(amounts)
    return [{"number": index + 1, "amount": amount,
             "due_date": first_due + timedelta(days=interval_days * index)}
            for index, amount in enumerate(amounts)]

def apply_concession(amount, percentage=0, fixed=0):
    amount, percentage, fixed = money(amount), Decimal(str(percentage)), money(fixed)
    if amount < 0 or not 0 <= percentage <= 100 or fixed < 0:
        raise ValidationError("Invalid concession parameters.")
    discount = min(amount, money(amount * percentage / 100) + fixed)
    return {"gross": amount, "discount": discount, "net": amount - discount}

def allocate_payment(amount, balances):
    remaining = money(amount)
    if remaining < 0:
        raise ValidationError("Payment cannot be negative.")
    allocations = []
    for item in sorted(balances, key=lambda value: (value["due_date"], value["id"])):
        balance = money(item["balance"])
        if balance <= 0 or remaining <= 0:
            continue
        applied = min(balance, remaining)
        allocations.append({"invoice_id": item["id"], "amount": applied})
        remaining -= applied
    return {"allocations": allocations, "unallocated": remaining}

def ageing_bucket(due_date, as_of=None):
    as_of = as_of or date.today()
    days = max((as_of - due_date).days, 0)
    if days == 0: return "CURRENT"
    if days <= 30: return "1_30"
    if days <= 60: return "31_60"
    if days <= 90: return "61_90"
    return "OVER_90"

def fee_collection_summary(invoices):
    result = {"invoice_count": 0, "billed": Decimal("0"), "collected": Decimal("0"), "outstanding": Decimal("0")}
    for invoice in invoices:
        billed, paid = money(invoice["amount"]), money(invoice["paid"])
        result["invoice_count"] += 1
        result["billed"] += billed
        result["collected"] += min(paid, billed)
        result["outstanding"] += max(billed-paid, Decimal("0"))
    return result
