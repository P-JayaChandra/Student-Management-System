"""Notification routing, deduplication keys, and delivery retry decisions."""
from hashlib import sha256
from datetime import timedelta

VALID_CHANNELS = {"IN_APP", "EMAIL", "SMS"}
VALID_PRIORITIES = {"LOW", "NORMAL", "HIGH", "URGENT"}

def notification_key(recipient_id, event_type, object_id):
    raw = f"{recipient_id}:{event_type}:{object_id}"
    return sha256(raw.encode("utf-8")).hexdigest()

def validate_notification(*, title, body, channel, priority="NORMAL"):
    errors = []
    if not title or len(title) > 160: errors.append("INVALID_TITLE")
    if not body: errors.append("EMPTY_BODY")
    if channel not in VALID_CHANNELS: errors.append("UNSUPPORTED_CHANNEL")
    if priority not in VALID_PRIORITIES: errors.append("INVALID_PRIORITY")
    return errors

def retry_delay(attempt, base_seconds=30, maximum_seconds=3600):
    if attempt < 1:
        raise ValueError("Attempt count must be positive.")
    return timedelta(seconds=min(base_seconds * (2 ** (attempt - 1)), maximum_seconds))

def should_retry(*, attempt, maximum_attempts, transient_error):
    return bool(transient_error and attempt < maximum_attempts)

def delivery_summary(records):
    summary = {"queued": 0, "sent": 0, "failed": 0, "skipped": 0}
    for record in records:
        status = record.get("status", "").lower()
        if status in summary:
            summary[status] += 1
    summary["total"] = sum(summary.values())
    return summary
