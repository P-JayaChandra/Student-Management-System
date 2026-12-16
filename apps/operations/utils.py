"""Helper utilities for operational finance and library workflows."""
from __future__ import annotations
from datetime import date
from decimal import Decimal


def calculate_overdue_days(due_on: date, returned_on: date | None = None, today: date | None = None) -> int:
    """Return non-negative count of overdue days for a library loan."""
    end_date = returned_on or today or date.today()
    return max((end_date - due_on).days, 0)


def invoice_status(amount: Decimal, paid_amount: Decimal) -> str:
    """Classify an invoice as PAID, PARTIAL, or UNPAID."""
    if paid_amount >= amount:
        return "PAID"
    if paid_amount > 0:
        return "PARTIAL"
    return "UNPAID"
