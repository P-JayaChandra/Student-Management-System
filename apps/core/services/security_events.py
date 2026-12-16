"""Security event classification and account lockout decision helpers."""
from datetime import datetime, timedelta, timezone

SEVERITY = {"INFO": 1, "LOW": 2, "MEDIUM": 3, "HIGH": 4, "CRITICAL": 5}

def classify_login_event(*, success, recent_failures, unusual_location=False, privileged=False):
    if success and not unusual_location:
        return "INFO"
    if recent_failures >= 10 or (unusual_location and privileged):
        return "HIGH"
    if recent_failures >= 5 or unusual_location:
        return "MEDIUM"
    return "LOW"

def lockout_until(failure_count, now=None, threshold=5, base_minutes=5, maximum_minutes=120):
    if failure_count < threshold:
        return None
    now = now or datetime.now(timezone.utc)
    duration = min(base_minutes * (2 ** (failure_count-threshold)), maximum_minutes)
    return now + timedelta(minutes=duration)

def is_locked(until, now=None):
    if until is None: return False
    now = now or datetime.now(timezone.utc)
    return until > now

def security_event_summary(events):
    result = {level: 0 for level in SEVERITY}
    for event in events:
        level = event.get("severity", "INFO")
        if level in result: result[level] += 1
    return result

def redact_event_payload(payload):
    secret_fields = {"password", "token", "secret", "authorization", "otp"}
    return {key: "[REDACTED]" if key.lower() in secret_fields else value
            for key, value in payload.items()}
