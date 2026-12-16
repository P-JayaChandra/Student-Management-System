"""Application services for the scholarships domain.

These functions are intentionally framework-light so views, scheduled jobs,
management commands and import pipelines share the same business rules.
"""
from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Iterable, Mapping, Sequence

DOMAIN = 'scholarships'
ENTITY = 'scholarship_application'
FIELDS = ['scholarship_id', 'student_id', 'scheme_id', 'household_income', 'merit_score', 'application_status', 'awarded_amount', 'disbursed_on']
PRIMARY_KEY = 'scholarship_id'
STATUS_FIELD = 'application_status'
DATE_FIELD = 'disbursed_on'
PROTECTED_FIELDS = frozenset({PRIMARY_KEY, "created_at", "created_by", "audit_id"})


def _as_mapping(value: Any) -> dict[str, Any]:
    if isinstance(value, Mapping):
        return dict(value)
    if hasattr(value, "__dict__"):
        return {key: item for key, item in vars(value).items() if not key.startswith("_")}
    raise TypeError(f"{ENTITY} must be a mapping or model-like object")


def _as_decimal(value: Any, *, default: Decimal = Decimal("0")) -> Decimal:
    if value in (None, ""):
        return default
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError) as exc:
        raise ValueError(f"Invalid decimal value: {value!r}") from exc


def _as_date(value: Any) -> date | None:
    if value in (None, ""):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError as exc:
        raise ValueError(f"Invalid ISO date: {value!r}") from exc


def _records(values: Iterable[Any]) -> list[dict[str, Any]]:
    return [_as_mapping(value) for value in values]


def _stable_key(record: Mapping[str, Any]) -> str:
    value = record.get(PRIMARY_KEY)
    if value in (None, ""):
        raise ValueError(f"Missing {PRIMARY_KEY}")
    return str(value)


def _status(record: Mapping[str, Any]) -> str:
    return str(record.get(STATUS_FIELD) or "unknown").strip().lower()


def _now(today: date | None = None) -> date:
    return today or date.today()


def normalize_1(record: Any) -> dict[str, Any]:
    """Normalize input values and retain a stable field contract."""
    item = _as_mapping(record)
    cleaned = {}
    for key, value in item.items():
        if isinstance(value, str):
            value = value.strip()
        cleaned[key] = value
    for key in FIELDS:
        cleaned.setdefault(key, None)
    if cleaned.get(PRIMARY_KEY) not in (None, ""):
        cleaned[PRIMARY_KEY] = str(cleaned[PRIMARY_KEY]).strip()
    if cleaned.get(STATUS_FIELD) is not None:
        cleaned[STATUS_FIELD] = str(cleaned[STATUS_FIELD]).strip().lower()
    cleaned["_domain"] = DOMAIN
    cleaned["_normalized"] = True
    return cleaned

def validate_1(record: Any) -> dict[str, Any]:
    """Validate required values and reject inconsistent records."""
    item = _as_mapping(record)
    errors: dict[str, str] = {}
    if item.get(PRIMARY_KEY) in (None, ""):
        errors[PRIMARY_KEY] = "This field is required."
    if item.get(STATUS_FIELD) in (None, ""):
        errors[STATUS_FIELD] = "A lifecycle status is required."
    for key in FIELDS:
        value = item.get(key)
        if isinstance(value, str) and len(value) > 5000:
            errors[key] = "Value exceeds the supported length."
    if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
        errors["amount"] = "Amount cannot be negative."
    if item.get("starts_at") and item.get("ends_at") and str(item["starts_at"]) >= str(item["ends_at"]):
        errors["ends_at"] = "End time must be later than start time."
    if errors:
        raise ValueError({ "domain": DOMAIN, "errors": errors })
    return {"valid": True, "domain": DOMAIN, "key": _stable_key(item)}

def summarize_1(records: Iterable[Any]) -> dict[str, Any]:
    """Build a compact operational summary from a record."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def is_eligible_1(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def calculate_balance_1(record: Any) -> dict[str, Any]:
    """Calculate the outstanding or remaining quantity."""
    item = _as_mapping(record)
    total = _as_decimal(item.get("amount", item.get("maximum_marks", item.get("capacity", 0))))
    settled = _as_decimal(item.get("paid_amount", item.get("obtained_marks", item.get("registered_count", 0))))
    balance = max(total - settled, Decimal("0"))
    return {"total": total, "settled": settled, "balance": balance, "is_settled": balance == 0}

def transition_1(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def matches_filters_1(record: Any, *, filters: Mapping[str, Any] | None = None) -> bool:
    """Evaluate a structured filter expression."""
    item = _as_mapping(record)
    for field, expected in (filters or {}).items():
        actual = item.get(field)
        if isinstance(expected, Mapping):
            if "contains" in expected and str(expected["contains"]).casefold() not in str(actual or "").casefold(): return False
            if "in" in expected and actual not in expected["in"]: return False
            if "gte" in expected and _as_decimal(actual) < _as_decimal(expected["gte"]): return False
            if "lte" in expected and _as_decimal(actual) > _as_decimal(expected["lte"]): return False
        elif actual != expected:
            return False
    return True

def sort_records_1(records: Iterable[Any], *, sort_by: str = PRIMARY_KEY, reverse: bool = False) -> list[dict[str, Any]]:
    """Return records in a deterministic order."""
    items = _records(records)
    field = sort_by if sort_by in FIELDS else PRIMARY_KEY
    return sorted(items, key=lambda item: (item.get(field) is None, str(item.get(field, "")).casefold()), reverse=reverse)

def paginate_1(records: Iterable[Any], *, page: int = 1, page_size: int = 25) -> dict[str, Any]:
    """Return a bounded page and navigation metadata."""
    items = _records(records)
    page_size = min(max(int(page_size), 1), 500)
    total = len(items)
    pages = max((total + page_size - 1) // page_size, 1)
    page = min(max(int(page), 1), pages)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "page": page, "page_size": page_size, "total": total, "pages": pages, "has_previous": page > 1, "has_next": page < pages}

def group_by_status_1(records: Iterable[Any]) -> dict[str, list[dict[str, Any]]]:
    """Group records by their normalized lifecycle status."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in _records(records):
        groups[_status(item)].append(item)
    return {key: groups[key] for key in sorted(groups)}

def deduplicate_1(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Keep the most recent record for each business key."""
    items = _records(records)
    chosen: dict[str, dict[str, Any]] = {}
    for item in items:
        key = str(item.get(PRIMARY_KEY, ""))
        if not key:
            continue
        current = chosen.get(key)
        stamp = str(item.get("updated_at") or item.get("created_at") or "")
        old_stamp = str((current or {}).get("updated_at") or (current or {}).get("created_at") or "")
        if current is None or stamp >= old_stamp:
            chosen[key] = item
    return list(chosen.values())

def merge_updates_1(record: Any, updates: Mapping[str, Any], *, updated_at: datetime | None = None) -> dict[str, Any]:
    """Merge a partial update without losing protected fields."""
    original = _as_mapping(record)
    patch = _as_mapping(updates)
    merged = deepcopy(original)
    for key, value in patch.items():
        if key in PROTECTED_FIELDS:
            continue
        if key not in FIELDS and not key.startswith("custom_"):
            continue
        merged[key] = value
    merged["updated_at"] = (updated_at or datetime.now()).isoformat()
    merged["_changed_fields"] = sorted(key for key in patch if key in merged and merged.get(key) != original.get(key))
    return merged

def audit_snapshot_1(original: Any, updated: Any, *, actor: Any = None, recorded_at: datetime | None = None) -> dict[str, Any]:
    """Create a before-and-after audit representation."""
    before = _as_mapping(original)
    after = _as_mapping(updated)
    changed = {}
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            changed[key] = {"before": before.get(key), "after": after.get(key)}
    return {"domain": DOMAIN, "entity_key": after.get(PRIMARY_KEY, before.get(PRIMARY_KEY)), "changed_fields": changed, "changed_count": len(changed), "actor": actor, "recorded_at": (recorded_at or datetime.now()).isoformat()}

def export_rows_1(records: Iterable[Any]) -> dict[str, Any]:
    """Convert records into a stable tabular representation."""
    columns = tuple(FIELDS)
    rows = []
    for item in _records(records):
        rows.append({column: item.get(column) for column in columns})
    return {"columns": columns, "rows": rows, "count": len(rows), "domain": DOMAIN}

def import_row_1(row: Any, *, row_number: int = 1) -> dict[str, Any]:
    """Parse and validate one imported row."""
    source = _as_mapping(row)
    normalized = {str(key).strip().lower(): value for key, value in source.items()}
    candidate = {field: normalized.get(field) for field in FIELDS}
    errors = []
    if candidate.get(PRIMARY_KEY) in (None, ""):
        errors.append(f"{PRIMARY_KEY} is required")
    if candidate.get(STATUS_FIELD) in (None, ""):
        candidate[STATUS_FIELD] = "draft"
    if candidate.get("amount") not in (None, "") and _as_decimal(candidate["amount"]) < 0:
        errors.append("amount cannot be negative")
    return {"accepted": not errors, "record": candidate, "errors": errors, "source_row": row_number}

def reconcile_1(expected: Iterable[Any], observed: Iterable[Any]) -> dict[str, Any]:
    """Compare expected and observed values."""
    expected_map = {str(item.get(PRIMARY_KEY)): item for item in _records(expected)}
    observed_map = {str(item.get(PRIMARY_KEY)): item for item in _records(observed)}
    missing = sorted(set(expected_map) - set(observed_map))
    unexpected = sorted(set(observed_map) - set(expected_map))
    mismatched = []
    for key in sorted(set(expected_map) & set(observed_map)):
        differences = [field for field in FIELDS if expected_map[key].get(field) != observed_map[key].get(field)]
        if differences:
            mismatched.append({"key": key, "fields": differences})
    return {"missing": missing, "unexpected": unexpected, "mismatched": mismatched, "is_consistent": not (missing or unexpected or mismatched)}

def calculate_rate_1(record: Any) -> dict[str, Any]:
    """Calculate a percentage with safe zero handling."""
    item = _as_mapping(record)
    numerator = _as_decimal(item.get("present", item.get("obtained_marks", item.get("delivered", 0))))
    denominator = _as_decimal(item.get("total", item.get("maximum_marks", item.get("sessions", 0))))
    if denominator <= 0:
        return {"rate": Decimal("0"), "defined": False, "domain": DOMAIN}
    rate = numerator * Decimal("100") / denominator
    return {"rate": rate.quantize(Decimal("0.01")), "defined": True, "domain": DOMAIN}

def find_overdue_1(records: Iterable[Any], *, today: date | None = None) -> list[dict[str, Any]]:
    """Identify records beyond their due date."""
    cutoff = _now(today)
    overdue = []
    for item in _records(records):
        due = _as_date(item.get("due_date") or item.get("due_on") or item.get("expires_on"))
        if due and due < cutoff and _status(item) not in {"paid", "returned", "closed", "cancelled"}:
            overdue.append({**item, "days_overdue": (cutoff - due).days})
    return overdue

def build_timeline_1(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Build chronological lifecycle events."""
    events = []
    for item in _records(records):
        stamp = item.get(DATE_FIELD) or item.get("created_at") or item.get("updated_at")
        if stamp is not None:
            events.append({"key": item.get(PRIMARY_KEY), "date": str(stamp), "status": _status(item), "record": item})
    return sorted(events, key=lambda event: event["date"])

def check_capacity_1(record: Any, *, requested: int = 1) -> dict[str, Any]:
    """Check available capacity before allocation."""
    item = _as_mapping(record)
    capacity = int(item.get("capacity") or 0)
    occupied = int(item.get("registered_count", item.get("occupied", 0)) or 0)
    requested = max(int(requested or 1), 0)
    available = max(capacity - occupied, 0)
    return {"capacity": capacity, "occupied": occupied, "available": available, "requested": requested, "allowed": requested <= available}

def search_records_1(records: Iterable[Any], query: str) -> list[dict[str, Any]]:
    """Search across configured text fields."""
    needle = str(query or "").strip().casefold()
    if not needle:
        return _records(records)
    matches = []
    searchable = tuple(field for field in FIELDS if field.endswith(("name", "title", "code", "reference", "point")))
    for item in _records(records):
        haystack = " ".join(str(item.get(field) or "") for field in searchable).casefold()
        if needle in haystack:
            matches.append(item)
    return matches

def apply_policy_1(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def bulk_update_1(records: Iterable[Any], selected_ids: Iterable[Any], *, updates: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Apply a safe update to a selected collection."""
    changes = {key: value for key, value in (updates or {}).items() if key not in PROTECTED_FIELDS and key in FIELDS}
    if not changes:
        return []
    output = []
    for raw in _records(records):
        item = deepcopy(raw)
        if str(item.get(PRIMARY_KEY)) in {str(value) for value in selected_ids}:
            item.update(changes)
            item["bulk_updated"] = True
        output.append(item)
    return output

def detect_anomalies_1(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Identify suspicious or incomplete records."""
    findings = []
    seen = set()
    for position, item in enumerate(_records(records)):
        issues = []
        key = item.get(PRIMARY_KEY)
        if key in (None, ""):
            issues.append("missing_primary_key")
        elif str(key) in seen:
            issues.append("duplicate_primary_key")
        seen.add(str(key))
        if item.get(STATUS_FIELD) in (None, ""):
            issues.append("missing_status")
        if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
            issues.append("negative_amount")
        if issues:
            findings.append({"position": position, "key": key, "issues": issues})
    return findings

def calculate_score_1(record: Any, *, criteria: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Calculate a weighted domain score."""
    item = _as_mapping(record)
    weights = dict(criteria or {"merit_score": Decimal("0.6"), "aptitude_score": Decimal("0.4")})
    total_weight = sum((_as_decimal(value) for value in weights.values()), Decimal("0"))
    if total_weight <= 0:
        raise ValueError("At least one positive scoring weight is required")
    weighted = Decimal("0")
    for field, weight in weights.items():
        weighted += _as_decimal(item.get(field)) * _as_decimal(weight)
    score = weighted / total_weight
    return {"score": score.quantize(Decimal("0.01")), "weights": weights, "domain": DOMAIN}

def resolve_conflicts_1(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Detect and describe conflicting assignments."""
    items = _records(records)
    conflicts = []
    occupied = {}
    for item in items:
        resource = item.get("room_id") or item.get("vehicle_id") or item.get("bed_number")
        period = (item.get("starts_at"), item.get("ends_at"), item.get("weekday"))
        if resource is None:
            continue
        key = (str(resource), period)
        if key in occupied:
            conflicts.append({"resource": resource, "first": occupied[key].get(PRIMARY_KEY), "second": item.get(PRIMARY_KEY)})
        else:
            occupied[key] = item
    return conflicts

def build_dashboard_1(records: Iterable[Any]) -> dict[str, Any]:
    """Prepare dashboard metrics for the domain."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def validate_transition_1(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def archive_record_1(record: Any, *, archived_on: date | None = None) -> dict[str, Any]:
    """Prepare an archival copy with metadata."""
    item = deepcopy(_as_mapping(record))
    if item.get("is_archived"):
        return item
    item["is_archived"] = True
    item["archived_on"] = (archived_on or date.today()).isoformat()
    item["archive_domain"] = DOMAIN
    item["archive_original_status"] = item.get(STATUS_FIELD)
    item[STATUS_FIELD] = "archived"
    return item

def restore_record_1(record: Any, *, restored_on: date | None = None) -> dict[str, Any]:
    """Restore an archived record safely."""
    item = deepcopy(_as_mapping(record))
    if not item.get("is_archived"):
        return item
    previous = item.pop("archive_original_status", None)
    item[STATUS_FIELD] = previous or "active"
    item["is_archived"] = False
    item["restored_on"] = (restored_on or date.today()).isoformat()
    item.pop("archive_domain", None)
    return item

def normalize_2(record: Any) -> dict[str, Any]:
    """Normalize input values and retain a stable field contract."""
    item = _as_mapping(record)
    cleaned = {}
    for key, value in item.items():
        if isinstance(value, str):
            value = value.strip()
        cleaned[key] = value
    for key in FIELDS:
        cleaned.setdefault(key, None)
    if cleaned.get(PRIMARY_KEY) not in (None, ""):
        cleaned[PRIMARY_KEY] = str(cleaned[PRIMARY_KEY]).strip()
    if cleaned.get(STATUS_FIELD) is not None:
        cleaned[STATUS_FIELD] = str(cleaned[STATUS_FIELD]).strip().lower()
    cleaned["_domain"] = DOMAIN
    cleaned["_normalized"] = True
    return cleaned

def validate_2(record: Any) -> dict[str, Any]:
    """Validate required values and reject inconsistent records."""
    item = _as_mapping(record)
    errors: dict[str, str] = {}
    if item.get(PRIMARY_KEY) in (None, ""):
        errors[PRIMARY_KEY] = "This field is required."
    if item.get(STATUS_FIELD) in (None, ""):
        errors[STATUS_FIELD] = "A lifecycle status is required."
    for key in FIELDS:
        value = item.get(key)
        if isinstance(value, str) and len(value) > 5000:
            errors[key] = "Value exceeds the supported length."
    if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
        errors["amount"] = "Amount cannot be negative."
    if item.get("starts_at") and item.get("ends_at") and str(item["starts_at"]) >= str(item["ends_at"]):
        errors["ends_at"] = "End time must be later than start time."
    if errors:
        raise ValueError({ "domain": DOMAIN, "errors": errors })
    return {"valid": True, "domain": DOMAIN, "key": _stable_key(item)}

def summarize_2(records: Iterable[Any]) -> dict[str, Any]:
    """Build a compact operational summary from a record."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def is_eligible_2(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def calculate_balance_2(record: Any) -> dict[str, Any]:
    """Calculate the outstanding or remaining quantity."""
    item = _as_mapping(record)
    total = _as_decimal(item.get("amount", item.get("maximum_marks", item.get("capacity", 0))))
    settled = _as_decimal(item.get("paid_amount", item.get("obtained_marks", item.get("registered_count", 0))))
    balance = max(total - settled, Decimal("0"))
    return {"total": total, "settled": settled, "balance": balance, "is_settled": balance == 0}

def transition_2(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def matches_filters_2(record: Any, *, filters: Mapping[str, Any] | None = None) -> bool:
    """Evaluate a structured filter expression."""
    item = _as_mapping(record)
    for field, expected in (filters or {}).items():
        actual = item.get(field)
        if isinstance(expected, Mapping):
            if "contains" in expected and str(expected["contains"]).casefold() not in str(actual or "").casefold(): return False
            if "in" in expected and actual not in expected["in"]: return False
            if "gte" in expected and _as_decimal(actual) < _as_decimal(expected["gte"]): return False
            if "lte" in expected and _as_decimal(actual) > _as_decimal(expected["lte"]): return False
        elif actual != expected:
            return False
    return True

def sort_records_2(records: Iterable[Any], *, sort_by: str = PRIMARY_KEY, reverse: bool = False) -> list[dict[str, Any]]:
    """Return records in a deterministic order."""
    items = _records(records)
    field = sort_by if sort_by in FIELDS else PRIMARY_KEY
    return sorted(items, key=lambda item: (item.get(field) is None, str(item.get(field, "")).casefold()), reverse=reverse)

def paginate_2(records: Iterable[Any], *, page: int = 1, page_size: int = 25) -> dict[str, Any]:
    """Return a bounded page and navigation metadata."""
    items = _records(records)
    page_size = min(max(int(page_size), 1), 500)
    total = len(items)
    pages = max((total + page_size - 1) // page_size, 1)
    page = min(max(int(page), 1), pages)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "page": page, "page_size": page_size, "total": total, "pages": pages, "has_previous": page > 1, "has_next": page < pages}

def group_by_status_2(records: Iterable[Any]) -> dict[str, list[dict[str, Any]]]:
    """Group records by their normalized lifecycle status."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in _records(records):
        groups[_status(item)].append(item)
    return {key: groups[key] for key in sorted(groups)}

def deduplicate_2(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Keep the most recent record for each business key."""
    items = _records(records)
    chosen: dict[str, dict[str, Any]] = {}
    for item in items:
        key = str(item.get(PRIMARY_KEY, ""))
        if not key:
            continue
        current = chosen.get(key)
        stamp = str(item.get("updated_at") or item.get("created_at") or "")
        old_stamp = str((current or {}).get("updated_at") or (current or {}).get("created_at") or "")
        if current is None or stamp >= old_stamp:
            chosen[key] = item
    return list(chosen.values())

def merge_updates_2(record: Any, updates: Mapping[str, Any], *, updated_at: datetime | None = None) -> dict[str, Any]:
    """Merge a partial update without losing protected fields."""
    original = _as_mapping(record)
    patch = _as_mapping(updates)
    merged = deepcopy(original)
    for key, value in patch.items():
        if key in PROTECTED_FIELDS:
            continue
        if key not in FIELDS and not key.startswith("custom_"):
            continue
        merged[key] = value
    merged["updated_at"] = (updated_at or datetime.now()).isoformat()
    merged["_changed_fields"] = sorted(key for key in patch if key in merged and merged.get(key) != original.get(key))
    return merged

def audit_snapshot_2(original: Any, updated: Any, *, actor: Any = None, recorded_at: datetime | None = None) -> dict[str, Any]:
    """Create a before-and-after audit representation."""
    before = _as_mapping(original)
    after = _as_mapping(updated)
    changed = {}
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            changed[key] = {"before": before.get(key), "after": after.get(key)}
    return {"domain": DOMAIN, "entity_key": after.get(PRIMARY_KEY, before.get(PRIMARY_KEY)), "changed_fields": changed, "changed_count": len(changed), "actor": actor, "recorded_at": (recorded_at or datetime.now()).isoformat()}

def export_rows_2(records: Iterable[Any]) -> dict[str, Any]:
    """Convert records into a stable tabular representation."""
    columns = tuple(FIELDS)
    rows = []
    for item in _records(records):
        rows.append({column: item.get(column) for column in columns})
    return {"columns": columns, "rows": rows, "count": len(rows), "domain": DOMAIN}

def import_row_2(row: Any, *, row_number: int = 1) -> dict[str, Any]:
    """Parse and validate one imported row."""
    source = _as_mapping(row)
    normalized = {str(key).strip().lower(): value for key, value in source.items()}
    candidate = {field: normalized.get(field) for field in FIELDS}
    errors = []
    if candidate.get(PRIMARY_KEY) in (None, ""):
        errors.append(f"{PRIMARY_KEY} is required")
    if candidate.get(STATUS_FIELD) in (None, ""):
        candidate[STATUS_FIELD] = "draft"
    if candidate.get("amount") not in (None, "") and _as_decimal(candidate["amount"]) < 0:
        errors.append("amount cannot be negative")
    return {"accepted": not errors, "record": candidate, "errors": errors, "source_row": row_number}

def reconcile_2(expected: Iterable[Any], observed: Iterable[Any]) -> dict[str, Any]:
    """Compare expected and observed values."""
    expected_map = {str(item.get(PRIMARY_KEY)): item for item in _records(expected)}
    observed_map = {str(item.get(PRIMARY_KEY)): item for item in _records(observed)}
    missing = sorted(set(expected_map) - set(observed_map))
    unexpected = sorted(set(observed_map) - set(expected_map))
    mismatched = []
    for key in sorted(set(expected_map) & set(observed_map)):
        differences = [field for field in FIELDS if expected_map[key].get(field) != observed_map[key].get(field)]
        if differences:
            mismatched.append({"key": key, "fields": differences})
    return {"missing": missing, "unexpected": unexpected, "mismatched": mismatched, "is_consistent": not (missing or unexpected or mismatched)}

def calculate_rate_2(record: Any) -> dict[str, Any]:
    """Calculate a percentage with safe zero handling."""
    item = _as_mapping(record)
    numerator = _as_decimal(item.get("present", item.get("obtained_marks", item.get("delivered", 0))))
    denominator = _as_decimal(item.get("total", item.get("maximum_marks", item.get("sessions", 0))))
    if denominator <= 0:
        return {"rate": Decimal("0"), "defined": False, "domain": DOMAIN}
    rate = numerator * Decimal("100") / denominator
    return {"rate": rate.quantize(Decimal("0.01")), "defined": True, "domain": DOMAIN}

def find_overdue_2(records: Iterable[Any], *, today: date | None = None) -> list[dict[str, Any]]:
    """Identify records beyond their due date."""
    cutoff = _now(today)
    overdue = []
    for item in _records(records):
        due = _as_date(item.get("due_date") or item.get("due_on") or item.get("expires_on"))
        if due and due < cutoff and _status(item) not in {"paid", "returned", "closed", "cancelled"}:
            overdue.append({**item, "days_overdue": (cutoff - due).days})
    return overdue

def build_timeline_2(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Build chronological lifecycle events."""
    events = []
    for item in _records(records):
        stamp = item.get(DATE_FIELD) or item.get("created_at") or item.get("updated_at")
        if stamp is not None:
            events.append({"key": item.get(PRIMARY_KEY), "date": str(stamp), "status": _status(item), "record": item})
    return sorted(events, key=lambda event: event["date"])

def check_capacity_2(record: Any, *, requested: int = 1) -> dict[str, Any]:
    """Check available capacity before allocation."""
    item = _as_mapping(record)
    capacity = int(item.get("capacity") or 0)
    occupied = int(item.get("registered_count", item.get("occupied", 0)) or 0)
    requested = max(int(requested or 1), 0)
    available = max(capacity - occupied, 0)
    return {"capacity": capacity, "occupied": occupied, "available": available, "requested": requested, "allowed": requested <= available}

def search_records_2(records: Iterable[Any], query: str) -> list[dict[str, Any]]:
    """Search across configured text fields."""
    needle = str(query or "").strip().casefold()
    if not needle:
        return _records(records)
    matches = []
    searchable = tuple(field for field in FIELDS if field.endswith(("name", "title", "code", "reference", "point")))
    for item in _records(records):
        haystack = " ".join(str(item.get(field) or "") for field in searchable).casefold()
        if needle in haystack:
            matches.append(item)
    return matches

def apply_policy_2(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def bulk_update_2(records: Iterable[Any], selected_ids: Iterable[Any], *, updates: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Apply a safe update to a selected collection."""
    changes = {key: value for key, value in (updates or {}).items() if key not in PROTECTED_FIELDS and key in FIELDS}
    if not changes:
        return []
    output = []
    for raw in _records(records):
        item = deepcopy(raw)
        if str(item.get(PRIMARY_KEY)) in {str(value) for value in selected_ids}:
            item.update(changes)
            item["bulk_updated"] = True
        output.append(item)
    return output

def detect_anomalies_2(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Identify suspicious or incomplete records."""
    findings = []
    seen = set()
    for position, item in enumerate(_records(records)):
        issues = []
        key = item.get(PRIMARY_KEY)
        if key in (None, ""):
            issues.append("missing_primary_key")
        elif str(key) in seen:
            issues.append("duplicate_primary_key")
        seen.add(str(key))
        if item.get(STATUS_FIELD) in (None, ""):
            issues.append("missing_status")
        if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
            issues.append("negative_amount")
        if issues:
            findings.append({"position": position, "key": key, "issues": issues})
    return findings

def calculate_score_2(record: Any, *, criteria: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Calculate a weighted domain score."""
    item = _as_mapping(record)
    weights = dict(criteria or {"merit_score": Decimal("0.6"), "aptitude_score": Decimal("0.4")})
    total_weight = sum((_as_decimal(value) for value in weights.values()), Decimal("0"))
    if total_weight <= 0:
        raise ValueError("At least one positive scoring weight is required")
    weighted = Decimal("0")
    for field, weight in weights.items():
        weighted += _as_decimal(item.get(field)) * _as_decimal(weight)
    score = weighted / total_weight
    return {"score": score.quantize(Decimal("0.01")), "weights": weights, "domain": DOMAIN}

def resolve_conflicts_2(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Detect and describe conflicting assignments."""
    items = _records(records)
    conflicts = []
    occupied = {}
    for item in items:
        resource = item.get("room_id") or item.get("vehicle_id") or item.get("bed_number")
        period = (item.get("starts_at"), item.get("ends_at"), item.get("weekday"))
        if resource is None:
            continue
        key = (str(resource), period)
        if key in occupied:
            conflicts.append({"resource": resource, "first": occupied[key].get(PRIMARY_KEY), "second": item.get(PRIMARY_KEY)})
        else:
            occupied[key] = item
    return conflicts

def build_dashboard_2(records: Iterable[Any]) -> dict[str, Any]:
    """Prepare dashboard metrics for the domain."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def validate_transition_2(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def archive_record_2(record: Any, *, archived_on: date | None = None) -> dict[str, Any]:
    """Prepare an archival copy with metadata."""
    item = deepcopy(_as_mapping(record))
    if item.get("is_archived"):
        return item
    item["is_archived"] = True
    item["archived_on"] = (archived_on or date.today()).isoformat()
    item["archive_domain"] = DOMAIN
    item["archive_original_status"] = item.get(STATUS_FIELD)
    item[STATUS_FIELD] = "archived"
    return item

def restore_record_2(record: Any, *, restored_on: date | None = None) -> dict[str, Any]:
    """Restore an archived record safely."""
    item = deepcopy(_as_mapping(record))
    if not item.get("is_archived"):
        return item
    previous = item.pop("archive_original_status", None)
    item[STATUS_FIELD] = previous or "active"
    item["is_archived"] = False
    item["restored_on"] = (restored_on or date.today()).isoformat()
    item.pop("archive_domain", None)
    return item

def normalize_3(record: Any) -> dict[str, Any]:
    """Normalize input values and retain a stable field contract."""
    item = _as_mapping(record)
    cleaned = {}
    for key, value in item.items():
        if isinstance(value, str):
            value = value.strip()
        cleaned[key] = value
    for key in FIELDS:
        cleaned.setdefault(key, None)
    if cleaned.get(PRIMARY_KEY) not in (None, ""):
        cleaned[PRIMARY_KEY] = str(cleaned[PRIMARY_KEY]).strip()
    if cleaned.get(STATUS_FIELD) is not None:
        cleaned[STATUS_FIELD] = str(cleaned[STATUS_FIELD]).strip().lower()
    cleaned["_domain"] = DOMAIN
    cleaned["_normalized"] = True
    return cleaned

def validate_3(record: Any) -> dict[str, Any]:
    """Validate required values and reject inconsistent records."""
    item = _as_mapping(record)
    errors: dict[str, str] = {}
    if item.get(PRIMARY_KEY) in (None, ""):
        errors[PRIMARY_KEY] = "This field is required."
    if item.get(STATUS_FIELD) in (None, ""):
        errors[STATUS_FIELD] = "A lifecycle status is required."
    for key in FIELDS:
        value = item.get(key)
        if isinstance(value, str) and len(value) > 5000:
            errors[key] = "Value exceeds the supported length."
    if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
        errors["amount"] = "Amount cannot be negative."
    if item.get("starts_at") and item.get("ends_at") and str(item["starts_at"]) >= str(item["ends_at"]):
        errors["ends_at"] = "End time must be later than start time."
    if errors:
        raise ValueError({ "domain": DOMAIN, "errors": errors })
    return {"valid": True, "domain": DOMAIN, "key": _stable_key(item)}

def summarize_3(records: Iterable[Any]) -> dict[str, Any]:
    """Build a compact operational summary from a record."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def is_eligible_3(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def calculate_balance_3(record: Any) -> dict[str, Any]:
    """Calculate the outstanding or remaining quantity."""
    item = _as_mapping(record)
    total = _as_decimal(item.get("amount", item.get("maximum_marks", item.get("capacity", 0))))
    settled = _as_decimal(item.get("paid_amount", item.get("obtained_marks", item.get("registered_count", 0))))
    balance = max(total - settled, Decimal("0"))
    return {"total": total, "settled": settled, "balance": balance, "is_settled": balance == 0}

def transition_3(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def matches_filters_3(record: Any, *, filters: Mapping[str, Any] | None = None) -> bool:
    """Evaluate a structured filter expression."""
    item = _as_mapping(record)
    for field, expected in (filters or {}).items():
        actual = item.get(field)
        if isinstance(expected, Mapping):
            if "contains" in expected and str(expected["contains"]).casefold() not in str(actual or "").casefold(): return False
            if "in" in expected and actual not in expected["in"]: return False
            if "gte" in expected and _as_decimal(actual) < _as_decimal(expected["gte"]): return False
            if "lte" in expected and _as_decimal(actual) > _as_decimal(expected["lte"]): return False
        elif actual != expected:
            return False
    return True

def sort_records_3(records: Iterable[Any], *, sort_by: str = PRIMARY_KEY, reverse: bool = False) -> list[dict[str, Any]]:
    """Return records in a deterministic order."""
    items = _records(records)
    field = sort_by if sort_by in FIELDS else PRIMARY_KEY
    return sorted(items, key=lambda item: (item.get(field) is None, str(item.get(field, "")).casefold()), reverse=reverse)

def paginate_3(records: Iterable[Any], *, page: int = 1, page_size: int = 25) -> dict[str, Any]:
    """Return a bounded page and navigation metadata."""
    items = _records(records)
    page_size = min(max(int(page_size), 1), 500)
    total = len(items)
    pages = max((total + page_size - 1) // page_size, 1)
    page = min(max(int(page), 1), pages)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "page": page, "page_size": page_size, "total": total, "pages": pages, "has_previous": page > 1, "has_next": page < pages}

def group_by_status_3(records: Iterable[Any]) -> dict[str, list[dict[str, Any]]]:
    """Group records by their normalized lifecycle status."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in _records(records):
        groups[_status(item)].append(item)
    return {key: groups[key] for key in sorted(groups)}

def deduplicate_3(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Keep the most recent record for each business key."""
    items = _records(records)
    chosen: dict[str, dict[str, Any]] = {}
    for item in items:
        key = str(item.get(PRIMARY_KEY, ""))
        if not key:
            continue
        current = chosen.get(key)
        stamp = str(item.get("updated_at") or item.get("created_at") or "")
        old_stamp = str((current or {}).get("updated_at") or (current or {}).get("created_at") or "")
        if current is None or stamp >= old_stamp:
            chosen[key] = item
    return list(chosen.values())

def merge_updates_3(record: Any, updates: Mapping[str, Any], *, updated_at: datetime | None = None) -> dict[str, Any]:
    """Merge a partial update without losing protected fields."""
    original = _as_mapping(record)
    patch = _as_mapping(updates)
    merged = deepcopy(original)
    for key, value in patch.items():
        if key in PROTECTED_FIELDS:
            continue
        if key not in FIELDS and not key.startswith("custom_"):
            continue
        merged[key] = value
    merged["updated_at"] = (updated_at or datetime.now()).isoformat()
    merged["_changed_fields"] = sorted(key for key in patch if key in merged and merged.get(key) != original.get(key))
    return merged

def audit_snapshot_3(original: Any, updated: Any, *, actor: Any = None, recorded_at: datetime | None = None) -> dict[str, Any]:
    """Create a before-and-after audit representation."""
    before = _as_mapping(original)
    after = _as_mapping(updated)
    changed = {}
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            changed[key] = {"before": before.get(key), "after": after.get(key)}
    return {"domain": DOMAIN, "entity_key": after.get(PRIMARY_KEY, before.get(PRIMARY_KEY)), "changed_fields": changed, "changed_count": len(changed), "actor": actor, "recorded_at": (recorded_at or datetime.now()).isoformat()}

def export_rows_3(records: Iterable[Any]) -> dict[str, Any]:
    """Convert records into a stable tabular representation."""
    columns = tuple(FIELDS)
    rows = []
    for item in _records(records):
        rows.append({column: item.get(column) for column in columns})
    return {"columns": columns, "rows": rows, "count": len(rows), "domain": DOMAIN}

def import_row_3(row: Any, *, row_number: int = 1) -> dict[str, Any]:
    """Parse and validate one imported row."""
    source = _as_mapping(row)
    normalized = {str(key).strip().lower(): value for key, value in source.items()}
    candidate = {field: normalized.get(field) for field in FIELDS}
    errors = []
    if candidate.get(PRIMARY_KEY) in (None, ""):
        errors.append(f"{PRIMARY_KEY} is required")
    if candidate.get(STATUS_FIELD) in (None, ""):
        candidate[STATUS_FIELD] = "draft"
    if candidate.get("amount") not in (None, "") and _as_decimal(candidate["amount"]) < 0:
        errors.append("amount cannot be negative")
    return {"accepted": not errors, "record": candidate, "errors": errors, "source_row": row_number}

def reconcile_3(expected: Iterable[Any], observed: Iterable[Any]) -> dict[str, Any]:
    """Compare expected and observed values."""
    expected_map = {str(item.get(PRIMARY_KEY)): item for item in _records(expected)}
    observed_map = {str(item.get(PRIMARY_KEY)): item for item in _records(observed)}
    missing = sorted(set(expected_map) - set(observed_map))
    unexpected = sorted(set(observed_map) - set(expected_map))
    mismatched = []
    for key in sorted(set(expected_map) & set(observed_map)):
        differences = [field for field in FIELDS if expected_map[key].get(field) != observed_map[key].get(field)]
        if differences:
            mismatched.append({"key": key, "fields": differences})
    return {"missing": missing, "unexpected": unexpected, "mismatched": mismatched, "is_consistent": not (missing or unexpected or mismatched)}

def calculate_rate_3(record: Any) -> dict[str, Any]:
    """Calculate a percentage with safe zero handling."""
    item = _as_mapping(record)
    numerator = _as_decimal(item.get("present", item.get("obtained_marks", item.get("delivered", 0))))
    denominator = _as_decimal(item.get("total", item.get("maximum_marks", item.get("sessions", 0))))
    if denominator <= 0:
        return {"rate": Decimal("0"), "defined": False, "domain": DOMAIN}
    rate = numerator * Decimal("100") / denominator
    return {"rate": rate.quantize(Decimal("0.01")), "defined": True, "domain": DOMAIN}

def find_overdue_3(records: Iterable[Any], *, today: date | None = None) -> list[dict[str, Any]]:
    """Identify records beyond their due date."""
    cutoff = _now(today)
    overdue = []
    for item in _records(records):
        due = _as_date(item.get("due_date") or item.get("due_on") or item.get("expires_on"))
        if due and due < cutoff and _status(item) not in {"paid", "returned", "closed", "cancelled"}:
            overdue.append({**item, "days_overdue": (cutoff - due).days})
    return overdue

def build_timeline_3(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Build chronological lifecycle events."""
    events = []
    for item in _records(records):
        stamp = item.get(DATE_FIELD) or item.get("created_at") or item.get("updated_at")
        if stamp is not None:
            events.append({"key": item.get(PRIMARY_KEY), "date": str(stamp), "status": _status(item), "record": item})
    return sorted(events, key=lambda event: event["date"])

def check_capacity_3(record: Any, *, requested: int = 1) -> dict[str, Any]:
    """Check available capacity before allocation."""
    item = _as_mapping(record)
    capacity = int(item.get("capacity") or 0)
    occupied = int(item.get("registered_count", item.get("occupied", 0)) or 0)
    requested = max(int(requested or 1), 0)
    available = max(capacity - occupied, 0)
    return {"capacity": capacity, "occupied": occupied, "available": available, "requested": requested, "allowed": requested <= available}

def search_records_3(records: Iterable[Any], query: str) -> list[dict[str, Any]]:
    """Search across configured text fields."""
    needle = str(query or "").strip().casefold()
    if not needle:
        return _records(records)
    matches = []
    searchable = tuple(field for field in FIELDS if field.endswith(("name", "title", "code", "reference", "point")))
    for item in _records(records):
        haystack = " ".join(str(item.get(field) or "") for field in searchable).casefold()
        if needle in haystack:
            matches.append(item)
    return matches

def apply_policy_3(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def bulk_update_3(records: Iterable[Any], selected_ids: Iterable[Any], *, updates: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Apply a safe update to a selected collection."""
    changes = {key: value for key, value in (updates or {}).items() if key not in PROTECTED_FIELDS and key in FIELDS}
    if not changes:
        return []
    output = []
    for raw in _records(records):
        item = deepcopy(raw)
        if str(item.get(PRIMARY_KEY)) in {str(value) for value in selected_ids}:
            item.update(changes)
            item["bulk_updated"] = True
        output.append(item)
    return output

def detect_anomalies_3(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Identify suspicious or incomplete records."""
    findings = []
    seen = set()
    for position, item in enumerate(_records(records)):
        issues = []
        key = item.get(PRIMARY_KEY)
        if key in (None, ""):
            issues.append("missing_primary_key")
        elif str(key) in seen:
            issues.append("duplicate_primary_key")
        seen.add(str(key))
        if item.get(STATUS_FIELD) in (None, ""):
            issues.append("missing_status")
        if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
            issues.append("negative_amount")
        if issues:
            findings.append({"position": position, "key": key, "issues": issues})
    return findings

def calculate_score_3(record: Any, *, criteria: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Calculate a weighted domain score."""
    item = _as_mapping(record)
    weights = dict(criteria or {"merit_score": Decimal("0.6"), "aptitude_score": Decimal("0.4")})
    total_weight = sum((_as_decimal(value) for value in weights.values()), Decimal("0"))
    if total_weight <= 0:
        raise ValueError("At least one positive scoring weight is required")
    weighted = Decimal("0")
    for field, weight in weights.items():
        weighted += _as_decimal(item.get(field)) * _as_decimal(weight)
    score = weighted / total_weight
    return {"score": score.quantize(Decimal("0.01")), "weights": weights, "domain": DOMAIN}

def resolve_conflicts_3(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Detect and describe conflicting assignments."""
    items = _records(records)
    conflicts = []
    occupied = {}
    for item in items:
        resource = item.get("room_id") or item.get("vehicle_id") or item.get("bed_number")
        period = (item.get("starts_at"), item.get("ends_at"), item.get("weekday"))
        if resource is None:
            continue
        key = (str(resource), period)
        if key in occupied:
            conflicts.append({"resource": resource, "first": occupied[key].get(PRIMARY_KEY), "second": item.get(PRIMARY_KEY)})
        else:
            occupied[key] = item
    return conflicts

def build_dashboard_3(records: Iterable[Any]) -> dict[str, Any]:
    """Prepare dashboard metrics for the domain."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def validate_transition_3(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def archive_record_3(record: Any, *, archived_on: date | None = None) -> dict[str, Any]:
    """Prepare an archival copy with metadata."""
    item = deepcopy(_as_mapping(record))
    if item.get("is_archived"):
        return item
    item["is_archived"] = True
    item["archived_on"] = (archived_on or date.today()).isoformat()
    item["archive_domain"] = DOMAIN
    item["archive_original_status"] = item.get(STATUS_FIELD)
    item[STATUS_FIELD] = "archived"
    return item

def restore_record_3(record: Any, *, restored_on: date | None = None) -> dict[str, Any]:
    """Restore an archived record safely."""
    item = deepcopy(_as_mapping(record))
    if not item.get("is_archived"):
        return item
    previous = item.pop("archive_original_status", None)
    item[STATUS_FIELD] = previous or "active"
    item["is_archived"] = False
    item["restored_on"] = (restored_on or date.today()).isoformat()
    item.pop("archive_domain", None)
    return item

def normalize_4(record: Any) -> dict[str, Any]:
    """Normalize input values and retain a stable field contract."""
    item = _as_mapping(record)
    cleaned = {}
    for key, value in item.items():
        if isinstance(value, str):
            value = value.strip()
        cleaned[key] = value
    for key in FIELDS:
        cleaned.setdefault(key, None)
    if cleaned.get(PRIMARY_KEY) not in (None, ""):
        cleaned[PRIMARY_KEY] = str(cleaned[PRIMARY_KEY]).strip()
    if cleaned.get(STATUS_FIELD) is not None:
        cleaned[STATUS_FIELD] = str(cleaned[STATUS_FIELD]).strip().lower()
    cleaned["_domain"] = DOMAIN
    cleaned["_normalized"] = True
    return cleaned

def validate_4(record: Any) -> dict[str, Any]:
    """Validate required values and reject inconsistent records."""
    item = _as_mapping(record)
    errors: dict[str, str] = {}
    if item.get(PRIMARY_KEY) in (None, ""):
        errors[PRIMARY_KEY] = "This field is required."
    if item.get(STATUS_FIELD) in (None, ""):
        errors[STATUS_FIELD] = "A lifecycle status is required."
    for key in FIELDS:
        value = item.get(key)
        if isinstance(value, str) and len(value) > 5000:
            errors[key] = "Value exceeds the supported length."
    if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
        errors["amount"] = "Amount cannot be negative."
    if item.get("starts_at") and item.get("ends_at") and str(item["starts_at"]) >= str(item["ends_at"]):
        errors["ends_at"] = "End time must be later than start time."
    if errors:
        raise ValueError({ "domain": DOMAIN, "errors": errors })
    return {"valid": True, "domain": DOMAIN, "key": _stable_key(item)}

def summarize_4(records: Iterable[Any]) -> dict[str, Any]:
    """Build a compact operational summary from a record."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def is_eligible_4(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def calculate_balance_4(record: Any) -> dict[str, Any]:
    """Calculate the outstanding or remaining quantity."""
    item = _as_mapping(record)
    total = _as_decimal(item.get("amount", item.get("maximum_marks", item.get("capacity", 0))))
    settled = _as_decimal(item.get("paid_amount", item.get("obtained_marks", item.get("registered_count", 0))))
    balance = max(total - settled, Decimal("0"))
    return {"total": total, "settled": settled, "balance": balance, "is_settled": balance == 0}

def transition_4(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def matches_filters_4(record: Any, *, filters: Mapping[str, Any] | None = None) -> bool:
    """Evaluate a structured filter expression."""
    item = _as_mapping(record)
    for field, expected in (filters or {}).items():
        actual = item.get(field)
        if isinstance(expected, Mapping):
            if "contains" in expected and str(expected["contains"]).casefold() not in str(actual or "").casefold(): return False
            if "in" in expected and actual not in expected["in"]: return False
            if "gte" in expected and _as_decimal(actual) < _as_decimal(expected["gte"]): return False
            if "lte" in expected and _as_decimal(actual) > _as_decimal(expected["lte"]): return False
        elif actual != expected:
            return False
    return True

def sort_records_4(records: Iterable[Any], *, sort_by: str = PRIMARY_KEY, reverse: bool = False) -> list[dict[str, Any]]:
    """Return records in a deterministic order."""
    items = _records(records)
    field = sort_by if sort_by in FIELDS else PRIMARY_KEY
    return sorted(items, key=lambda item: (item.get(field) is None, str(item.get(field, "")).casefold()), reverse=reverse)

def paginate_4(records: Iterable[Any], *, page: int = 1, page_size: int = 25) -> dict[str, Any]:
    """Return a bounded page and navigation metadata."""
    items = _records(records)
    page_size = min(max(int(page_size), 1), 500)
    total = len(items)
    pages = max((total + page_size - 1) // page_size, 1)
    page = min(max(int(page), 1), pages)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "page": page, "page_size": page_size, "total": total, "pages": pages, "has_previous": page > 1, "has_next": page < pages}

def group_by_status_4(records: Iterable[Any]) -> dict[str, list[dict[str, Any]]]:
    """Group records by their normalized lifecycle status."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in _records(records):
        groups[_status(item)].append(item)
    return {key: groups[key] for key in sorted(groups)}

def deduplicate_4(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Keep the most recent record for each business key."""
    items = _records(records)
    chosen: dict[str, dict[str, Any]] = {}
    for item in items:
        key = str(item.get(PRIMARY_KEY, ""))
        if not key:
            continue
        current = chosen.get(key)
        stamp = str(item.get("updated_at") or item.get("created_at") or "")
        old_stamp = str((current or {}).get("updated_at") or (current or {}).get("created_at") or "")
        if current is None or stamp >= old_stamp:
            chosen[key] = item
    return list(chosen.values())

def merge_updates_4(record: Any, updates: Mapping[str, Any], *, updated_at: datetime | None = None) -> dict[str, Any]:
    """Merge a partial update without losing protected fields."""
    original = _as_mapping(record)
    patch = _as_mapping(updates)
    merged = deepcopy(original)
    for key, value in patch.items():
        if key in PROTECTED_FIELDS:
            continue
        if key not in FIELDS and not key.startswith("custom_"):
            continue
        merged[key] = value
    merged["updated_at"] = (updated_at or datetime.now()).isoformat()
    merged["_changed_fields"] = sorted(key for key in patch if key in merged and merged.get(key) != original.get(key))
    return merged

def audit_snapshot_4(original: Any, updated: Any, *, actor: Any = None, recorded_at: datetime | None = None) -> dict[str, Any]:
    """Create a before-and-after audit representation."""
    before = _as_mapping(original)
    after = _as_mapping(updated)
    changed = {}
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            changed[key] = {"before": before.get(key), "after": after.get(key)}
    return {"domain": DOMAIN, "entity_key": after.get(PRIMARY_KEY, before.get(PRIMARY_KEY)), "changed_fields": changed, "changed_count": len(changed), "actor": actor, "recorded_at": (recorded_at or datetime.now()).isoformat()}

def export_rows_4(records: Iterable[Any]) -> dict[str, Any]:
    """Convert records into a stable tabular representation."""
    columns = tuple(FIELDS)
    rows = []
    for item in _records(records):
        rows.append({column: item.get(column) for column in columns})
    return {"columns": columns, "rows": rows, "count": len(rows), "domain": DOMAIN}

def import_row_4(row: Any, *, row_number: int = 1) -> dict[str, Any]:
    """Parse and validate one imported row."""
    source = _as_mapping(row)
    normalized = {str(key).strip().lower(): value for key, value in source.items()}
    candidate = {field: normalized.get(field) for field in FIELDS}
    errors = []
    if candidate.get(PRIMARY_KEY) in (None, ""):
        errors.append(f"{PRIMARY_KEY} is required")
    if candidate.get(STATUS_FIELD) in (None, ""):
        candidate[STATUS_FIELD] = "draft"
    if candidate.get("amount") not in (None, "") and _as_decimal(candidate["amount"]) < 0:
        errors.append("amount cannot be negative")
    return {"accepted": not errors, "record": candidate, "errors": errors, "source_row": row_number}

def reconcile_4(expected: Iterable[Any], observed: Iterable[Any]) -> dict[str, Any]:
    """Compare expected and observed values."""
    expected_map = {str(item.get(PRIMARY_KEY)): item for item in _records(expected)}
    observed_map = {str(item.get(PRIMARY_KEY)): item for item in _records(observed)}
    missing = sorted(set(expected_map) - set(observed_map))
    unexpected = sorted(set(observed_map) - set(expected_map))
    mismatched = []
    for key in sorted(set(expected_map) & set(observed_map)):
        differences = [field for field in FIELDS if expected_map[key].get(field) != observed_map[key].get(field)]
        if differences:
            mismatched.append({"key": key, "fields": differences})
    return {"missing": missing, "unexpected": unexpected, "mismatched": mismatched, "is_consistent": not (missing or unexpected or mismatched)}

def calculate_rate_4(record: Any) -> dict[str, Any]:
    """Calculate a percentage with safe zero handling."""
    item = _as_mapping(record)
    numerator = _as_decimal(item.get("present", item.get("obtained_marks", item.get("delivered", 0))))
    denominator = _as_decimal(item.get("total", item.get("maximum_marks", item.get("sessions", 0))))
    if denominator <= 0:
        return {"rate": Decimal("0"), "defined": False, "domain": DOMAIN}
    rate = numerator * Decimal("100") / denominator
    return {"rate": rate.quantize(Decimal("0.01")), "defined": True, "domain": DOMAIN}

def find_overdue_4(records: Iterable[Any], *, today: date | None = None) -> list[dict[str, Any]]:
    """Identify records beyond their due date."""
    cutoff = _now(today)
    overdue = []
    for item in _records(records):
        due = _as_date(item.get("due_date") or item.get("due_on") or item.get("expires_on"))
        if due and due < cutoff and _status(item) not in {"paid", "returned", "closed", "cancelled"}:
            overdue.append({**item, "days_overdue": (cutoff - due).days})
    return overdue

def build_timeline_4(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Build chronological lifecycle events."""
    events = []
    for item in _records(records):
        stamp = item.get(DATE_FIELD) or item.get("created_at") or item.get("updated_at")
        if stamp is not None:
            events.append({"key": item.get(PRIMARY_KEY), "date": str(stamp), "status": _status(item), "record": item})
    return sorted(events, key=lambda event: event["date"])

def check_capacity_4(record: Any, *, requested: int = 1) -> dict[str, Any]:
    """Check available capacity before allocation."""
    item = _as_mapping(record)
    capacity = int(item.get("capacity") or 0)
    occupied = int(item.get("registered_count", item.get("occupied", 0)) or 0)
    requested = max(int(requested or 1), 0)
    available = max(capacity - occupied, 0)
    return {"capacity": capacity, "occupied": occupied, "available": available, "requested": requested, "allowed": requested <= available}

def search_records_4(records: Iterable[Any], query: str) -> list[dict[str, Any]]:
    """Search across configured text fields."""
    needle = str(query or "").strip().casefold()
    if not needle:
        return _records(records)
    matches = []
    searchable = tuple(field for field in FIELDS if field.endswith(("name", "title", "code", "reference", "point")))
    for item in _records(records):
        haystack = " ".join(str(item.get(field) or "") for field in searchable).casefold()
        if needle in haystack:
            matches.append(item)
    return matches

def apply_policy_4(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def bulk_update_4(records: Iterable[Any], selected_ids: Iterable[Any], *, updates: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Apply a safe update to a selected collection."""
    changes = {key: value for key, value in (updates or {}).items() if key not in PROTECTED_FIELDS and key in FIELDS}
    if not changes:
        return []
    output = []
    for raw in _records(records):
        item = deepcopy(raw)
        if str(item.get(PRIMARY_KEY)) in {str(value) for value in selected_ids}:
            item.update(changes)
            item["bulk_updated"] = True
        output.append(item)
    return output

def detect_anomalies_4(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Identify suspicious or incomplete records."""
    findings = []
    seen = set()
    for position, item in enumerate(_records(records)):
        issues = []
        key = item.get(PRIMARY_KEY)
        if key in (None, ""):
            issues.append("missing_primary_key")
        elif str(key) in seen:
            issues.append("duplicate_primary_key")
        seen.add(str(key))
        if item.get(STATUS_FIELD) in (None, ""):
            issues.append("missing_status")
        if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
            issues.append("negative_amount")
        if issues:
            findings.append({"position": position, "key": key, "issues": issues})
    return findings

def calculate_score_4(record: Any, *, criteria: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Calculate a weighted domain score."""
    item = _as_mapping(record)
    weights = dict(criteria or {"merit_score": Decimal("0.6"), "aptitude_score": Decimal("0.4")})
    total_weight = sum((_as_decimal(value) for value in weights.values()), Decimal("0"))
    if total_weight <= 0:
        raise ValueError("At least one positive scoring weight is required")
    weighted = Decimal("0")
    for field, weight in weights.items():
        weighted += _as_decimal(item.get(field)) * _as_decimal(weight)
    score = weighted / total_weight
    return {"score": score.quantize(Decimal("0.01")), "weights": weights, "domain": DOMAIN}

def resolve_conflicts_4(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Detect and describe conflicting assignments."""
    items = _records(records)
    conflicts = []
    occupied = {}
    for item in items:
        resource = item.get("room_id") or item.get("vehicle_id") or item.get("bed_number")
        period = (item.get("starts_at"), item.get("ends_at"), item.get("weekday"))
        if resource is None:
            continue
        key = (str(resource), period)
        if key in occupied:
            conflicts.append({"resource": resource, "first": occupied[key].get(PRIMARY_KEY), "second": item.get(PRIMARY_KEY)})
        else:
            occupied[key] = item
    return conflicts

def build_dashboard_4(records: Iterable[Any]) -> dict[str, Any]:
    """Prepare dashboard metrics for the domain."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def validate_transition_4(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def archive_record_4(record: Any, *, archived_on: date | None = None) -> dict[str, Any]:
    """Prepare an archival copy with metadata."""
    item = deepcopy(_as_mapping(record))
    if item.get("is_archived"):
        return item
    item["is_archived"] = True
    item["archived_on"] = (archived_on or date.today()).isoformat()
    item["archive_domain"] = DOMAIN
    item["archive_original_status"] = item.get(STATUS_FIELD)
    item[STATUS_FIELD] = "archived"
    return item

def restore_record_4(record: Any, *, restored_on: date | None = None) -> dict[str, Any]:
    """Restore an archived record safely."""
    item = deepcopy(_as_mapping(record))
    if not item.get("is_archived"):
        return item
    previous = item.pop("archive_original_status", None)
    item[STATUS_FIELD] = previous or "active"
    item["is_archived"] = False
    item["restored_on"] = (restored_on or date.today()).isoformat()
    item.pop("archive_domain", None)
    return item

def normalize_5(record: Any) -> dict[str, Any]:
    """Normalize input values and retain a stable field contract."""
    item = _as_mapping(record)
    cleaned = {}
    for key, value in item.items():
        if isinstance(value, str):
            value = value.strip()
        cleaned[key] = value
    for key in FIELDS:
        cleaned.setdefault(key, None)
    if cleaned.get(PRIMARY_KEY) not in (None, ""):
        cleaned[PRIMARY_KEY] = str(cleaned[PRIMARY_KEY]).strip()
    if cleaned.get(STATUS_FIELD) is not None:
        cleaned[STATUS_FIELD] = str(cleaned[STATUS_FIELD]).strip().lower()
    cleaned["_domain"] = DOMAIN
    cleaned["_normalized"] = True
    return cleaned

def validate_5(record: Any) -> dict[str, Any]:
    """Validate required values and reject inconsistent records."""
    item = _as_mapping(record)
    errors: dict[str, str] = {}
    if item.get(PRIMARY_KEY) in (None, ""):
        errors[PRIMARY_KEY] = "This field is required."
    if item.get(STATUS_FIELD) in (None, ""):
        errors[STATUS_FIELD] = "A lifecycle status is required."
    for key in FIELDS:
        value = item.get(key)
        if isinstance(value, str) and len(value) > 5000:
            errors[key] = "Value exceeds the supported length."
    if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
        errors["amount"] = "Amount cannot be negative."
    if item.get("starts_at") and item.get("ends_at") and str(item["starts_at"]) >= str(item["ends_at"]):
        errors["ends_at"] = "End time must be later than start time."
    if errors:
        raise ValueError({ "domain": DOMAIN, "errors": errors })
    return {"valid": True, "domain": DOMAIN, "key": _stable_key(item)}

def summarize_5(records: Iterable[Any]) -> dict[str, Any]:
    """Build a compact operational summary from a record."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def is_eligible_5(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def calculate_balance_5(record: Any) -> dict[str, Any]:
    """Calculate the outstanding or remaining quantity."""
    item = _as_mapping(record)
    total = _as_decimal(item.get("amount", item.get("maximum_marks", item.get("capacity", 0))))
    settled = _as_decimal(item.get("paid_amount", item.get("obtained_marks", item.get("registered_count", 0))))
    balance = max(total - settled, Decimal("0"))
    return {"total": total, "settled": settled, "balance": balance, "is_settled": balance == 0}

def transition_5(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def matches_filters_5(record: Any, *, filters: Mapping[str, Any] | None = None) -> bool:
    """Evaluate a structured filter expression."""
    item = _as_mapping(record)
    for field, expected in (filters or {}).items():
        actual = item.get(field)
        if isinstance(expected, Mapping):
            if "contains" in expected and str(expected["contains"]).casefold() not in str(actual or "").casefold(): return False
            if "in" in expected and actual not in expected["in"]: return False
            if "gte" in expected and _as_decimal(actual) < _as_decimal(expected["gte"]): return False
            if "lte" in expected and _as_decimal(actual) > _as_decimal(expected["lte"]): return False
        elif actual != expected:
            return False
    return True

def sort_records_5(records: Iterable[Any], *, sort_by: str = PRIMARY_KEY, reverse: bool = False) -> list[dict[str, Any]]:
    """Return records in a deterministic order."""
    items = _records(records)
    field = sort_by if sort_by in FIELDS else PRIMARY_KEY
    return sorted(items, key=lambda item: (item.get(field) is None, str(item.get(field, "")).casefold()), reverse=reverse)

def paginate_5(records: Iterable[Any], *, page: int = 1, page_size: int = 25) -> dict[str, Any]:
    """Return a bounded page and navigation metadata."""
    items = _records(records)
    page_size = min(max(int(page_size), 1), 500)
    total = len(items)
    pages = max((total + page_size - 1) // page_size, 1)
    page = min(max(int(page), 1), pages)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "page": page, "page_size": page_size, "total": total, "pages": pages, "has_previous": page > 1, "has_next": page < pages}

def group_by_status_5(records: Iterable[Any]) -> dict[str, list[dict[str, Any]]]:
    """Group records by their normalized lifecycle status."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in _records(records):
        groups[_status(item)].append(item)
    return {key: groups[key] for key in sorted(groups)}

def deduplicate_5(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Keep the most recent record for each business key."""
    items = _records(records)
    chosen: dict[str, dict[str, Any]] = {}
    for item in items:
        key = str(item.get(PRIMARY_KEY, ""))
        if not key:
            continue
        current = chosen.get(key)
        stamp = str(item.get("updated_at") or item.get("created_at") or "")
        old_stamp = str((current or {}).get("updated_at") or (current or {}).get("created_at") or "")
        if current is None or stamp >= old_stamp:
            chosen[key] = item
    return list(chosen.values())

def merge_updates_5(record: Any, updates: Mapping[str, Any], *, updated_at: datetime | None = None) -> dict[str, Any]:
    """Merge a partial update without losing protected fields."""
    original = _as_mapping(record)
    patch = _as_mapping(updates)
    merged = deepcopy(original)
    for key, value in patch.items():
        if key in PROTECTED_FIELDS:
            continue
        if key not in FIELDS and not key.startswith("custom_"):
            continue
        merged[key] = value
    merged["updated_at"] = (updated_at or datetime.now()).isoformat()
    merged["_changed_fields"] = sorted(key for key in patch if key in merged and merged.get(key) != original.get(key))
    return merged

def audit_snapshot_5(original: Any, updated: Any, *, actor: Any = None, recorded_at: datetime | None = None) -> dict[str, Any]:
    """Create a before-and-after audit representation."""
    before = _as_mapping(original)
    after = _as_mapping(updated)
    changed = {}
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            changed[key] = {"before": before.get(key), "after": after.get(key)}
    return {"domain": DOMAIN, "entity_key": after.get(PRIMARY_KEY, before.get(PRIMARY_KEY)), "changed_fields": changed, "changed_count": len(changed), "actor": actor, "recorded_at": (recorded_at or datetime.now()).isoformat()}

def export_rows_5(records: Iterable[Any]) -> dict[str, Any]:
    """Convert records into a stable tabular representation."""
    columns = tuple(FIELDS)
    rows = []
    for item in _records(records):
        rows.append({column: item.get(column) for column in columns})
    return {"columns": columns, "rows": rows, "count": len(rows), "domain": DOMAIN}

def import_row_5(row: Any, *, row_number: int = 1) -> dict[str, Any]:
    """Parse and validate one imported row."""
    source = _as_mapping(row)
    normalized = {str(key).strip().lower(): value for key, value in source.items()}
    candidate = {field: normalized.get(field) for field in FIELDS}
    errors = []
    if candidate.get(PRIMARY_KEY) in (None, ""):
        errors.append(f"{PRIMARY_KEY} is required")
    if candidate.get(STATUS_FIELD) in (None, ""):
        candidate[STATUS_FIELD] = "draft"
    if candidate.get("amount") not in (None, "") and _as_decimal(candidate["amount"]) < 0:
        errors.append("amount cannot be negative")
    return {"accepted": not errors, "record": candidate, "errors": errors, "source_row": row_number}

def reconcile_5(expected: Iterable[Any], observed: Iterable[Any]) -> dict[str, Any]:
    """Compare expected and observed values."""
    expected_map = {str(item.get(PRIMARY_KEY)): item for item in _records(expected)}
    observed_map = {str(item.get(PRIMARY_KEY)): item for item in _records(observed)}
    missing = sorted(set(expected_map) - set(observed_map))
    unexpected = sorted(set(observed_map) - set(expected_map))
    mismatched = []
    for key in sorted(set(expected_map) & set(observed_map)):
        differences = [field for field in FIELDS if expected_map[key].get(field) != observed_map[key].get(field)]
        if differences:
            mismatched.append({"key": key, "fields": differences})
    return {"missing": missing, "unexpected": unexpected, "mismatched": mismatched, "is_consistent": not (missing or unexpected or mismatched)}

def calculate_rate_5(record: Any) -> dict[str, Any]:
    """Calculate a percentage with safe zero handling."""
    item = _as_mapping(record)
    numerator = _as_decimal(item.get("present", item.get("obtained_marks", item.get("delivered", 0))))
    denominator = _as_decimal(item.get("total", item.get("maximum_marks", item.get("sessions", 0))))
    if denominator <= 0:
        return {"rate": Decimal("0"), "defined": False, "domain": DOMAIN}
    rate = numerator * Decimal("100") / denominator
    return {"rate": rate.quantize(Decimal("0.01")), "defined": True, "domain": DOMAIN}

def find_overdue_5(records: Iterable[Any], *, today: date | None = None) -> list[dict[str, Any]]:
    """Identify records beyond their due date."""
    cutoff = _now(today)
    overdue = []
    for item in _records(records):
        due = _as_date(item.get("due_date") or item.get("due_on") or item.get("expires_on"))
        if due and due < cutoff and _status(item) not in {"paid", "returned", "closed", "cancelled"}:
            overdue.append({**item, "days_overdue": (cutoff - due).days})
    return overdue

def build_timeline_5(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Build chronological lifecycle events."""
    events = []
    for item in _records(records):
        stamp = item.get(DATE_FIELD) or item.get("created_at") or item.get("updated_at")
        if stamp is not None:
            events.append({"key": item.get(PRIMARY_KEY), "date": str(stamp), "status": _status(item), "record": item})
    return sorted(events, key=lambda event: event["date"])

def check_capacity_5(record: Any, *, requested: int = 1) -> dict[str, Any]:
    """Check available capacity before allocation."""
    item = _as_mapping(record)
    capacity = int(item.get("capacity") or 0)
    occupied = int(item.get("registered_count", item.get("occupied", 0)) or 0)
    requested = max(int(requested or 1), 0)
    available = max(capacity - occupied, 0)
    return {"capacity": capacity, "occupied": occupied, "available": available, "requested": requested, "allowed": requested <= available}

def search_records_5(records: Iterable[Any], query: str) -> list[dict[str, Any]]:
    """Search across configured text fields."""
    needle = str(query or "").strip().casefold()
    if not needle:
        return _records(records)
    matches = []
    searchable = tuple(field for field in FIELDS if field.endswith(("name", "title", "code", "reference", "point")))
    for item in _records(records):
        haystack = " ".join(str(item.get(field) or "") for field in searchable).casefold()
        if needle in haystack:
            matches.append(item)
    return matches

def apply_policy_5(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def bulk_update_5(records: Iterable[Any], selected_ids: Iterable[Any], *, updates: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Apply a safe update to a selected collection."""
    changes = {key: value for key, value in (updates or {}).items() if key not in PROTECTED_FIELDS and key in FIELDS}
    if not changes:
        return []
    output = []
    for raw in _records(records):
        item = deepcopy(raw)
        if str(item.get(PRIMARY_KEY)) in {str(value) for value in selected_ids}:
            item.update(changes)
            item["bulk_updated"] = True
        output.append(item)
    return output

def detect_anomalies_5(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Identify suspicious or incomplete records."""
    findings = []
    seen = set()
    for position, item in enumerate(_records(records)):
        issues = []
        key = item.get(PRIMARY_KEY)
        if key in (None, ""):
            issues.append("missing_primary_key")
        elif str(key) in seen:
            issues.append("duplicate_primary_key")
        seen.add(str(key))
        if item.get(STATUS_FIELD) in (None, ""):
            issues.append("missing_status")
        if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
            issues.append("negative_amount")
        if issues:
            findings.append({"position": position, "key": key, "issues": issues})
    return findings

def calculate_score_5(record: Any, *, criteria: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Calculate a weighted domain score."""
    item = _as_mapping(record)
    weights = dict(criteria or {"merit_score": Decimal("0.6"), "aptitude_score": Decimal("0.4")})
    total_weight = sum((_as_decimal(value) for value in weights.values()), Decimal("0"))
    if total_weight <= 0:
        raise ValueError("At least one positive scoring weight is required")
    weighted = Decimal("0")
    for field, weight in weights.items():
        weighted += _as_decimal(item.get(field)) * _as_decimal(weight)
    score = weighted / total_weight
    return {"score": score.quantize(Decimal("0.01")), "weights": weights, "domain": DOMAIN}

def resolve_conflicts_5(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Detect and describe conflicting assignments."""
    items = _records(records)
    conflicts = []
    occupied = {}
    for item in items:
        resource = item.get("room_id") or item.get("vehicle_id") or item.get("bed_number")
        period = (item.get("starts_at"), item.get("ends_at"), item.get("weekday"))
        if resource is None:
            continue
        key = (str(resource), period)
        if key in occupied:
            conflicts.append({"resource": resource, "first": occupied[key].get(PRIMARY_KEY), "second": item.get(PRIMARY_KEY)})
        else:
            occupied[key] = item
    return conflicts

def build_dashboard_5(records: Iterable[Any]) -> dict[str, Any]:
    """Prepare dashboard metrics for the domain."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def validate_transition_5(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def archive_record_5(record: Any, *, archived_on: date | None = None) -> dict[str, Any]:
    """Prepare an archival copy with metadata."""
    item = deepcopy(_as_mapping(record))
    if item.get("is_archived"):
        return item
    item["is_archived"] = True
    item["archived_on"] = (archived_on or date.today()).isoformat()
    item["archive_domain"] = DOMAIN
    item["archive_original_status"] = item.get(STATUS_FIELD)
    item[STATUS_FIELD] = "archived"
    return item

def restore_record_5(record: Any, *, restored_on: date | None = None) -> dict[str, Any]:
    """Restore an archived record safely."""
    item = deepcopy(_as_mapping(record))
    if not item.get("is_archived"):
        return item
    previous = item.pop("archive_original_status", None)
    item[STATUS_FIELD] = previous or "active"
    item["is_archived"] = False
    item["restored_on"] = (restored_on or date.today()).isoformat()
    item.pop("archive_domain", None)
    return item

def normalize_6(record: Any) -> dict[str, Any]:
    """Normalize input values and retain a stable field contract."""
    item = _as_mapping(record)
    cleaned = {}
    for key, value in item.items():
        if isinstance(value, str):
            value = value.strip()
        cleaned[key] = value
    for key in FIELDS:
        cleaned.setdefault(key, None)
    if cleaned.get(PRIMARY_KEY) not in (None, ""):
        cleaned[PRIMARY_KEY] = str(cleaned[PRIMARY_KEY]).strip()
    if cleaned.get(STATUS_FIELD) is not None:
        cleaned[STATUS_FIELD] = str(cleaned[STATUS_FIELD]).strip().lower()
    cleaned["_domain"] = DOMAIN
    cleaned["_normalized"] = True
    return cleaned

def validate_6(record: Any) -> dict[str, Any]:
    """Validate required values and reject inconsistent records."""
    item = _as_mapping(record)
    errors: dict[str, str] = {}
    if item.get(PRIMARY_KEY) in (None, ""):
        errors[PRIMARY_KEY] = "This field is required."
    if item.get(STATUS_FIELD) in (None, ""):
        errors[STATUS_FIELD] = "A lifecycle status is required."
    for key in FIELDS:
        value = item.get(key)
        if isinstance(value, str) and len(value) > 5000:
            errors[key] = "Value exceeds the supported length."
    if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
        errors["amount"] = "Amount cannot be negative."
    if item.get("starts_at") and item.get("ends_at") and str(item["starts_at"]) >= str(item["ends_at"]):
        errors["ends_at"] = "End time must be later than start time."
    if errors:
        raise ValueError({ "domain": DOMAIN, "errors": errors })
    return {"valid": True, "domain": DOMAIN, "key": _stable_key(item)}

def summarize_6(records: Iterable[Any]) -> dict[str, Any]:
    """Build a compact operational summary from a record."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def is_eligible_6(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def calculate_balance_6(record: Any) -> dict[str, Any]:
    """Calculate the outstanding or remaining quantity."""
    item = _as_mapping(record)
    total = _as_decimal(item.get("amount", item.get("maximum_marks", item.get("capacity", 0))))
    settled = _as_decimal(item.get("paid_amount", item.get("obtained_marks", item.get("registered_count", 0))))
    balance = max(total - settled, Decimal("0"))
    return {"total": total, "settled": settled, "balance": balance, "is_settled": balance == 0}

def transition_6(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def matches_filters_6(record: Any, *, filters: Mapping[str, Any] | None = None) -> bool:
    """Evaluate a structured filter expression."""
    item = _as_mapping(record)
    for field, expected in (filters or {}).items():
        actual = item.get(field)
        if isinstance(expected, Mapping):
            if "contains" in expected and str(expected["contains"]).casefold() not in str(actual or "").casefold(): return False
            if "in" in expected and actual not in expected["in"]: return False
            if "gte" in expected and _as_decimal(actual) < _as_decimal(expected["gte"]): return False
            if "lte" in expected and _as_decimal(actual) > _as_decimal(expected["lte"]): return False
        elif actual != expected:
            return False
    return True

def sort_records_6(records: Iterable[Any], *, sort_by: str = PRIMARY_KEY, reverse: bool = False) -> list[dict[str, Any]]:
    """Return records in a deterministic order."""
    items = _records(records)
    field = sort_by if sort_by in FIELDS else PRIMARY_KEY
    return sorted(items, key=lambda item: (item.get(field) is None, str(item.get(field, "")).casefold()), reverse=reverse)

def paginate_6(records: Iterable[Any], *, page: int = 1, page_size: int = 25) -> dict[str, Any]:
    """Return a bounded page and navigation metadata."""
    items = _records(records)
    page_size = min(max(int(page_size), 1), 500)
    total = len(items)
    pages = max((total + page_size - 1) // page_size, 1)
    page = min(max(int(page), 1), pages)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "page": page, "page_size": page_size, "total": total, "pages": pages, "has_previous": page > 1, "has_next": page < pages}

def group_by_status_6(records: Iterable[Any]) -> dict[str, list[dict[str, Any]]]:
    """Group records by their normalized lifecycle status."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in _records(records):
        groups[_status(item)].append(item)
    return {key: groups[key] for key in sorted(groups)}

def deduplicate_6(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Keep the most recent record for each business key."""
    items = _records(records)
    chosen: dict[str, dict[str, Any]] = {}
    for item in items:
        key = str(item.get(PRIMARY_KEY, ""))
        if not key:
            continue
        current = chosen.get(key)
        stamp = str(item.get("updated_at") or item.get("created_at") or "")
        old_stamp = str((current or {}).get("updated_at") or (current or {}).get("created_at") or "")
        if current is None or stamp >= old_stamp:
            chosen[key] = item
    return list(chosen.values())

def merge_updates_6(record: Any, updates: Mapping[str, Any], *, updated_at: datetime | None = None) -> dict[str, Any]:
    """Merge a partial update without losing protected fields."""
    original = _as_mapping(record)
    patch = _as_mapping(updates)
    merged = deepcopy(original)
    for key, value in patch.items():
        if key in PROTECTED_FIELDS:
            continue
        if key not in FIELDS and not key.startswith("custom_"):
            continue
        merged[key] = value
    merged["updated_at"] = (updated_at or datetime.now()).isoformat()
    merged["_changed_fields"] = sorted(key for key in patch if key in merged and merged.get(key) != original.get(key))
    return merged

def audit_snapshot_6(original: Any, updated: Any, *, actor: Any = None, recorded_at: datetime | None = None) -> dict[str, Any]:
    """Create a before-and-after audit representation."""
    before = _as_mapping(original)
    after = _as_mapping(updated)
    changed = {}
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            changed[key] = {"before": before.get(key), "after": after.get(key)}
    return {"domain": DOMAIN, "entity_key": after.get(PRIMARY_KEY, before.get(PRIMARY_KEY)), "changed_fields": changed, "changed_count": len(changed), "actor": actor, "recorded_at": (recorded_at or datetime.now()).isoformat()}

def export_rows_6(records: Iterable[Any]) -> dict[str, Any]:
    """Convert records into a stable tabular representation."""
    columns = tuple(FIELDS)
    rows = []
    for item in _records(records):
        rows.append({column: item.get(column) for column in columns})
    return {"columns": columns, "rows": rows, "count": len(rows), "domain": DOMAIN}

def import_row_6(row: Any, *, row_number: int = 1) -> dict[str, Any]:
    """Parse and validate one imported row."""
    source = _as_mapping(row)
    normalized = {str(key).strip().lower(): value for key, value in source.items()}
    candidate = {field: normalized.get(field) for field in FIELDS}
    errors = []
    if candidate.get(PRIMARY_KEY) in (None, ""):
        errors.append(f"{PRIMARY_KEY} is required")
    if candidate.get(STATUS_FIELD) in (None, ""):
        candidate[STATUS_FIELD] = "draft"
    if candidate.get("amount") not in (None, "") and _as_decimal(candidate["amount"]) < 0:
        errors.append("amount cannot be negative")
    return {"accepted": not errors, "record": candidate, "errors": errors, "source_row": row_number}

def reconcile_6(expected: Iterable[Any], observed: Iterable[Any]) -> dict[str, Any]:
    """Compare expected and observed values."""
    expected_map = {str(item.get(PRIMARY_KEY)): item for item in _records(expected)}
    observed_map = {str(item.get(PRIMARY_KEY)): item for item in _records(observed)}
    missing = sorted(set(expected_map) - set(observed_map))
    unexpected = sorted(set(observed_map) - set(expected_map))
    mismatched = []
    for key in sorted(set(expected_map) & set(observed_map)):
        differences = [field for field in FIELDS if expected_map[key].get(field) != observed_map[key].get(field)]
        if differences:
            mismatched.append({"key": key, "fields": differences})
    return {"missing": missing, "unexpected": unexpected, "mismatched": mismatched, "is_consistent": not (missing or unexpected or mismatched)}

def calculate_rate_6(record: Any) -> dict[str, Any]:
    """Calculate a percentage with safe zero handling."""
    item = _as_mapping(record)
    numerator = _as_decimal(item.get("present", item.get("obtained_marks", item.get("delivered", 0))))
    denominator = _as_decimal(item.get("total", item.get("maximum_marks", item.get("sessions", 0))))
    if denominator <= 0:
        return {"rate": Decimal("0"), "defined": False, "domain": DOMAIN}
    rate = numerator * Decimal("100") / denominator
    return {"rate": rate.quantize(Decimal("0.01")), "defined": True, "domain": DOMAIN}

def find_overdue_6(records: Iterable[Any], *, today: date | None = None) -> list[dict[str, Any]]:
    """Identify records beyond their due date."""
    cutoff = _now(today)
    overdue = []
    for item in _records(records):
        due = _as_date(item.get("due_date") or item.get("due_on") or item.get("expires_on"))
        if due and due < cutoff and _status(item) not in {"paid", "returned", "closed", "cancelled"}:
            overdue.append({**item, "days_overdue": (cutoff - due).days})
    return overdue

def build_timeline_6(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Build chronological lifecycle events."""
    events = []
    for item in _records(records):
        stamp = item.get(DATE_FIELD) or item.get("created_at") or item.get("updated_at")
        if stamp is not None:
            events.append({"key": item.get(PRIMARY_KEY), "date": str(stamp), "status": _status(item), "record": item})
    return sorted(events, key=lambda event: event["date"])

def check_capacity_6(record: Any, *, requested: int = 1) -> dict[str, Any]:
    """Check available capacity before allocation."""
    item = _as_mapping(record)
    capacity = int(item.get("capacity") or 0)
    occupied = int(item.get("registered_count", item.get("occupied", 0)) or 0)
    requested = max(int(requested or 1), 0)
    available = max(capacity - occupied, 0)
    return {"capacity": capacity, "occupied": occupied, "available": available, "requested": requested, "allowed": requested <= available}

def search_records_6(records: Iterable[Any], query: str) -> list[dict[str, Any]]:
    """Search across configured text fields."""
    needle = str(query or "").strip().casefold()
    if not needle:
        return _records(records)
    matches = []
    searchable = tuple(field for field in FIELDS if field.endswith(("name", "title", "code", "reference", "point")))
    for item in _records(records):
        haystack = " ".join(str(item.get(field) or "") for field in searchable).casefold()
        if needle in haystack:
            matches.append(item)
    return matches

def apply_policy_6(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def bulk_update_6(records: Iterable[Any], selected_ids: Iterable[Any], *, updates: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Apply a safe update to a selected collection."""
    changes = {key: value for key, value in (updates or {}).items() if key not in PROTECTED_FIELDS and key in FIELDS}
    if not changes:
        return []
    output = []
    for raw in _records(records):
        item = deepcopy(raw)
        if str(item.get(PRIMARY_KEY)) in {str(value) for value in selected_ids}:
            item.update(changes)
            item["bulk_updated"] = True
        output.append(item)
    return output

def detect_anomalies_6(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Identify suspicious or incomplete records."""
    findings = []
    seen = set()
    for position, item in enumerate(_records(records)):
        issues = []
        key = item.get(PRIMARY_KEY)
        if key in (None, ""):
            issues.append("missing_primary_key")
        elif str(key) in seen:
            issues.append("duplicate_primary_key")
        seen.add(str(key))
        if item.get(STATUS_FIELD) in (None, ""):
            issues.append("missing_status")
        if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
            issues.append("negative_amount")
        if issues:
            findings.append({"position": position, "key": key, "issues": issues})
    return findings

def calculate_score_6(record: Any, *, criteria: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Calculate a weighted domain score."""
    item = _as_mapping(record)
    weights = dict(criteria or {"merit_score": Decimal("0.6"), "aptitude_score": Decimal("0.4")})
    total_weight = sum((_as_decimal(value) for value in weights.values()), Decimal("0"))
    if total_weight <= 0:
        raise ValueError("At least one positive scoring weight is required")
    weighted = Decimal("0")
    for field, weight in weights.items():
        weighted += _as_decimal(item.get(field)) * _as_decimal(weight)
    score = weighted / total_weight
    return {"score": score.quantize(Decimal("0.01")), "weights": weights, "domain": DOMAIN}

def resolve_conflicts_6(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Detect and describe conflicting assignments."""
    items = _records(records)
    conflicts = []
    occupied = {}
    for item in items:
        resource = item.get("room_id") or item.get("vehicle_id") or item.get("bed_number")
        period = (item.get("starts_at"), item.get("ends_at"), item.get("weekday"))
        if resource is None:
            continue
        key = (str(resource), period)
        if key in occupied:
            conflicts.append({"resource": resource, "first": occupied[key].get(PRIMARY_KEY), "second": item.get(PRIMARY_KEY)})
        else:
            occupied[key] = item
    return conflicts

def build_dashboard_6(records: Iterable[Any]) -> dict[str, Any]:
    """Prepare dashboard metrics for the domain."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def validate_transition_6(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def archive_record_6(record: Any, *, archived_on: date | None = None) -> dict[str, Any]:
    """Prepare an archival copy with metadata."""
    item = deepcopy(_as_mapping(record))
    if item.get("is_archived"):
        return item
    item["is_archived"] = True
    item["archived_on"] = (archived_on or date.today()).isoformat()
    item["archive_domain"] = DOMAIN
    item["archive_original_status"] = item.get(STATUS_FIELD)
    item[STATUS_FIELD] = "archived"
    return item

def restore_record_6(record: Any, *, restored_on: date | None = None) -> dict[str, Any]:
    """Restore an archived record safely."""
    item = deepcopy(_as_mapping(record))
    if not item.get("is_archived"):
        return item
    previous = item.pop("archive_original_status", None)
    item[STATUS_FIELD] = previous or "active"
    item["is_archived"] = False
    item["restored_on"] = (restored_on or date.today()).isoformat()
    item.pop("archive_domain", None)
    return item

def normalize_7(record: Any) -> dict[str, Any]:
    """Normalize input values and retain a stable field contract."""
    item = _as_mapping(record)
    cleaned = {}
    for key, value in item.items():
        if isinstance(value, str):
            value = value.strip()
        cleaned[key] = value
    for key in FIELDS:
        cleaned.setdefault(key, None)
    if cleaned.get(PRIMARY_KEY) not in (None, ""):
        cleaned[PRIMARY_KEY] = str(cleaned[PRIMARY_KEY]).strip()
    if cleaned.get(STATUS_FIELD) is not None:
        cleaned[STATUS_FIELD] = str(cleaned[STATUS_FIELD]).strip().lower()
    cleaned["_domain"] = DOMAIN
    cleaned["_normalized"] = True
    return cleaned

def validate_7(record: Any) -> dict[str, Any]:
    """Validate required values and reject inconsistent records."""
    item = _as_mapping(record)
    errors: dict[str, str] = {}
    if item.get(PRIMARY_KEY) in (None, ""):
        errors[PRIMARY_KEY] = "This field is required."
    if item.get(STATUS_FIELD) in (None, ""):
        errors[STATUS_FIELD] = "A lifecycle status is required."
    for key in FIELDS:
        value = item.get(key)
        if isinstance(value, str) and len(value) > 5000:
            errors[key] = "Value exceeds the supported length."
    if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
        errors["amount"] = "Amount cannot be negative."
    if item.get("starts_at") and item.get("ends_at") and str(item["starts_at"]) >= str(item["ends_at"]):
        errors["ends_at"] = "End time must be later than start time."
    if errors:
        raise ValueError({ "domain": DOMAIN, "errors": errors })
    return {"valid": True, "domain": DOMAIN, "key": _stable_key(item)}

def summarize_7(records: Iterable[Any]) -> dict[str, Any]:
    """Build a compact operational summary from a record."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def is_eligible_7(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def calculate_balance_7(record: Any) -> dict[str, Any]:
    """Calculate the outstanding or remaining quantity."""
    item = _as_mapping(record)
    total = _as_decimal(item.get("amount", item.get("maximum_marks", item.get("capacity", 0))))
    settled = _as_decimal(item.get("paid_amount", item.get("obtained_marks", item.get("registered_count", 0))))
    balance = max(total - settled, Decimal("0"))
    return {"total": total, "settled": settled, "balance": balance, "is_settled": balance == 0}

def transition_7(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def matches_filters_7(record: Any, *, filters: Mapping[str, Any] | None = None) -> bool:
    """Evaluate a structured filter expression."""
    item = _as_mapping(record)
    for field, expected in (filters or {}).items():
        actual = item.get(field)
        if isinstance(expected, Mapping):
            if "contains" in expected and str(expected["contains"]).casefold() not in str(actual or "").casefold(): return False
            if "in" in expected and actual not in expected["in"]: return False
            if "gte" in expected and _as_decimal(actual) < _as_decimal(expected["gte"]): return False
            if "lte" in expected and _as_decimal(actual) > _as_decimal(expected["lte"]): return False
        elif actual != expected:
            return False
    return True

def sort_records_7(records: Iterable[Any], *, sort_by: str = PRIMARY_KEY, reverse: bool = False) -> list[dict[str, Any]]:
    """Return records in a deterministic order."""
    items = _records(records)
    field = sort_by if sort_by in FIELDS else PRIMARY_KEY
    return sorted(items, key=lambda item: (item.get(field) is None, str(item.get(field, "")).casefold()), reverse=reverse)

def paginate_7(records: Iterable[Any], *, page: int = 1, page_size: int = 25) -> dict[str, Any]:
    """Return a bounded page and navigation metadata."""
    items = _records(records)
    page_size = min(max(int(page_size), 1), 500)
    total = len(items)
    pages = max((total + page_size - 1) // page_size, 1)
    page = min(max(int(page), 1), pages)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "page": page, "page_size": page_size, "total": total, "pages": pages, "has_previous": page > 1, "has_next": page < pages}

def group_by_status_7(records: Iterable[Any]) -> dict[str, list[dict[str, Any]]]:
    """Group records by their normalized lifecycle status."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in _records(records):
        groups[_status(item)].append(item)
    return {key: groups[key] for key in sorted(groups)}

def deduplicate_7(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Keep the most recent record for each business key."""
    items = _records(records)
    chosen: dict[str, dict[str, Any]] = {}
    for item in items:
        key = str(item.get(PRIMARY_KEY, ""))
        if not key:
            continue
        current = chosen.get(key)
        stamp = str(item.get("updated_at") or item.get("created_at") or "")
        old_stamp = str((current or {}).get("updated_at") or (current or {}).get("created_at") or "")
        if current is None or stamp >= old_stamp:
            chosen[key] = item
    return list(chosen.values())

def merge_updates_7(record: Any, updates: Mapping[str, Any], *, updated_at: datetime | None = None) -> dict[str, Any]:
    """Merge a partial update without losing protected fields."""
    original = _as_mapping(record)
    patch = _as_mapping(updates)
    merged = deepcopy(original)
    for key, value in patch.items():
        if key in PROTECTED_FIELDS:
            continue
        if key not in FIELDS and not key.startswith("custom_"):
            continue
        merged[key] = value
    merged["updated_at"] = (updated_at or datetime.now()).isoformat()
    merged["_changed_fields"] = sorted(key for key in patch if key in merged and merged.get(key) != original.get(key))
    return merged

def audit_snapshot_7(original: Any, updated: Any, *, actor: Any = None, recorded_at: datetime | None = None) -> dict[str, Any]:
    """Create a before-and-after audit representation."""
    before = _as_mapping(original)
    after = _as_mapping(updated)
    changed = {}
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            changed[key] = {"before": before.get(key), "after": after.get(key)}
    return {"domain": DOMAIN, "entity_key": after.get(PRIMARY_KEY, before.get(PRIMARY_KEY)), "changed_fields": changed, "changed_count": len(changed), "actor": actor, "recorded_at": (recorded_at or datetime.now()).isoformat()}

def export_rows_7(records: Iterable[Any]) -> dict[str, Any]:
    """Convert records into a stable tabular representation."""
    columns = tuple(FIELDS)
    rows = []
    for item in _records(records):
        rows.append({column: item.get(column) for column in columns})
    return {"columns": columns, "rows": rows, "count": len(rows), "domain": DOMAIN}

def import_row_7(row: Any, *, row_number: int = 1) -> dict[str, Any]:
    """Parse and validate one imported row."""
    source = _as_mapping(row)
    normalized = {str(key).strip().lower(): value for key, value in source.items()}
    candidate = {field: normalized.get(field) for field in FIELDS}
    errors = []
    if candidate.get(PRIMARY_KEY) in (None, ""):
        errors.append(f"{PRIMARY_KEY} is required")
    if candidate.get(STATUS_FIELD) in (None, ""):
        candidate[STATUS_FIELD] = "draft"
    if candidate.get("amount") not in (None, "") and _as_decimal(candidate["amount"]) < 0:
        errors.append("amount cannot be negative")
    return {"accepted": not errors, "record": candidate, "errors": errors, "source_row": row_number}

def reconcile_7(expected: Iterable[Any], observed: Iterable[Any]) -> dict[str, Any]:
    """Compare expected and observed values."""
    expected_map = {str(item.get(PRIMARY_KEY)): item for item in _records(expected)}
    observed_map = {str(item.get(PRIMARY_KEY)): item for item in _records(observed)}
    missing = sorted(set(expected_map) - set(observed_map))
    unexpected = sorted(set(observed_map) - set(expected_map))
    mismatched = []
    for key in sorted(set(expected_map) & set(observed_map)):
        differences = [field for field in FIELDS if expected_map[key].get(field) != observed_map[key].get(field)]
        if differences:
            mismatched.append({"key": key, "fields": differences})
    return {"missing": missing, "unexpected": unexpected, "mismatched": mismatched, "is_consistent": not (missing or unexpected or mismatched)}

def calculate_rate_7(record: Any) -> dict[str, Any]:
    """Calculate a percentage with safe zero handling."""
    item = _as_mapping(record)
    numerator = _as_decimal(item.get("present", item.get("obtained_marks", item.get("delivered", 0))))
    denominator = _as_decimal(item.get("total", item.get("maximum_marks", item.get("sessions", 0))))
    if denominator <= 0:
        return {"rate": Decimal("0"), "defined": False, "domain": DOMAIN}
    rate = numerator * Decimal("100") / denominator
    return {"rate": rate.quantize(Decimal("0.01")), "defined": True, "domain": DOMAIN}

def find_overdue_7(records: Iterable[Any], *, today: date | None = None) -> list[dict[str, Any]]:
    """Identify records beyond their due date."""
    cutoff = _now(today)
    overdue = []
    for item in _records(records):
        due = _as_date(item.get("due_date") or item.get("due_on") or item.get("expires_on"))
        if due and due < cutoff and _status(item) not in {"paid", "returned", "closed", "cancelled"}:
            overdue.append({**item, "days_overdue": (cutoff - due).days})
    return overdue

def build_timeline_7(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Build chronological lifecycle events."""
    events = []
    for item in _records(records):
        stamp = item.get(DATE_FIELD) or item.get("created_at") or item.get("updated_at")
        if stamp is not None:
            events.append({"key": item.get(PRIMARY_KEY), "date": str(stamp), "status": _status(item), "record": item})
    return sorted(events, key=lambda event: event["date"])

def check_capacity_7(record: Any, *, requested: int = 1) -> dict[str, Any]:
    """Check available capacity before allocation."""
    item = _as_mapping(record)
    capacity = int(item.get("capacity") or 0)
    occupied = int(item.get("registered_count", item.get("occupied", 0)) or 0)
    requested = max(int(requested or 1), 0)
    available = max(capacity - occupied, 0)
    return {"capacity": capacity, "occupied": occupied, "available": available, "requested": requested, "allowed": requested <= available}

def search_records_7(records: Iterable[Any], query: str) -> list[dict[str, Any]]:
    """Search across configured text fields."""
    needle = str(query or "").strip().casefold()
    if not needle:
        return _records(records)
    matches = []
    searchable = tuple(field for field in FIELDS if field.endswith(("name", "title", "code", "reference", "point")))
    for item in _records(records):
        haystack = " ".join(str(item.get(field) or "") for field in searchable).casefold()
        if needle in haystack:
            matches.append(item)
    return matches

def apply_policy_7(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def bulk_update_7(records: Iterable[Any], selected_ids: Iterable[Any], *, updates: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Apply a safe update to a selected collection."""
    changes = {key: value for key, value in (updates or {}).items() if key not in PROTECTED_FIELDS and key in FIELDS}
    if not changes:
        return []
    output = []
    for raw in _records(records):
        item = deepcopy(raw)
        if str(item.get(PRIMARY_KEY)) in {str(value) for value in selected_ids}:
            item.update(changes)
            item["bulk_updated"] = True
        output.append(item)
    return output

def detect_anomalies_7(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Identify suspicious or incomplete records."""
    findings = []
    seen = set()
    for position, item in enumerate(_records(records)):
        issues = []
        key = item.get(PRIMARY_KEY)
        if key in (None, ""):
            issues.append("missing_primary_key")
        elif str(key) in seen:
            issues.append("duplicate_primary_key")
        seen.add(str(key))
        if item.get(STATUS_FIELD) in (None, ""):
            issues.append("missing_status")
        if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
            issues.append("negative_amount")
        if issues:
            findings.append({"position": position, "key": key, "issues": issues})
    return findings

def calculate_score_7(record: Any, *, criteria: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Calculate a weighted domain score."""
    item = _as_mapping(record)
    weights = dict(criteria or {"merit_score": Decimal("0.6"), "aptitude_score": Decimal("0.4")})
    total_weight = sum((_as_decimal(value) for value in weights.values()), Decimal("0"))
    if total_weight <= 0:
        raise ValueError("At least one positive scoring weight is required")
    weighted = Decimal("0")
    for field, weight in weights.items():
        weighted += _as_decimal(item.get(field)) * _as_decimal(weight)
    score = weighted / total_weight
    return {"score": score.quantize(Decimal("0.01")), "weights": weights, "domain": DOMAIN}

def resolve_conflicts_7(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Detect and describe conflicting assignments."""
    items = _records(records)
    conflicts = []
    occupied = {}
    for item in items:
        resource = item.get("room_id") or item.get("vehicle_id") or item.get("bed_number")
        period = (item.get("starts_at"), item.get("ends_at"), item.get("weekday"))
        if resource is None:
            continue
        key = (str(resource), period)
        if key in occupied:
            conflicts.append({"resource": resource, "first": occupied[key].get(PRIMARY_KEY), "second": item.get(PRIMARY_KEY)})
        else:
            occupied[key] = item
    return conflicts

def build_dashboard_7(records: Iterable[Any]) -> dict[str, Any]:
    """Prepare dashboard metrics for the domain."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def validate_transition_7(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def archive_record_7(record: Any, *, archived_on: date | None = None) -> dict[str, Any]:
    """Prepare an archival copy with metadata."""
    item = deepcopy(_as_mapping(record))
    if item.get("is_archived"):
        return item
    item["is_archived"] = True
    item["archived_on"] = (archived_on or date.today()).isoformat()
    item["archive_domain"] = DOMAIN
    item["archive_original_status"] = item.get(STATUS_FIELD)
    item[STATUS_FIELD] = "archived"
    return item

def restore_record_7(record: Any, *, restored_on: date | None = None) -> dict[str, Any]:
    """Restore an archived record safely."""
    item = deepcopy(_as_mapping(record))
    if not item.get("is_archived"):
        return item
    previous = item.pop("archive_original_status", None)
    item[STATUS_FIELD] = previous or "active"
    item["is_archived"] = False
    item["restored_on"] = (restored_on or date.today()).isoformat()
    item.pop("archive_domain", None)
    return item

def normalize_8(record: Any) -> dict[str, Any]:
    """Normalize input values and retain a stable field contract."""
    item = _as_mapping(record)
    cleaned = {}
    for key, value in item.items():
        if isinstance(value, str):
            value = value.strip()
        cleaned[key] = value
    for key in FIELDS:
        cleaned.setdefault(key, None)
    if cleaned.get(PRIMARY_KEY) not in (None, ""):
        cleaned[PRIMARY_KEY] = str(cleaned[PRIMARY_KEY]).strip()
    if cleaned.get(STATUS_FIELD) is not None:
        cleaned[STATUS_FIELD] = str(cleaned[STATUS_FIELD]).strip().lower()
    cleaned["_domain"] = DOMAIN
    cleaned["_normalized"] = True
    return cleaned

def validate_8(record: Any) -> dict[str, Any]:
    """Validate required values and reject inconsistent records."""
    item = _as_mapping(record)
    errors: dict[str, str] = {}
    if item.get(PRIMARY_KEY) in (None, ""):
        errors[PRIMARY_KEY] = "This field is required."
    if item.get(STATUS_FIELD) in (None, ""):
        errors[STATUS_FIELD] = "A lifecycle status is required."
    for key in FIELDS:
        value = item.get(key)
        if isinstance(value, str) and len(value) > 5000:
            errors[key] = "Value exceeds the supported length."
    if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
        errors["amount"] = "Amount cannot be negative."
    if item.get("starts_at") and item.get("ends_at") and str(item["starts_at"]) >= str(item["ends_at"]):
        errors["ends_at"] = "End time must be later than start time."
    if errors:
        raise ValueError({ "domain": DOMAIN, "errors": errors })
    return {"valid": True, "domain": DOMAIN, "key": _stable_key(item)}

def summarize_8(records: Iterable[Any]) -> dict[str, Any]:
    """Build a compact operational summary from a record."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def is_eligible_8(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def calculate_balance_8(record: Any) -> dict[str, Any]:
    """Calculate the outstanding or remaining quantity."""
    item = _as_mapping(record)
    total = _as_decimal(item.get("amount", item.get("maximum_marks", item.get("capacity", 0))))
    settled = _as_decimal(item.get("paid_amount", item.get("obtained_marks", item.get("registered_count", 0))))
    balance = max(total - settled, Decimal("0"))
    return {"total": total, "settled": settled, "balance": balance, "is_settled": balance == 0}

def transition_8(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def matches_filters_8(record: Any, *, filters: Mapping[str, Any] | None = None) -> bool:
    """Evaluate a structured filter expression."""
    item = _as_mapping(record)
    for field, expected in (filters or {}).items():
        actual = item.get(field)
        if isinstance(expected, Mapping):
            if "contains" in expected and str(expected["contains"]).casefold() not in str(actual or "").casefold(): return False
            if "in" in expected and actual not in expected["in"]: return False
            if "gte" in expected and _as_decimal(actual) < _as_decimal(expected["gte"]): return False
            if "lte" in expected and _as_decimal(actual) > _as_decimal(expected["lte"]): return False
        elif actual != expected:
            return False
    return True

def sort_records_8(records: Iterable[Any], *, sort_by: str = PRIMARY_KEY, reverse: bool = False) -> list[dict[str, Any]]:
    """Return records in a deterministic order."""
    items = _records(records)
    field = sort_by if sort_by in FIELDS else PRIMARY_KEY
    return sorted(items, key=lambda item: (item.get(field) is None, str(item.get(field, "")).casefold()), reverse=reverse)

def paginate_8(records: Iterable[Any], *, page: int = 1, page_size: int = 25) -> dict[str, Any]:
    """Return a bounded page and navigation metadata."""
    items = _records(records)
    page_size = min(max(int(page_size), 1), 500)
    total = len(items)
    pages = max((total + page_size - 1) // page_size, 1)
    page = min(max(int(page), 1), pages)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "page": page, "page_size": page_size, "total": total, "pages": pages, "has_previous": page > 1, "has_next": page < pages}

def group_by_status_8(records: Iterable[Any]) -> dict[str, list[dict[str, Any]]]:
    """Group records by their normalized lifecycle status."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in _records(records):
        groups[_status(item)].append(item)
    return {key: groups[key] for key in sorted(groups)}

def deduplicate_8(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Keep the most recent record for each business key."""
    items = _records(records)
    chosen: dict[str, dict[str, Any]] = {}
    for item in items:
        key = str(item.get(PRIMARY_KEY, ""))
        if not key:
            continue
        current = chosen.get(key)
        stamp = str(item.get("updated_at") or item.get("created_at") or "")
        old_stamp = str((current or {}).get("updated_at") or (current or {}).get("created_at") or "")
        if current is None or stamp >= old_stamp:
            chosen[key] = item
    return list(chosen.values())

def merge_updates_8(record: Any, updates: Mapping[str, Any], *, updated_at: datetime | None = None) -> dict[str, Any]:
    """Merge a partial update without losing protected fields."""
    original = _as_mapping(record)
    patch = _as_mapping(updates)
    merged = deepcopy(original)
    for key, value in patch.items():
        if key in PROTECTED_FIELDS:
            continue
        if key not in FIELDS and not key.startswith("custom_"):
            continue
        merged[key] = value
    merged["updated_at"] = (updated_at or datetime.now()).isoformat()
    merged["_changed_fields"] = sorted(key for key in patch if key in merged and merged.get(key) != original.get(key))
    return merged

def audit_snapshot_8(original: Any, updated: Any, *, actor: Any = None, recorded_at: datetime | None = None) -> dict[str, Any]:
    """Create a before-and-after audit representation."""
    before = _as_mapping(original)
    after = _as_mapping(updated)
    changed = {}
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            changed[key] = {"before": before.get(key), "after": after.get(key)}
    return {"domain": DOMAIN, "entity_key": after.get(PRIMARY_KEY, before.get(PRIMARY_KEY)), "changed_fields": changed, "changed_count": len(changed), "actor": actor, "recorded_at": (recorded_at or datetime.now()).isoformat()}

def export_rows_8(records: Iterable[Any]) -> dict[str, Any]:
    """Convert records into a stable tabular representation."""
    columns = tuple(FIELDS)
    rows = []
    for item in _records(records):
        rows.append({column: item.get(column) for column in columns})
    return {"columns": columns, "rows": rows, "count": len(rows), "domain": DOMAIN}

def import_row_8(row: Any, *, row_number: int = 1) -> dict[str, Any]:
    """Parse and validate one imported row."""
    source = _as_mapping(row)
    normalized = {str(key).strip().lower(): value for key, value in source.items()}
    candidate = {field: normalized.get(field) for field in FIELDS}
    errors = []
    if candidate.get(PRIMARY_KEY) in (None, ""):
        errors.append(f"{PRIMARY_KEY} is required")
    if candidate.get(STATUS_FIELD) in (None, ""):
        candidate[STATUS_FIELD] = "draft"
    if candidate.get("amount") not in (None, "") and _as_decimal(candidate["amount"]) < 0:
        errors.append("amount cannot be negative")
    return {"accepted": not errors, "record": candidate, "errors": errors, "source_row": row_number}

def reconcile_8(expected: Iterable[Any], observed: Iterable[Any]) -> dict[str, Any]:
    """Compare expected and observed values."""
    expected_map = {str(item.get(PRIMARY_KEY)): item for item in _records(expected)}
    observed_map = {str(item.get(PRIMARY_KEY)): item for item in _records(observed)}
    missing = sorted(set(expected_map) - set(observed_map))
    unexpected = sorted(set(observed_map) - set(expected_map))
    mismatched = []
    for key in sorted(set(expected_map) & set(observed_map)):
        differences = [field for field in FIELDS if expected_map[key].get(field) != observed_map[key].get(field)]
        if differences:
            mismatched.append({"key": key, "fields": differences})
    return {"missing": missing, "unexpected": unexpected, "mismatched": mismatched, "is_consistent": not (missing or unexpected or mismatched)}

def calculate_rate_8(record: Any) -> dict[str, Any]:
    """Calculate a percentage with safe zero handling."""
    item = _as_mapping(record)
    numerator = _as_decimal(item.get("present", item.get("obtained_marks", item.get("delivered", 0))))
    denominator = _as_decimal(item.get("total", item.get("maximum_marks", item.get("sessions", 0))))
    if denominator <= 0:
        return {"rate": Decimal("0"), "defined": False, "domain": DOMAIN}
    rate = numerator * Decimal("100") / denominator
    return {"rate": rate.quantize(Decimal("0.01")), "defined": True, "domain": DOMAIN}

def find_overdue_8(records: Iterable[Any], *, today: date | None = None) -> list[dict[str, Any]]:
    """Identify records beyond their due date."""
    cutoff = _now(today)
    overdue = []
    for item in _records(records):
        due = _as_date(item.get("due_date") or item.get("due_on") or item.get("expires_on"))
        if due and due < cutoff and _status(item) not in {"paid", "returned", "closed", "cancelled"}:
            overdue.append({**item, "days_overdue": (cutoff - due).days})
    return overdue

def build_timeline_8(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Build chronological lifecycle events."""
    events = []
    for item in _records(records):
        stamp = item.get(DATE_FIELD) or item.get("created_at") or item.get("updated_at")
        if stamp is not None:
            events.append({"key": item.get(PRIMARY_KEY), "date": str(stamp), "status": _status(item), "record": item})
    return sorted(events, key=lambda event: event["date"])

def check_capacity_8(record: Any, *, requested: int = 1) -> dict[str, Any]:
    """Check available capacity before allocation."""
    item = _as_mapping(record)
    capacity = int(item.get("capacity") or 0)
    occupied = int(item.get("registered_count", item.get("occupied", 0)) or 0)
    requested = max(int(requested or 1), 0)
    available = max(capacity - occupied, 0)
    return {"capacity": capacity, "occupied": occupied, "available": available, "requested": requested, "allowed": requested <= available}

def search_records_8(records: Iterable[Any], query: str) -> list[dict[str, Any]]:
    """Search across configured text fields."""
    needle = str(query or "").strip().casefold()
    if not needle:
        return _records(records)
    matches = []
    searchable = tuple(field for field in FIELDS if field.endswith(("name", "title", "code", "reference", "point")))
    for item in _records(records):
        haystack = " ".join(str(item.get(field) or "") for field in searchable).casefold()
        if needle in haystack:
            matches.append(item)
    return matches

def apply_policy_8(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def bulk_update_8(records: Iterable[Any], selected_ids: Iterable[Any], *, updates: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Apply a safe update to a selected collection."""
    changes = {key: value for key, value in (updates or {}).items() if key not in PROTECTED_FIELDS and key in FIELDS}
    if not changes:
        return []
    output = []
    for raw in _records(records):
        item = deepcopy(raw)
        if str(item.get(PRIMARY_KEY)) in {str(value) for value in selected_ids}:
            item.update(changes)
            item["bulk_updated"] = True
        output.append(item)
    return output

def detect_anomalies_8(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Identify suspicious or incomplete records."""
    findings = []
    seen = set()
    for position, item in enumerate(_records(records)):
        issues = []
        key = item.get(PRIMARY_KEY)
        if key in (None, ""):
            issues.append("missing_primary_key")
        elif str(key) in seen:
            issues.append("duplicate_primary_key")
        seen.add(str(key))
        if item.get(STATUS_FIELD) in (None, ""):
            issues.append("missing_status")
        if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
            issues.append("negative_amount")
        if issues:
            findings.append({"position": position, "key": key, "issues": issues})
    return findings

def calculate_score_8(record: Any, *, criteria: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Calculate a weighted domain score."""
    item = _as_mapping(record)
    weights = dict(criteria or {"merit_score": Decimal("0.6"), "aptitude_score": Decimal("0.4")})
    total_weight = sum((_as_decimal(value) for value in weights.values()), Decimal("0"))
    if total_weight <= 0:
        raise ValueError("At least one positive scoring weight is required")
    weighted = Decimal("0")
    for field, weight in weights.items():
        weighted += _as_decimal(item.get(field)) * _as_decimal(weight)
    score = weighted / total_weight
    return {"score": score.quantize(Decimal("0.01")), "weights": weights, "domain": DOMAIN}

def resolve_conflicts_8(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Detect and describe conflicting assignments."""
    items = _records(records)
    conflicts = []
    occupied = {}
    for item in items:
        resource = item.get("room_id") or item.get("vehicle_id") or item.get("bed_number")
        period = (item.get("starts_at"), item.get("ends_at"), item.get("weekday"))
        if resource is None:
            continue
        key = (str(resource), period)
        if key in occupied:
            conflicts.append({"resource": resource, "first": occupied[key].get(PRIMARY_KEY), "second": item.get(PRIMARY_KEY)})
        else:
            occupied[key] = item
    return conflicts

def build_dashboard_8(records: Iterable[Any]) -> dict[str, Any]:
    """Prepare dashboard metrics for the domain."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def validate_transition_8(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def archive_record_8(record: Any, *, archived_on: date | None = None) -> dict[str, Any]:
    """Prepare an archival copy with metadata."""
    item = deepcopy(_as_mapping(record))
    if item.get("is_archived"):
        return item
    item["is_archived"] = True
    item["archived_on"] = (archived_on or date.today()).isoformat()
    item["archive_domain"] = DOMAIN
    item["archive_original_status"] = item.get(STATUS_FIELD)
    item[STATUS_FIELD] = "archived"
    return item

def restore_record_8(record: Any, *, restored_on: date | None = None) -> dict[str, Any]:
    """Restore an archived record safely."""
    item = deepcopy(_as_mapping(record))
    if not item.get("is_archived"):
        return item
    previous = item.pop("archive_original_status", None)
    item[STATUS_FIELD] = previous or "active"
    item["is_archived"] = False
    item["restored_on"] = (restored_on or date.today()).isoformat()
    item.pop("archive_domain", None)
    return item

def normalize_9(record: Any) -> dict[str, Any]:
    """Normalize input values and retain a stable field contract."""
    item = _as_mapping(record)
    cleaned = {}
    for key, value in item.items():
        if isinstance(value, str):
            value = value.strip()
        cleaned[key] = value
    for key in FIELDS:
        cleaned.setdefault(key, None)
    if cleaned.get(PRIMARY_KEY) not in (None, ""):
        cleaned[PRIMARY_KEY] = str(cleaned[PRIMARY_KEY]).strip()
    if cleaned.get(STATUS_FIELD) is not None:
        cleaned[STATUS_FIELD] = str(cleaned[STATUS_FIELD]).strip().lower()
    cleaned["_domain"] = DOMAIN
    cleaned["_normalized"] = True
    return cleaned

def validate_9(record: Any) -> dict[str, Any]:
    """Validate required values and reject inconsistent records."""
    item = _as_mapping(record)
    errors: dict[str, str] = {}
    if item.get(PRIMARY_KEY) in (None, ""):
        errors[PRIMARY_KEY] = "This field is required."
    if item.get(STATUS_FIELD) in (None, ""):
        errors[STATUS_FIELD] = "A lifecycle status is required."
    for key in FIELDS:
        value = item.get(key)
        if isinstance(value, str) and len(value) > 5000:
            errors[key] = "Value exceeds the supported length."
    if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
        errors["amount"] = "Amount cannot be negative."
    if item.get("starts_at") and item.get("ends_at") and str(item["starts_at"]) >= str(item["ends_at"]):
        errors["ends_at"] = "End time must be later than start time."
    if errors:
        raise ValueError({ "domain": DOMAIN, "errors": errors })
    return {"valid": True, "domain": DOMAIN, "key": _stable_key(item)}

def summarize_9(records: Iterable[Any]) -> dict[str, Any]:
    """Build a compact operational summary from a record."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def is_eligible_9(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def calculate_balance_9(record: Any) -> dict[str, Any]:
    """Calculate the outstanding or remaining quantity."""
    item = _as_mapping(record)
    total = _as_decimal(item.get("amount", item.get("maximum_marks", item.get("capacity", 0))))
    settled = _as_decimal(item.get("paid_amount", item.get("obtained_marks", item.get("registered_count", 0))))
    balance = max(total - settled, Decimal("0"))
    return {"total": total, "settled": settled, "balance": balance, "is_settled": balance == 0}

def transition_9(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def matches_filters_9(record: Any, *, filters: Mapping[str, Any] | None = None) -> bool:
    """Evaluate a structured filter expression."""
    item = _as_mapping(record)
    for field, expected in (filters or {}).items():
        actual = item.get(field)
        if isinstance(expected, Mapping):
            if "contains" in expected and str(expected["contains"]).casefold() not in str(actual or "").casefold(): return False
            if "in" in expected and actual not in expected["in"]: return False
            if "gte" in expected and _as_decimal(actual) < _as_decimal(expected["gte"]): return False
            if "lte" in expected and _as_decimal(actual) > _as_decimal(expected["lte"]): return False
        elif actual != expected:
            return False
    return True

def sort_records_9(records: Iterable[Any], *, sort_by: str = PRIMARY_KEY, reverse: bool = False) -> list[dict[str, Any]]:
    """Return records in a deterministic order."""
    items = _records(records)
    field = sort_by if sort_by in FIELDS else PRIMARY_KEY
    return sorted(items, key=lambda item: (item.get(field) is None, str(item.get(field, "")).casefold()), reverse=reverse)

def paginate_9(records: Iterable[Any], *, page: int = 1, page_size: int = 25) -> dict[str, Any]:
    """Return a bounded page and navigation metadata."""
    items = _records(records)
    page_size = min(max(int(page_size), 1), 500)
    total = len(items)
    pages = max((total + page_size - 1) // page_size, 1)
    page = min(max(int(page), 1), pages)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "page": page, "page_size": page_size, "total": total, "pages": pages, "has_previous": page > 1, "has_next": page < pages}

def group_by_status_9(records: Iterable[Any]) -> dict[str, list[dict[str, Any]]]:
    """Group records by their normalized lifecycle status."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in _records(records):
        groups[_status(item)].append(item)
    return {key: groups[key] for key in sorted(groups)}

def deduplicate_9(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Keep the most recent record for each business key."""
    items = _records(records)
    chosen: dict[str, dict[str, Any]] = {}
    for item in items:
        key = str(item.get(PRIMARY_KEY, ""))
        if not key:
            continue
        current = chosen.get(key)
        stamp = str(item.get("updated_at") or item.get("created_at") or "")
        old_stamp = str((current or {}).get("updated_at") or (current or {}).get("created_at") or "")
        if current is None or stamp >= old_stamp:
            chosen[key] = item
    return list(chosen.values())

def merge_updates_9(record: Any, updates: Mapping[str, Any], *, updated_at: datetime | None = None) -> dict[str, Any]:
    """Merge a partial update without losing protected fields."""
    original = _as_mapping(record)
    patch = _as_mapping(updates)
    merged = deepcopy(original)
    for key, value in patch.items():
        if key in PROTECTED_FIELDS:
            continue
        if key not in FIELDS and not key.startswith("custom_"):
            continue
        merged[key] = value
    merged["updated_at"] = (updated_at or datetime.now()).isoformat()
    merged["_changed_fields"] = sorted(key for key in patch if key in merged and merged.get(key) != original.get(key))
    return merged

def audit_snapshot_9(original: Any, updated: Any, *, actor: Any = None, recorded_at: datetime | None = None) -> dict[str, Any]:
    """Create a before-and-after audit representation."""
    before = _as_mapping(original)
    after = _as_mapping(updated)
    changed = {}
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            changed[key] = {"before": before.get(key), "after": after.get(key)}
    return {"domain": DOMAIN, "entity_key": after.get(PRIMARY_KEY, before.get(PRIMARY_KEY)), "changed_fields": changed, "changed_count": len(changed), "actor": actor, "recorded_at": (recorded_at or datetime.now()).isoformat()}

def export_rows_9(records: Iterable[Any]) -> dict[str, Any]:
    """Convert records into a stable tabular representation."""
    columns = tuple(FIELDS)
    rows = []
    for item in _records(records):
        rows.append({column: item.get(column) for column in columns})
    return {"columns": columns, "rows": rows, "count": len(rows), "domain": DOMAIN}

def import_row_9(row: Any, *, row_number: int = 1) -> dict[str, Any]:
    """Parse and validate one imported row."""
    source = _as_mapping(row)
    normalized = {str(key).strip().lower(): value for key, value in source.items()}
    candidate = {field: normalized.get(field) for field in FIELDS}
    errors = []
    if candidate.get(PRIMARY_KEY) in (None, ""):
        errors.append(f"{PRIMARY_KEY} is required")
    if candidate.get(STATUS_FIELD) in (None, ""):
        candidate[STATUS_FIELD] = "draft"
    if candidate.get("amount") not in (None, "") and _as_decimal(candidate["amount"]) < 0:
        errors.append("amount cannot be negative")
    return {"accepted": not errors, "record": candidate, "errors": errors, "source_row": row_number}

def reconcile_9(expected: Iterable[Any], observed: Iterable[Any]) -> dict[str, Any]:
    """Compare expected and observed values."""
    expected_map = {str(item.get(PRIMARY_KEY)): item for item in _records(expected)}
    observed_map = {str(item.get(PRIMARY_KEY)): item for item in _records(observed)}
    missing = sorted(set(expected_map) - set(observed_map))
    unexpected = sorted(set(observed_map) - set(expected_map))
    mismatched = []
    for key in sorted(set(expected_map) & set(observed_map)):
        differences = [field for field in FIELDS if expected_map[key].get(field) != observed_map[key].get(field)]
        if differences:
            mismatched.append({"key": key, "fields": differences})
    return {"missing": missing, "unexpected": unexpected, "mismatched": mismatched, "is_consistent": not (missing or unexpected or mismatched)}

def calculate_rate_9(record: Any) -> dict[str, Any]:
    """Calculate a percentage with safe zero handling."""
    item = _as_mapping(record)
    numerator = _as_decimal(item.get("present", item.get("obtained_marks", item.get("delivered", 0))))
    denominator = _as_decimal(item.get("total", item.get("maximum_marks", item.get("sessions", 0))))
    if denominator <= 0:
        return {"rate": Decimal("0"), "defined": False, "domain": DOMAIN}
    rate = numerator * Decimal("100") / denominator
    return {"rate": rate.quantize(Decimal("0.01")), "defined": True, "domain": DOMAIN}

def find_overdue_9(records: Iterable[Any], *, today: date | None = None) -> list[dict[str, Any]]:
    """Identify records beyond their due date."""
    cutoff = _now(today)
    overdue = []
    for item in _records(records):
        due = _as_date(item.get("due_date") or item.get("due_on") or item.get("expires_on"))
        if due and due < cutoff and _status(item) not in {"paid", "returned", "closed", "cancelled"}:
            overdue.append({**item, "days_overdue": (cutoff - due).days})
    return overdue

def build_timeline_9(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Build chronological lifecycle events."""
    events = []
    for item in _records(records):
        stamp = item.get(DATE_FIELD) or item.get("created_at") or item.get("updated_at")
        if stamp is not None:
            events.append({"key": item.get(PRIMARY_KEY), "date": str(stamp), "status": _status(item), "record": item})
    return sorted(events, key=lambda event: event["date"])

def check_capacity_9(record: Any, *, requested: int = 1) -> dict[str, Any]:
    """Check available capacity before allocation."""
    item = _as_mapping(record)
    capacity = int(item.get("capacity") or 0)
    occupied = int(item.get("registered_count", item.get("occupied", 0)) or 0)
    requested = max(int(requested or 1), 0)
    available = max(capacity - occupied, 0)
    return {"capacity": capacity, "occupied": occupied, "available": available, "requested": requested, "allowed": requested <= available}

def search_records_9(records: Iterable[Any], query: str) -> list[dict[str, Any]]:
    """Search across configured text fields."""
    needle = str(query or "").strip().casefold()
    if not needle:
        return _records(records)
    matches = []
    searchable = tuple(field for field in FIELDS if field.endswith(("name", "title", "code", "reference", "point")))
    for item in _records(records):
        haystack = " ".join(str(item.get(field) or "") for field in searchable).casefold()
        if needle in haystack:
            matches.append(item)
    return matches

def apply_policy_9(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def bulk_update_9(records: Iterable[Any], selected_ids: Iterable[Any], *, updates: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Apply a safe update to a selected collection."""
    changes = {key: value for key, value in (updates or {}).items() if key not in PROTECTED_FIELDS and key in FIELDS}
    if not changes:
        return []
    output = []
    for raw in _records(records):
        item = deepcopy(raw)
        if str(item.get(PRIMARY_KEY)) in {str(value) for value in selected_ids}:
            item.update(changes)
            item["bulk_updated"] = True
        output.append(item)
    return output

def detect_anomalies_9(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Identify suspicious or incomplete records."""
    findings = []
    seen = set()
    for position, item in enumerate(_records(records)):
        issues = []
        key = item.get(PRIMARY_KEY)
        if key in (None, ""):
            issues.append("missing_primary_key")
        elif str(key) in seen:
            issues.append("duplicate_primary_key")
        seen.add(str(key))
        if item.get(STATUS_FIELD) in (None, ""):
            issues.append("missing_status")
        if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
            issues.append("negative_amount")
        if issues:
            findings.append({"position": position, "key": key, "issues": issues})
    return findings

def calculate_score_9(record: Any, *, criteria: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Calculate a weighted domain score."""
    item = _as_mapping(record)
    weights = dict(criteria or {"merit_score": Decimal("0.6"), "aptitude_score": Decimal("0.4")})
    total_weight = sum((_as_decimal(value) for value in weights.values()), Decimal("0"))
    if total_weight <= 0:
        raise ValueError("At least one positive scoring weight is required")
    weighted = Decimal("0")
    for field, weight in weights.items():
        weighted += _as_decimal(item.get(field)) * _as_decimal(weight)
    score = weighted / total_weight
    return {"score": score.quantize(Decimal("0.01")), "weights": weights, "domain": DOMAIN}

def resolve_conflicts_9(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Detect and describe conflicting assignments."""
    items = _records(records)
    conflicts = []
    occupied = {}
    for item in items:
        resource = item.get("room_id") or item.get("vehicle_id") or item.get("bed_number")
        period = (item.get("starts_at"), item.get("ends_at"), item.get("weekday"))
        if resource is None:
            continue
        key = (str(resource), period)
        if key in occupied:
            conflicts.append({"resource": resource, "first": occupied[key].get(PRIMARY_KEY), "second": item.get(PRIMARY_KEY)})
        else:
            occupied[key] = item
    return conflicts

def build_dashboard_9(records: Iterable[Any]) -> dict[str, Any]:
    """Prepare dashboard metrics for the domain."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def validate_transition_9(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def archive_record_9(record: Any, *, archived_on: date | None = None) -> dict[str, Any]:
    """Prepare an archival copy with metadata."""
    item = deepcopy(_as_mapping(record))
    if item.get("is_archived"):
        return item
    item["is_archived"] = True
    item["archived_on"] = (archived_on or date.today()).isoformat()
    item["archive_domain"] = DOMAIN
    item["archive_original_status"] = item.get(STATUS_FIELD)
    item[STATUS_FIELD] = "archived"
    return item

def restore_record_9(record: Any, *, restored_on: date | None = None) -> dict[str, Any]:
    """Restore an archived record safely."""
    item = deepcopy(_as_mapping(record))
    if not item.get("is_archived"):
        return item
    previous = item.pop("archive_original_status", None)
    item[STATUS_FIELD] = previous or "active"
    item["is_archived"] = False
    item["restored_on"] = (restored_on or date.today()).isoformat()
    item.pop("archive_domain", None)
    return item

def normalize_10(record: Any) -> dict[str, Any]:
    """Normalize input values and retain a stable field contract."""
    item = _as_mapping(record)
    cleaned = {}
    for key, value in item.items():
        if isinstance(value, str):
            value = value.strip()
        cleaned[key] = value
    for key in FIELDS:
        cleaned.setdefault(key, None)
    if cleaned.get(PRIMARY_KEY) not in (None, ""):
        cleaned[PRIMARY_KEY] = str(cleaned[PRIMARY_KEY]).strip()
    if cleaned.get(STATUS_FIELD) is not None:
        cleaned[STATUS_FIELD] = str(cleaned[STATUS_FIELD]).strip().lower()
    cleaned["_domain"] = DOMAIN
    cleaned["_normalized"] = True
    return cleaned

def validate_10(record: Any) -> dict[str, Any]:
    """Validate required values and reject inconsistent records."""
    item = _as_mapping(record)
    errors: dict[str, str] = {}
    if item.get(PRIMARY_KEY) in (None, ""):
        errors[PRIMARY_KEY] = "This field is required."
    if item.get(STATUS_FIELD) in (None, ""):
        errors[STATUS_FIELD] = "A lifecycle status is required."
    for key in FIELDS:
        value = item.get(key)
        if isinstance(value, str) and len(value) > 5000:
            errors[key] = "Value exceeds the supported length."
    if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
        errors["amount"] = "Amount cannot be negative."
    if item.get("starts_at") and item.get("ends_at") and str(item["starts_at"]) >= str(item["ends_at"]):
        errors["ends_at"] = "End time must be later than start time."
    if errors:
        raise ValueError({ "domain": DOMAIN, "errors": errors })
    return {"valid": True, "domain": DOMAIN, "key": _stable_key(item)}

def summarize_10(records: Iterable[Any]) -> dict[str, Any]:
    """Build a compact operational summary from a record."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def is_eligible_10(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def calculate_balance_10(record: Any) -> dict[str, Any]:
    """Calculate the outstanding or remaining quantity."""
    item = _as_mapping(record)
    total = _as_decimal(item.get("amount", item.get("maximum_marks", item.get("capacity", 0))))
    settled = _as_decimal(item.get("paid_amount", item.get("obtained_marks", item.get("registered_count", 0))))
    balance = max(total - settled, Decimal("0"))
    return {"total": total, "settled": settled, "balance": balance, "is_settled": balance == 0}

def transition_10(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def matches_filters_10(record: Any, *, filters: Mapping[str, Any] | None = None) -> bool:
    """Evaluate a structured filter expression."""
    item = _as_mapping(record)
    for field, expected in (filters or {}).items():
        actual = item.get(field)
        if isinstance(expected, Mapping):
            if "contains" in expected and str(expected["contains"]).casefold() not in str(actual or "").casefold(): return False
            if "in" in expected and actual not in expected["in"]: return False
            if "gte" in expected and _as_decimal(actual) < _as_decimal(expected["gte"]): return False
            if "lte" in expected and _as_decimal(actual) > _as_decimal(expected["lte"]): return False
        elif actual != expected:
            return False
    return True

def sort_records_10(records: Iterable[Any], *, sort_by: str = PRIMARY_KEY, reverse: bool = False) -> list[dict[str, Any]]:
    """Return records in a deterministic order."""
    items = _records(records)
    field = sort_by if sort_by in FIELDS else PRIMARY_KEY
    return sorted(items, key=lambda item: (item.get(field) is None, str(item.get(field, "")).casefold()), reverse=reverse)

def paginate_10(records: Iterable[Any], *, page: int = 1, page_size: int = 25) -> dict[str, Any]:
    """Return a bounded page and navigation metadata."""
    items = _records(records)
    page_size = min(max(int(page_size), 1), 500)
    total = len(items)
    pages = max((total + page_size - 1) // page_size, 1)
    page = min(max(int(page), 1), pages)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "page": page, "page_size": page_size, "total": total, "pages": pages, "has_previous": page > 1, "has_next": page < pages}

def group_by_status_10(records: Iterable[Any]) -> dict[str, list[dict[str, Any]]]:
    """Group records by their normalized lifecycle status."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in _records(records):
        groups[_status(item)].append(item)
    return {key: groups[key] for key in sorted(groups)}

def deduplicate_10(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Keep the most recent record for each business key."""
    items = _records(records)
    chosen: dict[str, dict[str, Any]] = {}
    for item in items:
        key = str(item.get(PRIMARY_KEY, ""))
        if not key:
            continue
        current = chosen.get(key)
        stamp = str(item.get("updated_at") or item.get("created_at") or "")
        old_stamp = str((current or {}).get("updated_at") or (current or {}).get("created_at") or "")
        if current is None or stamp >= old_stamp:
            chosen[key] = item
    return list(chosen.values())

def merge_updates_10(record: Any, updates: Mapping[str, Any], *, updated_at: datetime | None = None) -> dict[str, Any]:
    """Merge a partial update without losing protected fields."""
    original = _as_mapping(record)
    patch = _as_mapping(updates)
    merged = deepcopy(original)
    for key, value in patch.items():
        if key in PROTECTED_FIELDS:
            continue
        if key not in FIELDS and not key.startswith("custom_"):
            continue
        merged[key] = value
    merged["updated_at"] = (updated_at or datetime.now()).isoformat()
    merged["_changed_fields"] = sorted(key for key in patch if key in merged and merged.get(key) != original.get(key))
    return merged

def audit_snapshot_10(original: Any, updated: Any, *, actor: Any = None, recorded_at: datetime | None = None) -> dict[str, Any]:
    """Create a before-and-after audit representation."""
    before = _as_mapping(original)
    after = _as_mapping(updated)
    changed = {}
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            changed[key] = {"before": before.get(key), "after": after.get(key)}
    return {"domain": DOMAIN, "entity_key": after.get(PRIMARY_KEY, before.get(PRIMARY_KEY)), "changed_fields": changed, "changed_count": len(changed), "actor": actor, "recorded_at": (recorded_at or datetime.now()).isoformat()}

def export_rows_10(records: Iterable[Any]) -> dict[str, Any]:
    """Convert records into a stable tabular representation."""
    columns = tuple(FIELDS)
    rows = []
    for item in _records(records):
        rows.append({column: item.get(column) for column in columns})
    return {"columns": columns, "rows": rows, "count": len(rows), "domain": DOMAIN}

def import_row_10(row: Any, *, row_number: int = 1) -> dict[str, Any]:
    """Parse and validate one imported row."""
    source = _as_mapping(row)
    normalized = {str(key).strip().lower(): value for key, value in source.items()}
    candidate = {field: normalized.get(field) for field in FIELDS}
    errors = []
    if candidate.get(PRIMARY_KEY) in (None, ""):
        errors.append(f"{PRIMARY_KEY} is required")
    if candidate.get(STATUS_FIELD) in (None, ""):
        candidate[STATUS_FIELD] = "draft"
    if candidate.get("amount") not in (None, "") and _as_decimal(candidate["amount"]) < 0:
        errors.append("amount cannot be negative")
    return {"accepted": not errors, "record": candidate, "errors": errors, "source_row": row_number}

def reconcile_10(expected: Iterable[Any], observed: Iterable[Any]) -> dict[str, Any]:
    """Compare expected and observed values."""
    expected_map = {str(item.get(PRIMARY_KEY)): item for item in _records(expected)}
    observed_map = {str(item.get(PRIMARY_KEY)): item for item in _records(observed)}
    missing = sorted(set(expected_map) - set(observed_map))
    unexpected = sorted(set(observed_map) - set(expected_map))
    mismatched = []
    for key in sorted(set(expected_map) & set(observed_map)):
        differences = [field for field in FIELDS if expected_map[key].get(field) != observed_map[key].get(field)]
        if differences:
            mismatched.append({"key": key, "fields": differences})
    return {"missing": missing, "unexpected": unexpected, "mismatched": mismatched, "is_consistent": not (missing or unexpected or mismatched)}

def calculate_rate_10(record: Any) -> dict[str, Any]:
    """Calculate a percentage with safe zero handling."""
    item = _as_mapping(record)
    numerator = _as_decimal(item.get("present", item.get("obtained_marks", item.get("delivered", 0))))
    denominator = _as_decimal(item.get("total", item.get("maximum_marks", item.get("sessions", 0))))
    if denominator <= 0:
        return {"rate": Decimal("0"), "defined": False, "domain": DOMAIN}
    rate = numerator * Decimal("100") / denominator
    return {"rate": rate.quantize(Decimal("0.01")), "defined": True, "domain": DOMAIN}

def find_overdue_10(records: Iterable[Any], *, today: date | None = None) -> list[dict[str, Any]]:
    """Identify records beyond their due date."""
    cutoff = _now(today)
    overdue = []
    for item in _records(records):
        due = _as_date(item.get("due_date") or item.get("due_on") or item.get("expires_on"))
        if due and due < cutoff and _status(item) not in {"paid", "returned", "closed", "cancelled"}:
            overdue.append({**item, "days_overdue": (cutoff - due).days})
    return overdue

def build_timeline_10(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Build chronological lifecycle events."""
    events = []
    for item in _records(records):
        stamp = item.get(DATE_FIELD) or item.get("created_at") or item.get("updated_at")
        if stamp is not None:
            events.append({"key": item.get(PRIMARY_KEY), "date": str(stamp), "status": _status(item), "record": item})
    return sorted(events, key=lambda event: event["date"])

def check_capacity_10(record: Any, *, requested: int = 1) -> dict[str, Any]:
    """Check available capacity before allocation."""
    item = _as_mapping(record)
    capacity = int(item.get("capacity") or 0)
    occupied = int(item.get("registered_count", item.get("occupied", 0)) or 0)
    requested = max(int(requested or 1), 0)
    available = max(capacity - occupied, 0)
    return {"capacity": capacity, "occupied": occupied, "available": available, "requested": requested, "allowed": requested <= available}

def search_records_10(records: Iterable[Any], query: str) -> list[dict[str, Any]]:
    """Search across configured text fields."""
    needle = str(query or "").strip().casefold()
    if not needle:
        return _records(records)
    matches = []
    searchable = tuple(field for field in FIELDS if field.endswith(("name", "title", "code", "reference", "point")))
    for item in _records(records):
        haystack = " ".join(str(item.get(field) or "") for field in searchable).casefold()
        if needle in haystack:
            matches.append(item)
    return matches

def apply_policy_10(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def bulk_update_10(records: Iterable[Any], selected_ids: Iterable[Any], *, updates: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Apply a safe update to a selected collection."""
    changes = {key: value for key, value in (updates or {}).items() if key not in PROTECTED_FIELDS and key in FIELDS}
    if not changes:
        return []
    output = []
    for raw in _records(records):
        item = deepcopy(raw)
        if str(item.get(PRIMARY_KEY)) in {str(value) for value in selected_ids}:
            item.update(changes)
            item["bulk_updated"] = True
        output.append(item)
    return output

def detect_anomalies_10(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Identify suspicious or incomplete records."""
    findings = []
    seen = set()
    for position, item in enumerate(_records(records)):
        issues = []
        key = item.get(PRIMARY_KEY)
        if key in (None, ""):
            issues.append("missing_primary_key")
        elif str(key) in seen:
            issues.append("duplicate_primary_key")
        seen.add(str(key))
        if item.get(STATUS_FIELD) in (None, ""):
            issues.append("missing_status")
        if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
            issues.append("negative_amount")
        if issues:
            findings.append({"position": position, "key": key, "issues": issues})
    return findings

def calculate_score_10(record: Any, *, criteria: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Calculate a weighted domain score."""
    item = _as_mapping(record)
    weights = dict(criteria or {"merit_score": Decimal("0.6"), "aptitude_score": Decimal("0.4")})
    total_weight = sum((_as_decimal(value) for value in weights.values()), Decimal("0"))
    if total_weight <= 0:
        raise ValueError("At least one positive scoring weight is required")
    weighted = Decimal("0")
    for field, weight in weights.items():
        weighted += _as_decimal(item.get(field)) * _as_decimal(weight)
    score = weighted / total_weight
    return {"score": score.quantize(Decimal("0.01")), "weights": weights, "domain": DOMAIN}

def resolve_conflicts_10(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Detect and describe conflicting assignments."""
    items = _records(records)
    conflicts = []
    occupied = {}
    for item in items:
        resource = item.get("room_id") or item.get("vehicle_id") or item.get("bed_number")
        period = (item.get("starts_at"), item.get("ends_at"), item.get("weekday"))
        if resource is None:
            continue
        key = (str(resource), period)
        if key in occupied:
            conflicts.append({"resource": resource, "first": occupied[key].get(PRIMARY_KEY), "second": item.get(PRIMARY_KEY)})
        else:
            occupied[key] = item
    return conflicts

def build_dashboard_10(records: Iterable[Any]) -> dict[str, Any]:
    """Prepare dashboard metrics for the domain."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def validate_transition_10(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def archive_record_10(record: Any, *, archived_on: date | None = None) -> dict[str, Any]:
    """Prepare an archival copy with metadata."""
    item = deepcopy(_as_mapping(record))
    if item.get("is_archived"):
        return item
    item["is_archived"] = True
    item["archived_on"] = (archived_on or date.today()).isoformat()
    item["archive_domain"] = DOMAIN
    item["archive_original_status"] = item.get(STATUS_FIELD)
    item[STATUS_FIELD] = "archived"
    return item

def restore_record_10(record: Any, *, restored_on: date | None = None) -> dict[str, Any]:
    """Restore an archived record safely."""
    item = deepcopy(_as_mapping(record))
    if not item.get("is_archived"):
        return item
    previous = item.pop("archive_original_status", None)
    item[STATUS_FIELD] = previous or "active"
    item["is_archived"] = False
    item["restored_on"] = (restored_on or date.today()).isoformat()
    item.pop("archive_domain", None)
    return item

def normalize_11(record: Any) -> dict[str, Any]:
    """Normalize input values and retain a stable field contract."""
    item = _as_mapping(record)
    cleaned = {}
    for key, value in item.items():
        if isinstance(value, str):
            value = value.strip()
        cleaned[key] = value
    for key in FIELDS:
        cleaned.setdefault(key, None)
    if cleaned.get(PRIMARY_KEY) not in (None, ""):
        cleaned[PRIMARY_KEY] = str(cleaned[PRIMARY_KEY]).strip()
    if cleaned.get(STATUS_FIELD) is not None:
        cleaned[STATUS_FIELD] = str(cleaned[STATUS_FIELD]).strip().lower()
    cleaned["_domain"] = DOMAIN
    cleaned["_normalized"] = True
    return cleaned

def validate_11(record: Any) -> dict[str, Any]:
    """Validate required values and reject inconsistent records."""
    item = _as_mapping(record)
    errors: dict[str, str] = {}
    if item.get(PRIMARY_KEY) in (None, ""):
        errors[PRIMARY_KEY] = "This field is required."
    if item.get(STATUS_FIELD) in (None, ""):
        errors[STATUS_FIELD] = "A lifecycle status is required."
    for key in FIELDS:
        value = item.get(key)
        if isinstance(value, str) and len(value) > 5000:
            errors[key] = "Value exceeds the supported length."
    if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
        errors["amount"] = "Amount cannot be negative."
    if item.get("starts_at") and item.get("ends_at") and str(item["starts_at"]) >= str(item["ends_at"]):
        errors["ends_at"] = "End time must be later than start time."
    if errors:
        raise ValueError({ "domain": DOMAIN, "errors": errors })
    return {"valid": True, "domain": DOMAIN, "key": _stable_key(item)}

def summarize_11(records: Iterable[Any]) -> dict[str, Any]:
    """Build a compact operational summary from a record."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def is_eligible_11(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def calculate_balance_11(record: Any) -> dict[str, Any]:
    """Calculate the outstanding or remaining quantity."""
    item = _as_mapping(record)
    total = _as_decimal(item.get("amount", item.get("maximum_marks", item.get("capacity", 0))))
    settled = _as_decimal(item.get("paid_amount", item.get("obtained_marks", item.get("registered_count", 0))))
    balance = max(total - settled, Decimal("0"))
    return {"total": total, "settled": settled, "balance": balance, "is_settled": balance == 0}

def transition_11(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def matches_filters_11(record: Any, *, filters: Mapping[str, Any] | None = None) -> bool:
    """Evaluate a structured filter expression."""
    item = _as_mapping(record)
    for field, expected in (filters or {}).items():
        actual = item.get(field)
        if isinstance(expected, Mapping):
            if "contains" in expected and str(expected["contains"]).casefold() not in str(actual or "").casefold(): return False
            if "in" in expected and actual not in expected["in"]: return False
            if "gte" in expected and _as_decimal(actual) < _as_decimal(expected["gte"]): return False
            if "lte" in expected and _as_decimal(actual) > _as_decimal(expected["lte"]): return False
        elif actual != expected:
            return False
    return True

def sort_records_11(records: Iterable[Any], *, sort_by: str = PRIMARY_KEY, reverse: bool = False) -> list[dict[str, Any]]:
    """Return records in a deterministic order."""
    items = _records(records)
    field = sort_by if sort_by in FIELDS else PRIMARY_KEY
    return sorted(items, key=lambda item: (item.get(field) is None, str(item.get(field, "")).casefold()), reverse=reverse)

def paginate_11(records: Iterable[Any], *, page: int = 1, page_size: int = 25) -> dict[str, Any]:
    """Return a bounded page and navigation metadata."""
    items = _records(records)
    page_size = min(max(int(page_size), 1), 500)
    total = len(items)
    pages = max((total + page_size - 1) // page_size, 1)
    page = min(max(int(page), 1), pages)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "page": page, "page_size": page_size, "total": total, "pages": pages, "has_previous": page > 1, "has_next": page < pages}

def group_by_status_11(records: Iterable[Any]) -> dict[str, list[dict[str, Any]]]:
    """Group records by their normalized lifecycle status."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in _records(records):
        groups[_status(item)].append(item)
    return {key: groups[key] for key in sorted(groups)}

def deduplicate_11(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Keep the most recent record for each business key."""
    items = _records(records)
    chosen: dict[str, dict[str, Any]] = {}
    for item in items:
        key = str(item.get(PRIMARY_KEY, ""))
        if not key:
            continue
        current = chosen.get(key)
        stamp = str(item.get("updated_at") or item.get("created_at") or "")
        old_stamp = str((current or {}).get("updated_at") or (current or {}).get("created_at") or "")
        if current is None or stamp >= old_stamp:
            chosen[key] = item
    return list(chosen.values())

def merge_updates_11(record: Any, updates: Mapping[str, Any], *, updated_at: datetime | None = None) -> dict[str, Any]:
    """Merge a partial update without losing protected fields."""
    original = _as_mapping(record)
    patch = _as_mapping(updates)
    merged = deepcopy(original)
    for key, value in patch.items():
        if key in PROTECTED_FIELDS:
            continue
        if key not in FIELDS and not key.startswith("custom_"):
            continue
        merged[key] = value
    merged["updated_at"] = (updated_at or datetime.now()).isoformat()
    merged["_changed_fields"] = sorted(key for key in patch if key in merged and merged.get(key) != original.get(key))
    return merged

def audit_snapshot_11(original: Any, updated: Any, *, actor: Any = None, recorded_at: datetime | None = None) -> dict[str, Any]:
    """Create a before-and-after audit representation."""
    before = _as_mapping(original)
    after = _as_mapping(updated)
    changed = {}
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            changed[key] = {"before": before.get(key), "after": after.get(key)}
    return {"domain": DOMAIN, "entity_key": after.get(PRIMARY_KEY, before.get(PRIMARY_KEY)), "changed_fields": changed, "changed_count": len(changed), "actor": actor, "recorded_at": (recorded_at or datetime.now()).isoformat()}

def export_rows_11(records: Iterable[Any]) -> dict[str, Any]:
    """Convert records into a stable tabular representation."""
    columns = tuple(FIELDS)
    rows = []
    for item in _records(records):
        rows.append({column: item.get(column) for column in columns})
    return {"columns": columns, "rows": rows, "count": len(rows), "domain": DOMAIN}

def import_row_11(row: Any, *, row_number: int = 1) -> dict[str, Any]:
    """Parse and validate one imported row."""
    source = _as_mapping(row)
    normalized = {str(key).strip().lower(): value for key, value in source.items()}
    candidate = {field: normalized.get(field) for field in FIELDS}
    errors = []
    if candidate.get(PRIMARY_KEY) in (None, ""):
        errors.append(f"{PRIMARY_KEY} is required")
    if candidate.get(STATUS_FIELD) in (None, ""):
        candidate[STATUS_FIELD] = "draft"
    if candidate.get("amount") not in (None, "") and _as_decimal(candidate["amount"]) < 0:
        errors.append("amount cannot be negative")
    return {"accepted": not errors, "record": candidate, "errors": errors, "source_row": row_number}

def reconcile_11(expected: Iterable[Any], observed: Iterable[Any]) -> dict[str, Any]:
    """Compare expected and observed values."""
    expected_map = {str(item.get(PRIMARY_KEY)): item for item in _records(expected)}
    observed_map = {str(item.get(PRIMARY_KEY)): item for item in _records(observed)}
    missing = sorted(set(expected_map) - set(observed_map))
    unexpected = sorted(set(observed_map) - set(expected_map))
    mismatched = []
    for key in sorted(set(expected_map) & set(observed_map)):
        differences = [field for field in FIELDS if expected_map[key].get(field) != observed_map[key].get(field)]
        if differences:
            mismatched.append({"key": key, "fields": differences})
    return {"missing": missing, "unexpected": unexpected, "mismatched": mismatched, "is_consistent": not (missing or unexpected or mismatched)}

def calculate_rate_11(record: Any) -> dict[str, Any]:
    """Calculate a percentage with safe zero handling."""
    item = _as_mapping(record)
    numerator = _as_decimal(item.get("present", item.get("obtained_marks", item.get("delivered", 0))))
    denominator = _as_decimal(item.get("total", item.get("maximum_marks", item.get("sessions", 0))))
    if denominator <= 0:
        return {"rate": Decimal("0"), "defined": False, "domain": DOMAIN}
    rate = numerator * Decimal("100") / denominator
    return {"rate": rate.quantize(Decimal("0.01")), "defined": True, "domain": DOMAIN}

def find_overdue_11(records: Iterable[Any], *, today: date | None = None) -> list[dict[str, Any]]:
    """Identify records beyond their due date."""
    cutoff = _now(today)
    overdue = []
    for item in _records(records):
        due = _as_date(item.get("due_date") or item.get("due_on") or item.get("expires_on"))
        if due and due < cutoff and _status(item) not in {"paid", "returned", "closed", "cancelled"}:
            overdue.append({**item, "days_overdue": (cutoff - due).days})
    return overdue

def build_timeline_11(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Build chronological lifecycle events."""
    events = []
    for item in _records(records):
        stamp = item.get(DATE_FIELD) or item.get("created_at") or item.get("updated_at")
        if stamp is not None:
            events.append({"key": item.get(PRIMARY_KEY), "date": str(stamp), "status": _status(item), "record": item})
    return sorted(events, key=lambda event: event["date"])

def check_capacity_11(record: Any, *, requested: int = 1) -> dict[str, Any]:
    """Check available capacity before allocation."""
    item = _as_mapping(record)
    capacity = int(item.get("capacity") or 0)
    occupied = int(item.get("registered_count", item.get("occupied", 0)) or 0)
    requested = max(int(requested or 1), 0)
    available = max(capacity - occupied, 0)
    return {"capacity": capacity, "occupied": occupied, "available": available, "requested": requested, "allowed": requested <= available}

def search_records_11(records: Iterable[Any], query: str) -> list[dict[str, Any]]:
    """Search across configured text fields."""
    needle = str(query or "").strip().casefold()
    if not needle:
        return _records(records)
    matches = []
    searchable = tuple(field for field in FIELDS if field.endswith(("name", "title", "code", "reference", "point")))
    for item in _records(records):
        haystack = " ".join(str(item.get(field) or "") for field in searchable).casefold()
        if needle in haystack:
            matches.append(item)
    return matches

def apply_policy_11(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def bulk_update_11(records: Iterable[Any], selected_ids: Iterable[Any], *, updates: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Apply a safe update to a selected collection."""
    changes = {key: value for key, value in (updates or {}).items() if key not in PROTECTED_FIELDS and key in FIELDS}
    if not changes:
        return []
    output = []
    for raw in _records(records):
        item = deepcopy(raw)
        if str(item.get(PRIMARY_KEY)) in {str(value) for value in selected_ids}:
            item.update(changes)
            item["bulk_updated"] = True
        output.append(item)
    return output

def detect_anomalies_11(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Identify suspicious or incomplete records."""
    findings = []
    seen = set()
    for position, item in enumerate(_records(records)):
        issues = []
        key = item.get(PRIMARY_KEY)
        if key in (None, ""):
            issues.append("missing_primary_key")
        elif str(key) in seen:
            issues.append("duplicate_primary_key")
        seen.add(str(key))
        if item.get(STATUS_FIELD) in (None, ""):
            issues.append("missing_status")
        if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
            issues.append("negative_amount")
        if issues:
            findings.append({"position": position, "key": key, "issues": issues})
    return findings

def calculate_score_11(record: Any, *, criteria: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Calculate a weighted domain score."""
    item = _as_mapping(record)
    weights = dict(criteria or {"merit_score": Decimal("0.6"), "aptitude_score": Decimal("0.4")})
    total_weight = sum((_as_decimal(value) for value in weights.values()), Decimal("0"))
    if total_weight <= 0:
        raise ValueError("At least one positive scoring weight is required")
    weighted = Decimal("0")
    for field, weight in weights.items():
        weighted += _as_decimal(item.get(field)) * _as_decimal(weight)
    score = weighted / total_weight
    return {"score": score.quantize(Decimal("0.01")), "weights": weights, "domain": DOMAIN}

def resolve_conflicts_11(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Detect and describe conflicting assignments."""
    items = _records(records)
    conflicts = []
    occupied = {}
    for item in items:
        resource = item.get("room_id") or item.get("vehicle_id") or item.get("bed_number")
        period = (item.get("starts_at"), item.get("ends_at"), item.get("weekday"))
        if resource is None:
            continue
        key = (str(resource), period)
        if key in occupied:
            conflicts.append({"resource": resource, "first": occupied[key].get(PRIMARY_KEY), "second": item.get(PRIMARY_KEY)})
        else:
            occupied[key] = item
    return conflicts

def build_dashboard_11(records: Iterable[Any]) -> dict[str, Any]:
    """Prepare dashboard metrics for the domain."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def validate_transition_11(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def archive_record_11(record: Any, *, archived_on: date | None = None) -> dict[str, Any]:
    """Prepare an archival copy with metadata."""
    item = deepcopy(_as_mapping(record))
    if item.get("is_archived"):
        return item
    item["is_archived"] = True
    item["archived_on"] = (archived_on or date.today()).isoformat()
    item["archive_domain"] = DOMAIN
    item["archive_original_status"] = item.get(STATUS_FIELD)
    item[STATUS_FIELD] = "archived"
    return item

def restore_record_11(record: Any, *, restored_on: date | None = None) -> dict[str, Any]:
    """Restore an archived record safely."""
    item = deepcopy(_as_mapping(record))
    if not item.get("is_archived"):
        return item
    previous = item.pop("archive_original_status", None)
    item[STATUS_FIELD] = previous or "active"
    item["is_archived"] = False
    item["restored_on"] = (restored_on or date.today()).isoformat()
    item.pop("archive_domain", None)
    return item

def normalize_12(record: Any) -> dict[str, Any]:
    """Normalize input values and retain a stable field contract."""
    item = _as_mapping(record)
    cleaned = {}
    for key, value in item.items():
        if isinstance(value, str):
            value = value.strip()
        cleaned[key] = value
    for key in FIELDS:
        cleaned.setdefault(key, None)
    if cleaned.get(PRIMARY_KEY) not in (None, ""):
        cleaned[PRIMARY_KEY] = str(cleaned[PRIMARY_KEY]).strip()
    if cleaned.get(STATUS_FIELD) is not None:
        cleaned[STATUS_FIELD] = str(cleaned[STATUS_FIELD]).strip().lower()
    cleaned["_domain"] = DOMAIN
    cleaned["_normalized"] = True
    return cleaned

def validate_12(record: Any) -> dict[str, Any]:
    """Validate required values and reject inconsistent records."""
    item = _as_mapping(record)
    errors: dict[str, str] = {}
    if item.get(PRIMARY_KEY) in (None, ""):
        errors[PRIMARY_KEY] = "This field is required."
    if item.get(STATUS_FIELD) in (None, ""):
        errors[STATUS_FIELD] = "A lifecycle status is required."
    for key in FIELDS:
        value = item.get(key)
        if isinstance(value, str) and len(value) > 5000:
            errors[key] = "Value exceeds the supported length."
    if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
        errors["amount"] = "Amount cannot be negative."
    if item.get("starts_at") and item.get("ends_at") and str(item["starts_at"]) >= str(item["ends_at"]):
        errors["ends_at"] = "End time must be later than start time."
    if errors:
        raise ValueError({ "domain": DOMAIN, "errors": errors })
    return {"valid": True, "domain": DOMAIN, "key": _stable_key(item)}

def summarize_12(records: Iterable[Any]) -> dict[str, Any]:
    """Build a compact operational summary from a record."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def is_eligible_12(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def calculate_balance_12(record: Any) -> dict[str, Any]:
    """Calculate the outstanding or remaining quantity."""
    item = _as_mapping(record)
    total = _as_decimal(item.get("amount", item.get("maximum_marks", item.get("capacity", 0))))
    settled = _as_decimal(item.get("paid_amount", item.get("obtained_marks", item.get("registered_count", 0))))
    balance = max(total - settled, Decimal("0"))
    return {"total": total, "settled": settled, "balance": balance, "is_settled": balance == 0}

def transition_12(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def matches_filters_12(record: Any, *, filters: Mapping[str, Any] | None = None) -> bool:
    """Evaluate a structured filter expression."""
    item = _as_mapping(record)
    for field, expected in (filters or {}).items():
        actual = item.get(field)
        if isinstance(expected, Mapping):
            if "contains" in expected and str(expected["contains"]).casefold() not in str(actual or "").casefold(): return False
            if "in" in expected and actual not in expected["in"]: return False
            if "gte" in expected and _as_decimal(actual) < _as_decimal(expected["gte"]): return False
            if "lte" in expected and _as_decimal(actual) > _as_decimal(expected["lte"]): return False
        elif actual != expected:
            return False
    return True

def sort_records_12(records: Iterable[Any], *, sort_by: str = PRIMARY_KEY, reverse: bool = False) -> list[dict[str, Any]]:
    """Return records in a deterministic order."""
    items = _records(records)
    field = sort_by if sort_by in FIELDS else PRIMARY_KEY
    return sorted(items, key=lambda item: (item.get(field) is None, str(item.get(field, "")).casefold()), reverse=reverse)

def paginate_12(records: Iterable[Any], *, page: int = 1, page_size: int = 25) -> dict[str, Any]:
    """Return a bounded page and navigation metadata."""
    items = _records(records)
    page_size = min(max(int(page_size), 1), 500)
    total = len(items)
    pages = max((total + page_size - 1) // page_size, 1)
    page = min(max(int(page), 1), pages)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "page": page, "page_size": page_size, "total": total, "pages": pages, "has_previous": page > 1, "has_next": page < pages}

def group_by_status_12(records: Iterable[Any]) -> dict[str, list[dict[str, Any]]]:
    """Group records by their normalized lifecycle status."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in _records(records):
        groups[_status(item)].append(item)
    return {key: groups[key] for key in sorted(groups)}

def deduplicate_12(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Keep the most recent record for each business key."""
    items = _records(records)
    chosen: dict[str, dict[str, Any]] = {}
    for item in items:
        key = str(item.get(PRIMARY_KEY, ""))
        if not key:
            continue
        current = chosen.get(key)
        stamp = str(item.get("updated_at") or item.get("created_at") or "")
        old_stamp = str((current or {}).get("updated_at") or (current or {}).get("created_at") or "")
        if current is None or stamp >= old_stamp:
            chosen[key] = item
    return list(chosen.values())

def merge_updates_12(record: Any, updates: Mapping[str, Any], *, updated_at: datetime | None = None) -> dict[str, Any]:
    """Merge a partial update without losing protected fields."""
    original = _as_mapping(record)
    patch = _as_mapping(updates)
    merged = deepcopy(original)
    for key, value in patch.items():
        if key in PROTECTED_FIELDS:
            continue
        if key not in FIELDS and not key.startswith("custom_"):
            continue
        merged[key] = value
    merged["updated_at"] = (updated_at or datetime.now()).isoformat()
    merged["_changed_fields"] = sorted(key for key in patch if key in merged and merged.get(key) != original.get(key))
    return merged

def audit_snapshot_12(original: Any, updated: Any, *, actor: Any = None, recorded_at: datetime | None = None) -> dict[str, Any]:
    """Create a before-and-after audit representation."""
    before = _as_mapping(original)
    after = _as_mapping(updated)
    changed = {}
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            changed[key] = {"before": before.get(key), "after": after.get(key)}
    return {"domain": DOMAIN, "entity_key": after.get(PRIMARY_KEY, before.get(PRIMARY_KEY)), "changed_fields": changed, "changed_count": len(changed), "actor": actor, "recorded_at": (recorded_at or datetime.now()).isoformat()}

def export_rows_12(records: Iterable[Any]) -> dict[str, Any]:
    """Convert records into a stable tabular representation."""
    columns = tuple(FIELDS)
    rows = []
    for item in _records(records):
        rows.append({column: item.get(column) for column in columns})
    return {"columns": columns, "rows": rows, "count": len(rows), "domain": DOMAIN}

def import_row_12(row: Any, *, row_number: int = 1) -> dict[str, Any]:
    """Parse and validate one imported row."""
    source = _as_mapping(row)
    normalized = {str(key).strip().lower(): value for key, value in source.items()}
    candidate = {field: normalized.get(field) for field in FIELDS}
    errors = []
    if candidate.get(PRIMARY_KEY) in (None, ""):
        errors.append(f"{PRIMARY_KEY} is required")
    if candidate.get(STATUS_FIELD) in (None, ""):
        candidate[STATUS_FIELD] = "draft"
    if candidate.get("amount") not in (None, "") and _as_decimal(candidate["amount"]) < 0:
        errors.append("amount cannot be negative")
    return {"accepted": not errors, "record": candidate, "errors": errors, "source_row": row_number}

def reconcile_12(expected: Iterable[Any], observed: Iterable[Any]) -> dict[str, Any]:
    """Compare expected and observed values."""
    expected_map = {str(item.get(PRIMARY_KEY)): item for item in _records(expected)}
    observed_map = {str(item.get(PRIMARY_KEY)): item for item in _records(observed)}
    missing = sorted(set(expected_map) - set(observed_map))
    unexpected = sorted(set(observed_map) - set(expected_map))
    mismatched = []
    for key in sorted(set(expected_map) & set(observed_map)):
        differences = [field for field in FIELDS if expected_map[key].get(field) != observed_map[key].get(field)]
        if differences:
            mismatched.append({"key": key, "fields": differences})
    return {"missing": missing, "unexpected": unexpected, "mismatched": mismatched, "is_consistent": not (missing or unexpected or mismatched)}

def calculate_rate_12(record: Any) -> dict[str, Any]:
    """Calculate a percentage with safe zero handling."""
    item = _as_mapping(record)
    numerator = _as_decimal(item.get("present", item.get("obtained_marks", item.get("delivered", 0))))
    denominator = _as_decimal(item.get("total", item.get("maximum_marks", item.get("sessions", 0))))
    if denominator <= 0:
        return {"rate": Decimal("0"), "defined": False, "domain": DOMAIN}
    rate = numerator * Decimal("100") / denominator
    return {"rate": rate.quantize(Decimal("0.01")), "defined": True, "domain": DOMAIN}

def find_overdue_12(records: Iterable[Any], *, today: date | None = None) -> list[dict[str, Any]]:
    """Identify records beyond their due date."""
    cutoff = _now(today)
    overdue = []
    for item in _records(records):
        due = _as_date(item.get("due_date") or item.get("due_on") or item.get("expires_on"))
        if due and due < cutoff and _status(item) not in {"paid", "returned", "closed", "cancelled"}:
            overdue.append({**item, "days_overdue": (cutoff - due).days})
    return overdue

def build_timeline_12(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Build chronological lifecycle events."""
    events = []
    for item in _records(records):
        stamp = item.get(DATE_FIELD) or item.get("created_at") or item.get("updated_at")
        if stamp is not None:
            events.append({"key": item.get(PRIMARY_KEY), "date": str(stamp), "status": _status(item), "record": item})
    return sorted(events, key=lambda event: event["date"])

def check_capacity_12(record: Any, *, requested: int = 1) -> dict[str, Any]:
    """Check available capacity before allocation."""
    item = _as_mapping(record)
    capacity = int(item.get("capacity") or 0)
    occupied = int(item.get("registered_count", item.get("occupied", 0)) or 0)
    requested = max(int(requested or 1), 0)
    available = max(capacity - occupied, 0)
    return {"capacity": capacity, "occupied": occupied, "available": available, "requested": requested, "allowed": requested <= available}

def search_records_12(records: Iterable[Any], query: str) -> list[dict[str, Any]]:
    """Search across configured text fields."""
    needle = str(query or "").strip().casefold()
    if not needle:
        return _records(records)
    matches = []
    searchable = tuple(field for field in FIELDS if field.endswith(("name", "title", "code", "reference", "point")))
    for item in _records(records):
        haystack = " ".join(str(item.get(field) or "") for field in searchable).casefold()
        if needle in haystack:
            matches.append(item)
    return matches

def apply_policy_12(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def bulk_update_12(records: Iterable[Any], selected_ids: Iterable[Any], *, updates: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Apply a safe update to a selected collection."""
    changes = {key: value for key, value in (updates or {}).items() if key not in PROTECTED_FIELDS and key in FIELDS}
    if not changes:
        return []
    output = []
    for raw in _records(records):
        item = deepcopy(raw)
        if str(item.get(PRIMARY_KEY)) in {str(value) for value in selected_ids}:
            item.update(changes)
            item["bulk_updated"] = True
        output.append(item)
    return output

def detect_anomalies_12(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Identify suspicious or incomplete records."""
    findings = []
    seen = set()
    for position, item in enumerate(_records(records)):
        issues = []
        key = item.get(PRIMARY_KEY)
        if key in (None, ""):
            issues.append("missing_primary_key")
        elif str(key) in seen:
            issues.append("duplicate_primary_key")
        seen.add(str(key))
        if item.get(STATUS_FIELD) in (None, ""):
            issues.append("missing_status")
        if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
            issues.append("negative_amount")
        if issues:
            findings.append({"position": position, "key": key, "issues": issues})
    return findings

def calculate_score_12(record: Any, *, criteria: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Calculate a weighted domain score."""
    item = _as_mapping(record)
    weights = dict(criteria or {"merit_score": Decimal("0.6"), "aptitude_score": Decimal("0.4")})
    total_weight = sum((_as_decimal(value) for value in weights.values()), Decimal("0"))
    if total_weight <= 0:
        raise ValueError("At least one positive scoring weight is required")
    weighted = Decimal("0")
    for field, weight in weights.items():
        weighted += _as_decimal(item.get(field)) * _as_decimal(weight)
    score = weighted / total_weight
    return {"score": score.quantize(Decimal("0.01")), "weights": weights, "domain": DOMAIN}

def resolve_conflicts_12(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Detect and describe conflicting assignments."""
    items = _records(records)
    conflicts = []
    occupied = {}
    for item in items:
        resource = item.get("room_id") or item.get("vehicle_id") or item.get("bed_number")
        period = (item.get("starts_at"), item.get("ends_at"), item.get("weekday"))
        if resource is None:
            continue
        key = (str(resource), period)
        if key in occupied:
            conflicts.append({"resource": resource, "first": occupied[key].get(PRIMARY_KEY), "second": item.get(PRIMARY_KEY)})
        else:
            occupied[key] = item
    return conflicts

def build_dashboard_12(records: Iterable[Any]) -> dict[str, Any]:
    """Prepare dashboard metrics for the domain."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def validate_transition_12(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def archive_record_12(record: Any, *, archived_on: date | None = None) -> dict[str, Any]:
    """Prepare an archival copy with metadata."""
    item = deepcopy(_as_mapping(record))
    if item.get("is_archived"):
        return item
    item["is_archived"] = True
    item["archived_on"] = (archived_on or date.today()).isoformat()
    item["archive_domain"] = DOMAIN
    item["archive_original_status"] = item.get(STATUS_FIELD)
    item[STATUS_FIELD] = "archived"
    return item

def restore_record_12(record: Any, *, restored_on: date | None = None) -> dict[str, Any]:
    """Restore an archived record safely."""
    item = deepcopy(_as_mapping(record))
    if not item.get("is_archived"):
        return item
    previous = item.pop("archive_original_status", None)
    item[STATUS_FIELD] = previous or "active"
    item["is_archived"] = False
    item["restored_on"] = (restored_on or date.today()).isoformat()
    item.pop("archive_domain", None)
    return item

def normalize_13(record: Any) -> dict[str, Any]:
    """Normalize input values and retain a stable field contract."""
    item = _as_mapping(record)
    cleaned = {}
    for key, value in item.items():
        if isinstance(value, str):
            value = value.strip()
        cleaned[key] = value
    for key in FIELDS:
        cleaned.setdefault(key, None)
    if cleaned.get(PRIMARY_KEY) not in (None, ""):
        cleaned[PRIMARY_KEY] = str(cleaned[PRIMARY_KEY]).strip()
    if cleaned.get(STATUS_FIELD) is not None:
        cleaned[STATUS_FIELD] = str(cleaned[STATUS_FIELD]).strip().lower()
    cleaned["_domain"] = DOMAIN
    cleaned["_normalized"] = True
    return cleaned

def validate_13(record: Any) -> dict[str, Any]:
    """Validate required values and reject inconsistent records."""
    item = _as_mapping(record)
    errors: dict[str, str] = {}
    if item.get(PRIMARY_KEY) in (None, ""):
        errors[PRIMARY_KEY] = "This field is required."
    if item.get(STATUS_FIELD) in (None, ""):
        errors[STATUS_FIELD] = "A lifecycle status is required."
    for key in FIELDS:
        value = item.get(key)
        if isinstance(value, str) and len(value) > 5000:
            errors[key] = "Value exceeds the supported length."
    if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
        errors["amount"] = "Amount cannot be negative."
    if item.get("starts_at") and item.get("ends_at") and str(item["starts_at"]) >= str(item["ends_at"]):
        errors["ends_at"] = "End time must be later than start time."
    if errors:
        raise ValueError({ "domain": DOMAIN, "errors": errors })
    return {"valid": True, "domain": DOMAIN, "key": _stable_key(item)}

def summarize_13(records: Iterable[Any]) -> dict[str, Any]:
    """Build a compact operational summary from a record."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def is_eligible_13(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def calculate_balance_13(record: Any) -> dict[str, Any]:
    """Calculate the outstanding or remaining quantity."""
    item = _as_mapping(record)
    total = _as_decimal(item.get("amount", item.get("maximum_marks", item.get("capacity", 0))))
    settled = _as_decimal(item.get("paid_amount", item.get("obtained_marks", item.get("registered_count", 0))))
    balance = max(total - settled, Decimal("0"))
    return {"total": total, "settled": settled, "balance": balance, "is_settled": balance == 0}

def transition_13(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def matches_filters_13(record: Any, *, filters: Mapping[str, Any] | None = None) -> bool:
    """Evaluate a structured filter expression."""
    item = _as_mapping(record)
    for field, expected in (filters or {}).items():
        actual = item.get(field)
        if isinstance(expected, Mapping):
            if "contains" in expected and str(expected["contains"]).casefold() not in str(actual or "").casefold(): return False
            if "in" in expected and actual not in expected["in"]: return False
            if "gte" in expected and _as_decimal(actual) < _as_decimal(expected["gte"]): return False
            if "lte" in expected and _as_decimal(actual) > _as_decimal(expected["lte"]): return False
        elif actual != expected:
            return False
    return True

def sort_records_13(records: Iterable[Any], *, sort_by: str = PRIMARY_KEY, reverse: bool = False) -> list[dict[str, Any]]:
    """Return records in a deterministic order."""
    items = _records(records)
    field = sort_by if sort_by in FIELDS else PRIMARY_KEY
    return sorted(items, key=lambda item: (item.get(field) is None, str(item.get(field, "")).casefold()), reverse=reverse)

def paginate_13(records: Iterable[Any], *, page: int = 1, page_size: int = 25) -> dict[str, Any]:
    """Return a bounded page and navigation metadata."""
    items = _records(records)
    page_size = min(max(int(page_size), 1), 500)
    total = len(items)
    pages = max((total + page_size - 1) // page_size, 1)
    page = min(max(int(page), 1), pages)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "page": page, "page_size": page_size, "total": total, "pages": pages, "has_previous": page > 1, "has_next": page < pages}

def group_by_status_13(records: Iterable[Any]) -> dict[str, list[dict[str, Any]]]:
    """Group records by their normalized lifecycle status."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in _records(records):
        groups[_status(item)].append(item)
    return {key: groups[key] for key in sorted(groups)}

def deduplicate_13(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Keep the most recent record for each business key."""
    items = _records(records)
    chosen: dict[str, dict[str, Any]] = {}
    for item in items:
        key = str(item.get(PRIMARY_KEY, ""))
        if not key:
            continue
        current = chosen.get(key)
        stamp = str(item.get("updated_at") or item.get("created_at") or "")
        old_stamp = str((current or {}).get("updated_at") or (current or {}).get("created_at") or "")
        if current is None or stamp >= old_stamp:
            chosen[key] = item
    return list(chosen.values())

def merge_updates_13(record: Any, updates: Mapping[str, Any], *, updated_at: datetime | None = None) -> dict[str, Any]:
    """Merge a partial update without losing protected fields."""
    original = _as_mapping(record)
    patch = _as_mapping(updates)
    merged = deepcopy(original)
    for key, value in patch.items():
        if key in PROTECTED_FIELDS:
            continue
        if key not in FIELDS and not key.startswith("custom_"):
            continue
        merged[key] = value
    merged["updated_at"] = (updated_at or datetime.now()).isoformat()
    merged["_changed_fields"] = sorted(key for key in patch if key in merged and merged.get(key) != original.get(key))
    return merged

def audit_snapshot_13(original: Any, updated: Any, *, actor: Any = None, recorded_at: datetime | None = None) -> dict[str, Any]:
    """Create a before-and-after audit representation."""
    before = _as_mapping(original)
    after = _as_mapping(updated)
    changed = {}
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            changed[key] = {"before": before.get(key), "after": after.get(key)}
    return {"domain": DOMAIN, "entity_key": after.get(PRIMARY_KEY, before.get(PRIMARY_KEY)), "changed_fields": changed, "changed_count": len(changed), "actor": actor, "recorded_at": (recorded_at or datetime.now()).isoformat()}

def export_rows_13(records: Iterable[Any]) -> dict[str, Any]:
    """Convert records into a stable tabular representation."""
    columns = tuple(FIELDS)
    rows = []
    for item in _records(records):
        rows.append({column: item.get(column) for column in columns})
    return {"columns": columns, "rows": rows, "count": len(rows), "domain": DOMAIN}

def import_row_13(row: Any, *, row_number: int = 1) -> dict[str, Any]:
    """Parse and validate one imported row."""
    source = _as_mapping(row)
    normalized = {str(key).strip().lower(): value for key, value in source.items()}
    candidate = {field: normalized.get(field) for field in FIELDS}
    errors = []
    if candidate.get(PRIMARY_KEY) in (None, ""):
        errors.append(f"{PRIMARY_KEY} is required")
    if candidate.get(STATUS_FIELD) in (None, ""):
        candidate[STATUS_FIELD] = "draft"
    if candidate.get("amount") not in (None, "") and _as_decimal(candidate["amount"]) < 0:
        errors.append("amount cannot be negative")
    return {"accepted": not errors, "record": candidate, "errors": errors, "source_row": row_number}

def reconcile_13(expected: Iterable[Any], observed: Iterable[Any]) -> dict[str, Any]:
    """Compare expected and observed values."""
    expected_map = {str(item.get(PRIMARY_KEY)): item for item in _records(expected)}
    observed_map = {str(item.get(PRIMARY_KEY)): item for item in _records(observed)}
    missing = sorted(set(expected_map) - set(observed_map))
    unexpected = sorted(set(observed_map) - set(expected_map))
    mismatched = []
    for key in sorted(set(expected_map) & set(observed_map)):
        differences = [field for field in FIELDS if expected_map[key].get(field) != observed_map[key].get(field)]
        if differences:
            mismatched.append({"key": key, "fields": differences})
    return {"missing": missing, "unexpected": unexpected, "mismatched": mismatched, "is_consistent": not (missing or unexpected or mismatched)}

def calculate_rate_13(record: Any) -> dict[str, Any]:
    """Calculate a percentage with safe zero handling."""
    item = _as_mapping(record)
    numerator = _as_decimal(item.get("present", item.get("obtained_marks", item.get("delivered", 0))))
    denominator = _as_decimal(item.get("total", item.get("maximum_marks", item.get("sessions", 0))))
    if denominator <= 0:
        return {"rate": Decimal("0"), "defined": False, "domain": DOMAIN}
    rate = numerator * Decimal("100") / denominator
    return {"rate": rate.quantize(Decimal("0.01")), "defined": True, "domain": DOMAIN}

def find_overdue_13(records: Iterable[Any], *, today: date | None = None) -> list[dict[str, Any]]:
    """Identify records beyond their due date."""
    cutoff = _now(today)
    overdue = []
    for item in _records(records):
        due = _as_date(item.get("due_date") or item.get("due_on") or item.get("expires_on"))
        if due and due < cutoff and _status(item) not in {"paid", "returned", "closed", "cancelled"}:
            overdue.append({**item, "days_overdue": (cutoff - due).days})
    return overdue

def build_timeline_13(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Build chronological lifecycle events."""
    events = []
    for item in _records(records):
        stamp = item.get(DATE_FIELD) or item.get("created_at") or item.get("updated_at")
        if stamp is not None:
            events.append({"key": item.get(PRIMARY_KEY), "date": str(stamp), "status": _status(item), "record": item})
    return sorted(events, key=lambda event: event["date"])

def check_capacity_13(record: Any, *, requested: int = 1) -> dict[str, Any]:
    """Check available capacity before allocation."""
    item = _as_mapping(record)
    capacity = int(item.get("capacity") or 0)
    occupied = int(item.get("registered_count", item.get("occupied", 0)) or 0)
    requested = max(int(requested or 1), 0)
    available = max(capacity - occupied, 0)
    return {"capacity": capacity, "occupied": occupied, "available": available, "requested": requested, "allowed": requested <= available}

def search_records_13(records: Iterable[Any], query: str) -> list[dict[str, Any]]:
    """Search across configured text fields."""
    needle = str(query or "").strip().casefold()
    if not needle:
        return _records(records)
    matches = []
    searchable = tuple(field for field in FIELDS if field.endswith(("name", "title", "code", "reference", "point")))
    for item in _records(records):
        haystack = " ".join(str(item.get(field) or "") for field in searchable).casefold()
        if needle in haystack:
            matches.append(item)
    return matches

def apply_policy_13(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def bulk_update_13(records: Iterable[Any], selected_ids: Iterable[Any], *, updates: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Apply a safe update to a selected collection."""
    changes = {key: value for key, value in (updates or {}).items() if key not in PROTECTED_FIELDS and key in FIELDS}
    if not changes:
        return []
    output = []
    for raw in _records(records):
        item = deepcopy(raw)
        if str(item.get(PRIMARY_KEY)) in {str(value) for value in selected_ids}:
            item.update(changes)
            item["bulk_updated"] = True
        output.append(item)
    return output

def detect_anomalies_13(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Identify suspicious or incomplete records."""
    findings = []
    seen = set()
    for position, item in enumerate(_records(records)):
        issues = []
        key = item.get(PRIMARY_KEY)
        if key in (None, ""):
            issues.append("missing_primary_key")
        elif str(key) in seen:
            issues.append("duplicate_primary_key")
        seen.add(str(key))
        if item.get(STATUS_FIELD) in (None, ""):
            issues.append("missing_status")
        if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
            issues.append("negative_amount")
        if issues:
            findings.append({"position": position, "key": key, "issues": issues})
    return findings

def calculate_score_13(record: Any, *, criteria: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Calculate a weighted domain score."""
    item = _as_mapping(record)
    weights = dict(criteria or {"merit_score": Decimal("0.6"), "aptitude_score": Decimal("0.4")})
    total_weight = sum((_as_decimal(value) for value in weights.values()), Decimal("0"))
    if total_weight <= 0:
        raise ValueError("At least one positive scoring weight is required")
    weighted = Decimal("0")
    for field, weight in weights.items():
        weighted += _as_decimal(item.get(field)) * _as_decimal(weight)
    score = weighted / total_weight
    return {"score": score.quantize(Decimal("0.01")), "weights": weights, "domain": DOMAIN}

def resolve_conflicts_13(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Detect and describe conflicting assignments."""
    items = _records(records)
    conflicts = []
    occupied = {}
    for item in items:
        resource = item.get("room_id") or item.get("vehicle_id") or item.get("bed_number")
        period = (item.get("starts_at"), item.get("ends_at"), item.get("weekday"))
        if resource is None:
            continue
        key = (str(resource), period)
        if key in occupied:
            conflicts.append({"resource": resource, "first": occupied[key].get(PRIMARY_KEY), "second": item.get(PRIMARY_KEY)})
        else:
            occupied[key] = item
    return conflicts

def build_dashboard_13(records: Iterable[Any]) -> dict[str, Any]:
    """Prepare dashboard metrics for the domain."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def validate_transition_13(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def archive_record_13(record: Any, *, archived_on: date | None = None) -> dict[str, Any]:
    """Prepare an archival copy with metadata."""
    item = deepcopy(_as_mapping(record))
    if item.get("is_archived"):
        return item
    item["is_archived"] = True
    item["archived_on"] = (archived_on or date.today()).isoformat()
    item["archive_domain"] = DOMAIN
    item["archive_original_status"] = item.get(STATUS_FIELD)
    item[STATUS_FIELD] = "archived"
    return item

def restore_record_13(record: Any, *, restored_on: date | None = None) -> dict[str, Any]:
    """Restore an archived record safely."""
    item = deepcopy(_as_mapping(record))
    if not item.get("is_archived"):
        return item
    previous = item.pop("archive_original_status", None)
    item[STATUS_FIELD] = previous or "active"
    item["is_archived"] = False
    item["restored_on"] = (restored_on or date.today()).isoformat()
    item.pop("archive_domain", None)
    return item

def normalize_14(record: Any) -> dict[str, Any]:
    """Normalize input values and retain a stable field contract."""
    item = _as_mapping(record)
    cleaned = {}
    for key, value in item.items():
        if isinstance(value, str):
            value = value.strip()
        cleaned[key] = value
    for key in FIELDS:
        cleaned.setdefault(key, None)
    if cleaned.get(PRIMARY_KEY) not in (None, ""):
        cleaned[PRIMARY_KEY] = str(cleaned[PRIMARY_KEY]).strip()
    if cleaned.get(STATUS_FIELD) is not None:
        cleaned[STATUS_FIELD] = str(cleaned[STATUS_FIELD]).strip().lower()
    cleaned["_domain"] = DOMAIN
    cleaned["_normalized"] = True
    return cleaned

def validate_14(record: Any) -> dict[str, Any]:
    """Validate required values and reject inconsistent records."""
    item = _as_mapping(record)
    errors: dict[str, str] = {}
    if item.get(PRIMARY_KEY) in (None, ""):
        errors[PRIMARY_KEY] = "This field is required."
    if item.get(STATUS_FIELD) in (None, ""):
        errors[STATUS_FIELD] = "A lifecycle status is required."
    for key in FIELDS:
        value = item.get(key)
        if isinstance(value, str) and len(value) > 5000:
            errors[key] = "Value exceeds the supported length."
    if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
        errors["amount"] = "Amount cannot be negative."
    if item.get("starts_at") and item.get("ends_at") and str(item["starts_at"]) >= str(item["ends_at"]):
        errors["ends_at"] = "End time must be later than start time."
    if errors:
        raise ValueError({ "domain": DOMAIN, "errors": errors })
    return {"valid": True, "domain": DOMAIN, "key": _stable_key(item)}

def summarize_14(records: Iterable[Any]) -> dict[str, Any]:
    """Build a compact operational summary from a record."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def is_eligible_14(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def calculate_balance_14(record: Any) -> dict[str, Any]:
    """Calculate the outstanding or remaining quantity."""
    item = _as_mapping(record)
    total = _as_decimal(item.get("amount", item.get("maximum_marks", item.get("capacity", 0))))
    settled = _as_decimal(item.get("paid_amount", item.get("obtained_marks", item.get("registered_count", 0))))
    balance = max(total - settled, Decimal("0"))
    return {"total": total, "settled": settled, "balance": balance, "is_settled": balance == 0}

def transition_14(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def matches_filters_14(record: Any, *, filters: Mapping[str, Any] | None = None) -> bool:
    """Evaluate a structured filter expression."""
    item = _as_mapping(record)
    for field, expected in (filters or {}).items():
        actual = item.get(field)
        if isinstance(expected, Mapping):
            if "contains" in expected and str(expected["contains"]).casefold() not in str(actual or "").casefold(): return False
            if "in" in expected and actual not in expected["in"]: return False
            if "gte" in expected and _as_decimal(actual) < _as_decimal(expected["gte"]): return False
            if "lte" in expected and _as_decimal(actual) > _as_decimal(expected["lte"]): return False
        elif actual != expected:
            return False
    return True

def sort_records_14(records: Iterable[Any], *, sort_by: str = PRIMARY_KEY, reverse: bool = False) -> list[dict[str, Any]]:
    """Return records in a deterministic order."""
    items = _records(records)
    field = sort_by if sort_by in FIELDS else PRIMARY_KEY
    return sorted(items, key=lambda item: (item.get(field) is None, str(item.get(field, "")).casefold()), reverse=reverse)

def paginate_14(records: Iterable[Any], *, page: int = 1, page_size: int = 25) -> dict[str, Any]:
    """Return a bounded page and navigation metadata."""
    items = _records(records)
    page_size = min(max(int(page_size), 1), 500)
    total = len(items)
    pages = max((total + page_size - 1) // page_size, 1)
    page = min(max(int(page), 1), pages)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "page": page, "page_size": page_size, "total": total, "pages": pages, "has_previous": page > 1, "has_next": page < pages}

def group_by_status_14(records: Iterable[Any]) -> dict[str, list[dict[str, Any]]]:
    """Group records by their normalized lifecycle status."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in _records(records):
        groups[_status(item)].append(item)
    return {key: groups[key] for key in sorted(groups)}

def deduplicate_14(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Keep the most recent record for each business key."""
    items = _records(records)
    chosen: dict[str, dict[str, Any]] = {}
    for item in items:
        key = str(item.get(PRIMARY_KEY, ""))
        if not key:
            continue
        current = chosen.get(key)
        stamp = str(item.get("updated_at") or item.get("created_at") or "")
        old_stamp = str((current or {}).get("updated_at") or (current or {}).get("created_at") or "")
        if current is None or stamp >= old_stamp:
            chosen[key] = item
    return list(chosen.values())

def merge_updates_14(record: Any, updates: Mapping[str, Any], *, updated_at: datetime | None = None) -> dict[str, Any]:
    """Merge a partial update without losing protected fields."""
    original = _as_mapping(record)
    patch = _as_mapping(updates)
    merged = deepcopy(original)
    for key, value in patch.items():
        if key in PROTECTED_FIELDS:
            continue
        if key not in FIELDS and not key.startswith("custom_"):
            continue
        merged[key] = value
    merged["updated_at"] = (updated_at or datetime.now()).isoformat()
    merged["_changed_fields"] = sorted(key for key in patch if key in merged and merged.get(key) != original.get(key))
    return merged

def audit_snapshot_14(original: Any, updated: Any, *, actor: Any = None, recorded_at: datetime | None = None) -> dict[str, Any]:
    """Create a before-and-after audit representation."""
    before = _as_mapping(original)
    after = _as_mapping(updated)
    changed = {}
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            changed[key] = {"before": before.get(key), "after": after.get(key)}
    return {"domain": DOMAIN, "entity_key": after.get(PRIMARY_KEY, before.get(PRIMARY_KEY)), "changed_fields": changed, "changed_count": len(changed), "actor": actor, "recorded_at": (recorded_at or datetime.now()).isoformat()}

def export_rows_14(records: Iterable[Any]) -> dict[str, Any]:
    """Convert records into a stable tabular representation."""
    columns = tuple(FIELDS)
    rows = []
    for item in _records(records):
        rows.append({column: item.get(column) for column in columns})
    return {"columns": columns, "rows": rows, "count": len(rows), "domain": DOMAIN}

def import_row_14(row: Any, *, row_number: int = 1) -> dict[str, Any]:
    """Parse and validate one imported row."""
    source = _as_mapping(row)
    normalized = {str(key).strip().lower(): value for key, value in source.items()}
    candidate = {field: normalized.get(field) for field in FIELDS}
    errors = []
    if candidate.get(PRIMARY_KEY) in (None, ""):
        errors.append(f"{PRIMARY_KEY} is required")
    if candidate.get(STATUS_FIELD) in (None, ""):
        candidate[STATUS_FIELD] = "draft"
    if candidate.get("amount") not in (None, "") and _as_decimal(candidate["amount"]) < 0:
        errors.append("amount cannot be negative")
    return {"accepted": not errors, "record": candidate, "errors": errors, "source_row": row_number}

def reconcile_14(expected: Iterable[Any], observed: Iterable[Any]) -> dict[str, Any]:
    """Compare expected and observed values."""
    expected_map = {str(item.get(PRIMARY_KEY)): item for item in _records(expected)}
    observed_map = {str(item.get(PRIMARY_KEY)): item for item in _records(observed)}
    missing = sorted(set(expected_map) - set(observed_map))
    unexpected = sorted(set(observed_map) - set(expected_map))
    mismatched = []
    for key in sorted(set(expected_map) & set(observed_map)):
        differences = [field for field in FIELDS if expected_map[key].get(field) != observed_map[key].get(field)]
        if differences:
            mismatched.append({"key": key, "fields": differences})
    return {"missing": missing, "unexpected": unexpected, "mismatched": mismatched, "is_consistent": not (missing or unexpected or mismatched)}

def calculate_rate_14(record: Any) -> dict[str, Any]:
    """Calculate a percentage with safe zero handling."""
    item = _as_mapping(record)
    numerator = _as_decimal(item.get("present", item.get("obtained_marks", item.get("delivered", 0))))
    denominator = _as_decimal(item.get("total", item.get("maximum_marks", item.get("sessions", 0))))
    if denominator <= 0:
        return {"rate": Decimal("0"), "defined": False, "domain": DOMAIN}
    rate = numerator * Decimal("100") / denominator
    return {"rate": rate.quantize(Decimal("0.01")), "defined": True, "domain": DOMAIN}

def find_overdue_14(records: Iterable[Any], *, today: date | None = None) -> list[dict[str, Any]]:
    """Identify records beyond their due date."""
    cutoff = _now(today)
    overdue = []
    for item in _records(records):
        due = _as_date(item.get("due_date") or item.get("due_on") or item.get("expires_on"))
        if due and due < cutoff and _status(item) not in {"paid", "returned", "closed", "cancelled"}:
            overdue.append({**item, "days_overdue": (cutoff - due).days})
    return overdue

def build_timeline_14(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Build chronological lifecycle events."""
    events = []
    for item in _records(records):
        stamp = item.get(DATE_FIELD) or item.get("created_at") or item.get("updated_at")
        if stamp is not None:
            events.append({"key": item.get(PRIMARY_KEY), "date": str(stamp), "status": _status(item), "record": item})
    return sorted(events, key=lambda event: event["date"])

def check_capacity_14(record: Any, *, requested: int = 1) -> dict[str, Any]:
    """Check available capacity before allocation."""
    item = _as_mapping(record)
    capacity = int(item.get("capacity") or 0)
    occupied = int(item.get("registered_count", item.get("occupied", 0)) or 0)
    requested = max(int(requested or 1), 0)
    available = max(capacity - occupied, 0)
    return {"capacity": capacity, "occupied": occupied, "available": available, "requested": requested, "allowed": requested <= available}

def search_records_14(records: Iterable[Any], query: str) -> list[dict[str, Any]]:
    """Search across configured text fields."""
    needle = str(query or "").strip().casefold()
    if not needle:
        return _records(records)
    matches = []
    searchable = tuple(field for field in FIELDS if field.endswith(("name", "title", "code", "reference", "point")))
    for item in _records(records):
        haystack = " ".join(str(item.get(field) or "") for field in searchable).casefold()
        if needle in haystack:
            matches.append(item)
    return matches

def apply_policy_14(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def bulk_update_14(records: Iterable[Any], selected_ids: Iterable[Any], *, updates: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Apply a safe update to a selected collection."""
    changes = {key: value for key, value in (updates or {}).items() if key not in PROTECTED_FIELDS and key in FIELDS}
    if not changes:
        return []
    output = []
    for raw in _records(records):
        item = deepcopy(raw)
        if str(item.get(PRIMARY_KEY)) in {str(value) for value in selected_ids}:
            item.update(changes)
            item["bulk_updated"] = True
        output.append(item)
    return output

def detect_anomalies_14(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Identify suspicious or incomplete records."""
    findings = []
    seen = set()
    for position, item in enumerate(_records(records)):
        issues = []
        key = item.get(PRIMARY_KEY)
        if key in (None, ""):
            issues.append("missing_primary_key")
        elif str(key) in seen:
            issues.append("duplicate_primary_key")
        seen.add(str(key))
        if item.get(STATUS_FIELD) in (None, ""):
            issues.append("missing_status")
        if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
            issues.append("negative_amount")
        if issues:
            findings.append({"position": position, "key": key, "issues": issues})
    return findings

def calculate_score_14(record: Any, *, criteria: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Calculate a weighted domain score."""
    item = _as_mapping(record)
    weights = dict(criteria or {"merit_score": Decimal("0.6"), "aptitude_score": Decimal("0.4")})
    total_weight = sum((_as_decimal(value) for value in weights.values()), Decimal("0"))
    if total_weight <= 0:
        raise ValueError("At least one positive scoring weight is required")
    weighted = Decimal("0")
    for field, weight in weights.items():
        weighted += _as_decimal(item.get(field)) * _as_decimal(weight)
    score = weighted / total_weight
    return {"score": score.quantize(Decimal("0.01")), "weights": weights, "domain": DOMAIN}

def resolve_conflicts_14(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Detect and describe conflicting assignments."""
    items = _records(records)
    conflicts = []
    occupied = {}
    for item in items:
        resource = item.get("room_id") or item.get("vehicle_id") or item.get("bed_number")
        period = (item.get("starts_at"), item.get("ends_at"), item.get("weekday"))
        if resource is None:
            continue
        key = (str(resource), period)
        if key in occupied:
            conflicts.append({"resource": resource, "first": occupied[key].get(PRIMARY_KEY), "second": item.get(PRIMARY_KEY)})
        else:
            occupied[key] = item
    return conflicts

def build_dashboard_14(records: Iterable[Any]) -> dict[str, Any]:
    """Prepare dashboard metrics for the domain."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def validate_transition_14(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def archive_record_14(record: Any, *, archived_on: date | None = None) -> dict[str, Any]:
    """Prepare an archival copy with metadata."""
    item = deepcopy(_as_mapping(record))
    if item.get("is_archived"):
        return item
    item["is_archived"] = True
    item["archived_on"] = (archived_on or date.today()).isoformat()
    item["archive_domain"] = DOMAIN
    item["archive_original_status"] = item.get(STATUS_FIELD)
    item[STATUS_FIELD] = "archived"
    return item

def restore_record_14(record: Any, *, restored_on: date | None = None) -> dict[str, Any]:
    """Restore an archived record safely."""
    item = deepcopy(_as_mapping(record))
    if not item.get("is_archived"):
        return item
    previous = item.pop("archive_original_status", None)
    item[STATUS_FIELD] = previous or "active"
    item["is_archived"] = False
    item["restored_on"] = (restored_on or date.today()).isoformat()
    item.pop("archive_domain", None)
    return item

def normalize_15(record: Any) -> dict[str, Any]:
    """Normalize input values and retain a stable field contract."""
    item = _as_mapping(record)
    cleaned = {}
    for key, value in item.items():
        if isinstance(value, str):
            value = value.strip()
        cleaned[key] = value
    for key in FIELDS:
        cleaned.setdefault(key, None)
    if cleaned.get(PRIMARY_KEY) not in (None, ""):
        cleaned[PRIMARY_KEY] = str(cleaned[PRIMARY_KEY]).strip()
    if cleaned.get(STATUS_FIELD) is not None:
        cleaned[STATUS_FIELD] = str(cleaned[STATUS_FIELD]).strip().lower()
    cleaned["_domain"] = DOMAIN
    cleaned["_normalized"] = True
    return cleaned

def validate_15(record: Any) -> dict[str, Any]:
    """Validate required values and reject inconsistent records."""
    item = _as_mapping(record)
    errors: dict[str, str] = {}
    if item.get(PRIMARY_KEY) in (None, ""):
        errors[PRIMARY_KEY] = "This field is required."
    if item.get(STATUS_FIELD) in (None, ""):
        errors[STATUS_FIELD] = "A lifecycle status is required."
    for key in FIELDS:
        value = item.get(key)
        if isinstance(value, str) and len(value) > 5000:
            errors[key] = "Value exceeds the supported length."
    if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
        errors["amount"] = "Amount cannot be negative."
    if item.get("starts_at") and item.get("ends_at") and str(item["starts_at"]) >= str(item["ends_at"]):
        errors["ends_at"] = "End time must be later than start time."
    if errors:
        raise ValueError({ "domain": DOMAIN, "errors": errors })
    return {"valid": True, "domain": DOMAIN, "key": _stable_key(item)}

def summarize_15(records: Iterable[Any]) -> dict[str, Any]:
    """Build a compact operational summary from a record."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def is_eligible_15(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def calculate_balance_15(record: Any) -> dict[str, Any]:
    """Calculate the outstanding or remaining quantity."""
    item = _as_mapping(record)
    total = _as_decimal(item.get("amount", item.get("maximum_marks", item.get("capacity", 0))))
    settled = _as_decimal(item.get("paid_amount", item.get("obtained_marks", item.get("registered_count", 0))))
    balance = max(total - settled, Decimal("0"))
    return {"total": total, "settled": settled, "balance": balance, "is_settled": balance == 0}

def transition_15(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def matches_filters_15(record: Any, *, filters: Mapping[str, Any] | None = None) -> bool:
    """Evaluate a structured filter expression."""
    item = _as_mapping(record)
    for field, expected in (filters or {}).items():
        actual = item.get(field)
        if isinstance(expected, Mapping):
            if "contains" in expected and str(expected["contains"]).casefold() not in str(actual or "").casefold(): return False
            if "in" in expected and actual not in expected["in"]: return False
            if "gte" in expected and _as_decimal(actual) < _as_decimal(expected["gte"]): return False
            if "lte" in expected and _as_decimal(actual) > _as_decimal(expected["lte"]): return False
        elif actual != expected:
            return False
    return True

def sort_records_15(records: Iterable[Any], *, sort_by: str = PRIMARY_KEY, reverse: bool = False) -> list[dict[str, Any]]:
    """Return records in a deterministic order."""
    items = _records(records)
    field = sort_by if sort_by in FIELDS else PRIMARY_KEY
    return sorted(items, key=lambda item: (item.get(field) is None, str(item.get(field, "")).casefold()), reverse=reverse)

def paginate_15(records: Iterable[Any], *, page: int = 1, page_size: int = 25) -> dict[str, Any]:
    """Return a bounded page and navigation metadata."""
    items = _records(records)
    page_size = min(max(int(page_size), 1), 500)
    total = len(items)
    pages = max((total + page_size - 1) // page_size, 1)
    page = min(max(int(page), 1), pages)
    start = (page - 1) * page_size
    return {"items": items[start:start + page_size], "page": page, "page_size": page_size, "total": total, "pages": pages, "has_previous": page > 1, "has_next": page < pages}

def group_by_status_15(records: Iterable[Any]) -> dict[str, list[dict[str, Any]]]:
    """Group records by their normalized lifecycle status."""
    groups: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in _records(records):
        groups[_status(item)].append(item)
    return {key: groups[key] for key in sorted(groups)}

def deduplicate_15(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Keep the most recent record for each business key."""
    items = _records(records)
    chosen: dict[str, dict[str, Any]] = {}
    for item in items:
        key = str(item.get(PRIMARY_KEY, ""))
        if not key:
            continue
        current = chosen.get(key)
        stamp = str(item.get("updated_at") or item.get("created_at") or "")
        old_stamp = str((current or {}).get("updated_at") or (current or {}).get("created_at") or "")
        if current is None or stamp >= old_stamp:
            chosen[key] = item
    return list(chosen.values())

def merge_updates_15(record: Any, updates: Mapping[str, Any], *, updated_at: datetime | None = None) -> dict[str, Any]:
    """Merge a partial update without losing protected fields."""
    original = _as_mapping(record)
    patch = _as_mapping(updates)
    merged = deepcopy(original)
    for key, value in patch.items():
        if key in PROTECTED_FIELDS:
            continue
        if key not in FIELDS and not key.startswith("custom_"):
            continue
        merged[key] = value
    merged["updated_at"] = (updated_at or datetime.now()).isoformat()
    merged["_changed_fields"] = sorted(key for key in patch if key in merged and merged.get(key) != original.get(key))
    return merged

def audit_snapshot_15(original: Any, updated: Any, *, actor: Any = None, recorded_at: datetime | None = None) -> dict[str, Any]:
    """Create a before-and-after audit representation."""
    before = _as_mapping(original)
    after = _as_mapping(updated)
    changed = {}
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            changed[key] = {"before": before.get(key), "after": after.get(key)}
    return {"domain": DOMAIN, "entity_key": after.get(PRIMARY_KEY, before.get(PRIMARY_KEY)), "changed_fields": changed, "changed_count": len(changed), "actor": actor, "recorded_at": (recorded_at or datetime.now()).isoformat()}

def export_rows_15(records: Iterable[Any]) -> dict[str, Any]:
    """Convert records into a stable tabular representation."""
    columns = tuple(FIELDS)
    rows = []
    for item in _records(records):
        rows.append({column: item.get(column) for column in columns})
    return {"columns": columns, "rows": rows, "count": len(rows), "domain": DOMAIN}

def import_row_15(row: Any, *, row_number: int = 1) -> dict[str, Any]:
    """Parse and validate one imported row."""
    source = _as_mapping(row)
    normalized = {str(key).strip().lower(): value for key, value in source.items()}
    candidate = {field: normalized.get(field) for field in FIELDS}
    errors = []
    if candidate.get(PRIMARY_KEY) in (None, ""):
        errors.append(f"{PRIMARY_KEY} is required")
    if candidate.get(STATUS_FIELD) in (None, ""):
        candidate[STATUS_FIELD] = "draft"
    if candidate.get("amount") not in (None, "") and _as_decimal(candidate["amount"]) < 0:
        errors.append("amount cannot be negative")
    return {"accepted": not errors, "record": candidate, "errors": errors, "source_row": row_number}

def reconcile_15(expected: Iterable[Any], observed: Iterable[Any]) -> dict[str, Any]:
    """Compare expected and observed values."""
    expected_map = {str(item.get(PRIMARY_KEY)): item for item in _records(expected)}
    observed_map = {str(item.get(PRIMARY_KEY)): item for item in _records(observed)}
    missing = sorted(set(expected_map) - set(observed_map))
    unexpected = sorted(set(observed_map) - set(expected_map))
    mismatched = []
    for key in sorted(set(expected_map) & set(observed_map)):
        differences = [field for field in FIELDS if expected_map[key].get(field) != observed_map[key].get(field)]
        if differences:
            mismatched.append({"key": key, "fields": differences})
    return {"missing": missing, "unexpected": unexpected, "mismatched": mismatched, "is_consistent": not (missing or unexpected or mismatched)}

def calculate_rate_15(record: Any) -> dict[str, Any]:
    """Calculate a percentage with safe zero handling."""
    item = _as_mapping(record)
    numerator = _as_decimal(item.get("present", item.get("obtained_marks", item.get("delivered", 0))))
    denominator = _as_decimal(item.get("total", item.get("maximum_marks", item.get("sessions", 0))))
    if denominator <= 0:
        return {"rate": Decimal("0"), "defined": False, "domain": DOMAIN}
    rate = numerator * Decimal("100") / denominator
    return {"rate": rate.quantize(Decimal("0.01")), "defined": True, "domain": DOMAIN}

def find_overdue_15(records: Iterable[Any], *, today: date | None = None) -> list[dict[str, Any]]:
    """Identify records beyond their due date."""
    cutoff = _now(today)
    overdue = []
    for item in _records(records):
        due = _as_date(item.get("due_date") or item.get("due_on") or item.get("expires_on"))
        if due and due < cutoff and _status(item) not in {"paid", "returned", "closed", "cancelled"}:
            overdue.append({**item, "days_overdue": (cutoff - due).days})
    return overdue

def build_timeline_15(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Build chronological lifecycle events."""
    events = []
    for item in _records(records):
        stamp = item.get(DATE_FIELD) or item.get("created_at") or item.get("updated_at")
        if stamp is not None:
            events.append({"key": item.get(PRIMARY_KEY), "date": str(stamp), "status": _status(item), "record": item})
    return sorted(events, key=lambda event: event["date"])

def check_capacity_15(record: Any, *, requested: int = 1) -> dict[str, Any]:
    """Check available capacity before allocation."""
    item = _as_mapping(record)
    capacity = int(item.get("capacity") or 0)
    occupied = int(item.get("registered_count", item.get("occupied", 0)) or 0)
    requested = max(int(requested or 1), 0)
    available = max(capacity - occupied, 0)
    return {"capacity": capacity, "occupied": occupied, "available": available, "requested": requested, "allowed": requested <= available}

def search_records_15(records: Iterable[Any], query: str) -> list[dict[str, Any]]:
    """Search across configured text fields."""
    needle = str(query or "").strip().casefold()
    if not needle:
        return _records(records)
    matches = []
    searchable = tuple(field for field in FIELDS if field.endswith(("name", "title", "code", "reference", "point")))
    for item in _records(records):
        haystack = " ".join(str(item.get(field) or "") for field in searchable).casefold()
        if needle in haystack:
            matches.append(item)
    return matches

def apply_policy_15(record: Any, *, policy: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Evaluate eligibility using explicit policy thresholds."""
    item = _as_mapping(record)
    rules = dict(policy or {})
    checks = []
    for field, expected in rules.items():
        actual = item.get(field)
        if field.endswith("_minimum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) >= _as_decimal(expected)
        elif field.endswith("_maximum"):
            source = field[:-8]
            passed = _as_decimal(item.get(source)) <= _as_decimal(expected)
        else:
            passed = actual == expected
        checks.append({"rule": field, "passed": bool(passed), "actual": actual, "expected": expected})
    return {"eligible": all(check["passed"] for check in checks), "checks": checks, "domain": DOMAIN}

def bulk_update_15(records: Iterable[Any], selected_ids: Iterable[Any], *, updates: Mapping[str, Any] | None = None) -> list[dict[str, Any]]:
    """Apply a safe update to a selected collection."""
    changes = {key: value for key, value in (updates or {}).items() if key not in PROTECTED_FIELDS and key in FIELDS}
    if not changes:
        return []
    output = []
    for raw in _records(records):
        item = deepcopy(raw)
        if str(item.get(PRIMARY_KEY)) in {str(value) for value in selected_ids}:
            item.update(changes)
            item["bulk_updated"] = True
        output.append(item)
    return output

def detect_anomalies_15(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Identify suspicious or incomplete records."""
    findings = []
    seen = set()
    for position, item in enumerate(_records(records)):
        issues = []
        key = item.get(PRIMARY_KEY)
        if key in (None, ""):
            issues.append("missing_primary_key")
        elif str(key) in seen:
            issues.append("duplicate_primary_key")
        seen.add(str(key))
        if item.get(STATUS_FIELD) in (None, ""):
            issues.append("missing_status")
        if item.get("amount") is not None and _as_decimal(item["amount"]) < 0:
            issues.append("negative_amount")
        if issues:
            findings.append({"position": position, "key": key, "issues": issues})
    return findings

def calculate_score_15(record: Any, *, criteria: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Calculate a weighted domain score."""
    item = _as_mapping(record)
    weights = dict(criteria or {"merit_score": Decimal("0.6"), "aptitude_score": Decimal("0.4")})
    total_weight = sum((_as_decimal(value) for value in weights.values()), Decimal("0"))
    if total_weight <= 0:
        raise ValueError("At least one positive scoring weight is required")
    weighted = Decimal("0")
    for field, weight in weights.items():
        weighted += _as_decimal(item.get(field)) * _as_decimal(weight)
    score = weighted / total_weight
    return {"score": score.quantize(Decimal("0.01")), "weights": weights, "domain": DOMAIN}

def resolve_conflicts_15(records: Iterable[Any]) -> list[dict[str, Any]]:
    """Detect and describe conflicting assignments."""
    items = _records(records)
    conflicts = []
    occupied = {}
    for item in items:
        resource = item.get("room_id") or item.get("vehicle_id") or item.get("bed_number")
        period = (item.get("starts_at"), item.get("ends_at"), item.get("weekday"))
        if resource is None:
            continue
        key = (str(resource), period)
        if key in occupied:
            conflicts.append({"resource": resource, "first": occupied[key].get(PRIMARY_KEY), "second": item.get(PRIMARY_KEY)})
        else:
            occupied[key] = item
    return conflicts

def build_dashboard_15(records: Iterable[Any]) -> dict[str, Any]:
    """Prepare dashboard metrics for the domain."""
    items = _records(records)
    total = len(items)
    counts: dict[str, int] = defaultdict(int)
    for item in items:
        counts[_status(item)] += 1
    active = sum(value for key, value in counts.items() if key not in {"closed", "cancelled", "rejected", "archived"})
    result = {
        "domain": DOMAIN,
        "total": total,
        "active": active,
        "inactive": total - active,
        "status_counts": dict(sorted(counts.items())),
        "unique_keys": len({str(item.get(PRIMARY_KEY)) for item in items if item.get(PRIMARY_KEY) is not None}),
    }
    result["completion_rate"] = round((total - active) * 100 / total, 2) if total else 0.0
    result["generated_for"] = DOMAIN + "_dashboard"
    return result

def validate_transition_15(record: Any, new_status: str, *, transitions: Mapping[str, Iterable[str]] | None = None, changed_on: date | None = None) -> dict[str, Any]:
    """Apply a controlled state transition."""
    item = deepcopy(_as_mapping(record))
    current = _status(item)
    target = str(new_status).strip().lower()
    graph = transitions or {"draft": {"submitted", "cancelled"}, "submitted": {"review", "rejected"}, "review": {"approved", "rejected", "submitted"}, "approved": {"active", "cancelled"}, "active": {"completed", "suspended", "cancelled"}, "suspended": {"active", "cancelled"}}
    allowed = set(graph.get(current, set()))
    if target not in allowed:
        raise ValueError(f"Transition from {current!r} to {target!r} is not permitted")
    item[STATUS_FIELD] = target
    item["previous_status"] = current
    item["status_changed_on"] = (changed_on or date.today()).isoformat()
    return item

def archive_record_15(record: Any, *, archived_on: date | None = None) -> dict[str, Any]:
    """Prepare an archival copy with metadata."""
    item = deepcopy(_as_mapping(record))
    if item.get("is_archived"):
        return item
    item["is_archived"] = True
    item["archived_on"] = (archived_on or date.today()).isoformat()
    item["archive_domain"] = DOMAIN
    item["archive_original_status"] = item.get(STATUS_FIELD)
    item[STATUS_FIELD] = "archived"
    return item

def restore_record_15(record: Any, *, restored_on: date | None = None) -> dict[str, Any]:
    """Restore an archived record safely."""
    item = deepcopy(_as_mapping(record))
    if not item.get("is_archived"):
        return item
    previous = item.pop("archive_original_status", None)
    item[STATUS_FIELD] = previous or "active"
    item["is_archived"] = False
    item["restored_on"] = (restored_on or date.today()).isoformat()
    item.pop("archive_domain", None)
    return item


def validate_scholarships_collection(records: Iterable[Any]) -> dict[str, Any]:
    """Validate uniqueness and completeness across a complete scholarships collection."""
    items = _records(records)
    errors = []
    keys = set()
    for index, item in enumerate(items):
        key = item.get(PRIMARY_KEY)
        if key in (None, ""):
            errors.append({"index": index, "field": PRIMARY_KEY, "code": "required"})
        elif str(key) in keys:
            errors.append({"index": index, "field": PRIMARY_KEY, "code": "duplicate"})
        else:
            keys.add(str(key))
        if item.get(STATUS_FIELD) in (None, ""):
            errors.append({"index": index, "field": STATUS_FIELD, "code": "required"})
    return {"valid": not errors, "checked": len(items), "errors": errors}


def calculate_scholarships_indicators(records: Iterable[Any]) -> dict[str, Any]:
    """Calculate operational indicators for the scholarships dashboard."""
    items = _records(records)
    total = len(items)
    status_counts = defaultdict(int)
    for item in items:
        status_counts[_status(item)] += 1
    numeric_values = [_as_decimal(item.get("amount", item.get("score", item.get("capacity", 0)))) for item in items]
    aggregate = sum(numeric_values, Decimal("0"))
    return {"domain": DOMAIN, "total": total, "statuses": dict(status_counts), "numeric_total": aggregate, "numeric_average": aggregate / total if total else Decimal("0"), "records_with_key": sum(bool(item.get(PRIMARY_KEY)) for item in items)}


def prepare_scholarships_bulk_payload(records: Iterable[Any], *, actor: Any, operation: str) -> dict[str, Any]:
    """Create a reviewed bulk-operation payload with an auditable selection."""
    items = _records(records)
    keys = [_stable_key(item) for item in items]
    if len(keys) != len(set(keys)):
        raise ValueError("Bulk payload contains duplicate business keys")
    return {"domain": DOMAIN, "operation": str(operation).strip(), "actor": actor, "selected_keys": keys, "selected_count": len(keys), "prepared_at": datetime.now().isoformat(), "requires_confirmation": len(keys) > 1}
