"""Backup retention, verification metadata, and restore preconditions."""
from datetime import datetime, timezone
from pathlib import Path
from django.core.exceptions import ValidationError

def backup_metadata(path, created_by, checksum, database_version):
    file_path = Path(path)
    if not file_path.is_file():
        raise ValidationError("Backup file is missing.")
    if not checksum or len(checksum) != 64:
        raise ValidationError("A SHA-256 checksum is required.")
    return {"path": str(file_path.resolve()), "size_bytes": file_path.stat().st_size,
            "created_by": str(created_by), "checksum": checksum.lower(),
            "database_version": database_version,
            "created_at": datetime.now(timezone.utc).isoformat()}

def select_retained_backups(backups, keep_daily=7, keep_weekly=4, keep_monthly=6):
    ordered = sorted(backups, key=lambda item: item["created_at"], reverse=True)
    retained, seen_days, seen_weeks, seen_months = [], set(), set(), set()
    for item in ordered:
        stamp = item["created_at"]
        day_key = stamp.date()
        week_key = (stamp.isocalendar().year, stamp.isocalendar().week)
        month_key = (stamp.year, stamp.month)
        keep = False
        if day_key not in seen_days and len(seen_days) < keep_daily:
            seen_days.add(day_key); keep = True
        elif week_key not in seen_weeks and len(seen_weeks) < keep_weekly:
            seen_weeks.add(week_key); keep = True
        elif month_key not in seen_months and len(seen_months) < keep_monthly:
            seen_months.add(month_key); keep = True
        if keep: retained.append(item)
    return retained

def restore_preconditions(*, verified, requester_role, maintenance_mode, active_users):
    failures = []
    if not verified: failures.append("BACKUP_NOT_VERIFIED")
    if requester_role != "SUPERADMIN": failures.append("SUPERADMIN_REQUIRED")
    if not maintenance_mode: failures.append("MAINTENANCE_MODE_REQUIRED")
    if active_users: failures.append("ACTIVE_USERS_PRESENT")
    return {"allowed": not failures, "failures": failures}
