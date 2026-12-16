"""SQLite backup and restore helpers with guarded local filesystem operations."""
import os
import sqlite3
from pathlib import Path
from django.conf import settings
from django.core.exceptions import ValidationError

def database_path():
    name = settings.DATABASES["default"]["NAME"]
    path = Path(name)
    if not path.is_absolute():
        path = Path(settings.BASE_DIR) / path
    return path.resolve()

def create_sqlite_backup(destination):
    source = database_path()
    target = Path(destination).expanduser().resolve()
    if source == target:
        raise ValidationError("Backup destination must differ from the live database.")
    target.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(source) as src, sqlite3.connect(target) as dst:
        src.backup(dst)
    return target

def validate_sqlite_file(candidate):
    path = Path(candidate).expanduser().resolve()
    if not path.is_file():
        raise ValidationError("Backup file does not exist.")
    try:
        with sqlite3.connect(f"file:{path}?mode=ro", uri=True) as connection:
            result = connection.execute("PRAGMA integrity_check").fetchone()[0]
    except sqlite3.Error as exc:
        raise ValidationError("File is not a readable SQLite database.") from exc
    if result != "ok":
        raise ValidationError(f"SQLite integrity check failed: {result}")
    return path

def restore_sqlite_backup(candidate, *, confirmed=False):
    if not confirmed:
        raise ValidationError("Restore requires explicit administrator confirmation.")
    source = validate_sqlite_file(candidate)
    target = database_path()
    temporary = target.with_suffix(target.suffix + ".restore")
    with sqlite3.connect(source) as src, sqlite3.connect(temporary) as dst:
        src.backup(dst)
    os.replace(temporary, target)
    return target
