"""Reusable metric calculations for academic and administrative dashboards."""
from statistics import mean, median
from decimal import Decimal

def safe_rate(numerator, denominator, precision=2):
    if denominator <= 0:
        return 0.0
    return round(float(numerator) * 100 / float(denominator), precision)

def summarize_numeric(values):
    cleaned = [float(value) for value in values if value is not None]
    if not cleaned:
        return {"count": 0, "minimum": None, "maximum": None, "average": None, "median": None}
    return {"count": len(cleaned), "minimum": min(cleaned), "maximum": max(cleaned),
            "average": round(mean(cleaned), 2), "median": median(cleaned)}

def compare_periods(current, previous):
    delta = float(current) - float(previous)
    change_rate = safe_rate(delta, abs(float(previous))) if previous else None
    return {"current": current, "previous": previous, "difference": round(delta, 2),
            "percentage_change": change_rate}

def distribution(values, buckets):
    result = {name: 0 for name, _, _ in buckets}
    for value in values:
        for name, lower, upper in buckets:
            if lower <= value < upper:
                result[name] += 1
                break
    return result

def weighted_average(rows, value_key, weight_key):
    numerator, denominator = Decimal("0"), Decimal("0")
    for row in rows:
        value, weight = Decimal(str(row[value_key])), Decimal(str(row[weight_key]))
        if weight < 0:
            raise ValueError("Weights cannot be negative.")
        numerator += value * weight
        denominator += weight
    return numerator / denominator if denominator else Decimal("0")
