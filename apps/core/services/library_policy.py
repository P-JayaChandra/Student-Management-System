"""Library circulation rules, inventory reconciliation, and fine calculation."""
from decimal import Decimal
from datetime import date
from django.core.exceptions import ValidationError

def validate_inventory(total_copies, available_copies):
    if total_copies < 0 or available_copies < 0 or available_copies > total_copies:
        raise ValidationError("Available copies must be between zero and total copies.")
    return True

def can_issue(*, available_copies, active_loans, loan_limit=5, account_blocked=False):
    reasons = []
    if available_copies < 1: reasons.append("NO_AVAILABLE_COPY")
    if active_loans >= loan_limit: reasons.append("LOAN_LIMIT_REACHED")
    if account_blocked: reasons.append("ACCOUNT_BLOCKED")
    return {"allowed": not reasons, "reasons": reasons}

def calculate_fine(due_date, returned_date=None, daily_rate=2, grace_days=0, cap=None):
    end = returned_date or date.today()
    days_late = max((end - due_date).days - grace_days, 0)
    amount = Decimal(days_late) * Decimal(str(daily_rate))
    if cap is not None:
        amount = min(amount, Decimal(str(cap)))
    return {"days_late": days_late, "fine": amount.quantize(Decimal("0.01"))}

def reconcile_stock(book_rows, active_loans):
    loans = {}
    for loan in active_loans:
        loans[loan["book_id"]] = loans.get(loan["book_id"], 0) + 1
    discrepancies = []
    for book in book_rows:
        expected = book["total_copies"] - loans.get(book["id"], 0)
        if expected != book["available_copies"]:
            discrepancies.append({"book_id": book["id"], "expected": expected,
                                  "recorded": book["available_copies"]})
    return discrepancies

def normalize_isbn(value):
    return "".join(character for character in str(value) if character.isdigit() or character.upper() == "X")

def validate_isbn13(value):
    isbn = normalize_isbn(value)
    if len(isbn) != 13 or not isbn.isdigit():
        return False
    checksum = sum(int(digit) * (1 if index % 2 == 0 else 3) for index, digit in enumerate(isbn[:12]))
    return (10 - checksum % 10) % 10 == int(isbn[-1])
