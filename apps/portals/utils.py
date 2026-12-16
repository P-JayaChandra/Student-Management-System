"""Presentation helpers for role-aware portal summaries."""
from __future__ import annotations


def summarize_invoice_totals(invoices) -> dict[str, float]:
    """Compute total billed, paid, and outstanding balance across invoices."""
    billed = sum(float(inv.amount) for inv in invoices)
    paid = sum(float(inv.paid_amount) for inv in invoices)
    balance = sum(float(inv.balance) for inv in invoices)
    return {"billed": round(billed, 2), "paid": round(paid, 2), "balance": round(balance, 2)}
