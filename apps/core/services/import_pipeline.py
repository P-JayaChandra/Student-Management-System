"""Safe staged import helpers for CSV/XLSX-derived dictionaries."""
from dataclasses import dataclass, field
from collections import defaultdict
from django.core.exceptions import ValidationError

@dataclass
class ImportIssue:
    row_number: int
    field: str
    message: str
    code: str = "INVALID_VALUE"

@dataclass
class ImportBatch:
    accepted: list = field(default_factory=list)
    rejected: list = field(default_factory=list)
    issues: list = field(default_factory=list)

    @property
    def success_rate(self):
        total = len(self.accepted) + len(self.rejected)
        return round(len(self.accepted) * 100 / total, 2) if total else 0

def map_columns(row, mapping):
    return {target: row.get(source) for source, target in mapping.items()}

def validate_rows(rows, validator):
    batch = ImportBatch()
    for number, row in enumerate(rows, 1):
        try:
            normalized = validator(row)
            batch.accepted.append(normalized)
        except ValidationError as exc:
            batch.rejected.append(row)
            message_dict = getattr(exc, "message_dict", None)
            if message_dict:
                for field_name, messages in message_dict.items():
                    for message in messages:
                        batch.issues.append(ImportIssue(number, field_name, str(message)))
            else:
                for message in exc.messages:
                    batch.issues.append(ImportIssue(number, "__all__", str(message)))
    return batch

def group_issues_by_field(issues):
    grouped = defaultdict(list)
    for issue in issues:
        grouped[issue.field].append(issue)
    return dict(grouped)

def build_preview(batch, limit=20):
    return {"accepted_count": len(batch.accepted), "rejected_count": len(batch.rejected),
            "success_rate": batch.success_rate, "sample_accepted": batch.accepted[:limit],
            "sample_rejected": batch.rejected[:limit],
            "issues": [issue.__dict__ for issue in batch.issues[:limit]]}

def require_clean_batch(batch, maximum_rejection_rate=0):
    total = len(batch.accepted) + len(batch.rejected)
    rejection_rate = 100 * len(batch.rejected) / total if total else 0
    if rejection_rate > maximum_rejection_rate:
        raise ValidationError(f"Import rejected {rejection_rate:.2f}% of rows.")
    return True
