# Extended domain service layer

The `apps.core.services.extended` package provides framework-light business
operations for admissions, academics, attendance, assessments, fees, timetable,
library, transport, hostel, placements, faculty, parents, notifications,
documents, inventory, events, grievances and scholarships.

## Design rules

- Functions accept mappings or model-like objects and do not write to the database.
- Database mutations remain the responsibility of transactional application services.
- Protected identifiers and audit fields cannot be overwritten by bulk updates.
- Lifecycle changes require an explicit transition graph.
- Decimal arithmetic is used for amounts and weighted scores.
- Import and reconciliation helpers return structured errors instead of silently
  discarding invalid rows.
- Pagination is bounded to prevent unbounded response payloads.

## Usage

```python
from apps.core.services.extended import get_domain_operations

attendance = get_domain_operations("attendance")
summary = attendance.summarize_1(records)
```

The package is intentionally independent of Django ORM writes so it can be
used by HTTP views, background jobs, management commands and import pipelines.
