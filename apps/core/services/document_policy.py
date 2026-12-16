"""Document metadata validation and expiry monitoring."""
from pathlib import Path
from datetime import date

ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg"}
MAX_DOCUMENT_BYTES = 10 * 1024 * 1024

def validate_document_metadata(filename, size_bytes, content_type):
    suffix = Path(filename).suffix.lower()
    errors = []
    if suffix not in ALLOWED_EXTENSIONS: errors.append("UNSUPPORTED_EXTENSION")
    if size_bytes <= 0 or size_bytes > MAX_DOCUMENT_BYTES: errors.append("INVALID_FILE_SIZE")
    if not content_type or "/" not in content_type: errors.append("INVALID_CONTENT_TYPE")
    return errors

def document_expiry_status(expiry_date, as_of=None, warning_days=30):
    as_of = as_of or date.today()
    if expiry_date is None:
        return "NO_EXPIRY"
    remaining = (expiry_date - as_of).days
    if remaining < 0: return "EXPIRED"
    if remaining <= warning_days: return "EXPIRING"
    return "VALID"

def document_inventory_summary(records):
    summary = {"total": len(records), "valid": 0, "expiring": 0, "expired": 0, "missing": 0}
    for record in records:
        status = record.get("status", "MISSING").lower()
        key = status if status in summary else "missing"
        summary[key] += 1
    return summary

def safe_display_filename(filename):
    name = Path(filename).name
    return "".join(character for character in name if character.isalnum() or character in "._-")[:120]
