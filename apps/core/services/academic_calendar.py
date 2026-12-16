"""Academic calendar rules, term windows, and date-based eligibility."""
from datetime import date, timedelta
from dataclasses import dataclass
from django.core.exceptions import ValidationError

@dataclass(frozen=True)
class CalendarWindow:
    name: str
    starts_on: date
    ends_on: date
    category: str = "ACADEMIC"

    def __post_init__(self):
        if self.starts_on > self.ends_on:
            raise ValueError("Calendar window start must not be after its end.")

    def contains(self, value):
        return self.starts_on <= value <= self.ends_on

    @property
    def duration_days(self):
        return (self.ends_on - self.starts_on).days + 1

def validate_academic_year(starts_on, ends_on):
    if not isinstance(starts_on, date) or not isinstance(ends_on, date):
        raise ValidationError("Academic year boundaries must be dates.")
    if starts_on >= ends_on:
        raise ValidationError("Academic year must span more than one day.")
    if (ends_on - starts_on).days > 400:
        raise ValidationError("Academic year duration is unusually long.")
    return True

def find_overlapping_windows(windows):
    ordered = sorted(windows, key=lambda item: item.starts_on)
    overlaps = []
    for previous, current in zip(ordered, ordered[1:]):
        if current.starts_on <= previous.ends_on:
            overlaps.append((previous, current))
    return overlaps

def academic_week(value, week_start=0):
    offset = (value.weekday() - week_start) % 7
    start = value - timedelta(days=offset)
    return start, start + timedelta(days=6)

def is_instruction_day(value, holidays=(), working_weekdays=range(6)):
    return value.weekday() in working_weekdays and value not in set(holidays)

def count_instruction_days(start, end, holidays=(), working_weekdays=range(6)):
    if start > end:
        raise ValueError("Start date must not be after end date.")
    holiday_set = set(holidays)
    count, cursor = 0, start
    while cursor <= end:
        count += int(is_instruction_day(cursor, holiday_set, working_weekdays))
        cursor += timedelta(days=1)
    return count

def next_instruction_day(value, holidays=(), working_weekdays=range(6)):
    cursor = value
    while not is_instruction_day(cursor, holidays, working_weekdays):
        cursor += timedelta(days=1)
    return cursor

def validate_event_windows(events):
    errors = []
    for index, event in enumerate(events):
        if event.starts_on > event.ends_on:
            errors.append({"index": index, "code": "INVALID_RANGE"})
        if not event.name.strip():
            errors.append({"index": index, "code": "EMPTY_NAME"})
    return errors
