"""Report shaping, grouping, date filters, and safe export preparation."""
from collections import defaultdict
from datetime import date
from decimal import Decimal
from django.core.exceptions import ValidationError

def parse_date_range(start, end):
    if not isinstance(start, date) or not isinstance(end, date):
        raise ValidationError("Both range boundaries must be dates.")
    if start > end:
        raise ValidationError("Start date must not be after end date.")
    if (end - start).days > 3660:
        raise ValidationError("Requested report range is too large.")
    return start, end

def group_rows(rows, key):
    grouped = defaultdict(list)
    for row in rows:
        grouped[row.get(key)].append(row)
    return dict(grouped)

def aggregate_sum(rows, field):
    return sum((Decimal(str(row.get(field) or 0)) for row in rows), Decimal("0"))

def aggregate_average(rows, field):
    values = [Decimal(str(row[field])) for row in rows if row.get(field) is not None]
    return sum(values, Decimal("0")) / len(values) if values else Decimal("0")

def paginate_items(items, page=1, page_size=25, maximum_page_size=200):
    if page < 1:
        raise ValidationError("Page number must be positive.")
    if page_size < 1 or page_size > maximum_page_size:
        raise ValidationError("Page size is outside the permitted range.")
    total = len(items)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "page": page,
            "page_size": page_size, "total": total,
            "pages": (total + page_size - 1) // page_size}

def csv_safe_cell(value):
    if isinstance(value, str) and value[:1] in {"=", "+", "-", "@", "\t", "\r"}:
        return "'" + value
    return value

def report_metadata(title, generated_by, row_count, filters=None):
    return {"title": title, "generated_by": generated_by, "row_count": row_count,
            "filters": filters or {}, "generated_at": date.today().isoformat()}
