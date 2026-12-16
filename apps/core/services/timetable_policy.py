"""Timetable slot allocation, clash detection, and workload calculations."""
from dataclasses import dataclass
from datetime import time
from django.core.exceptions import ValidationError

@dataclass(frozen=True)
class Period:
    weekday: int
    start: time
    end: time
    room: str
    faculty: str
    group: str

    def overlaps(self, other):
        return self.weekday == other.weekday and self.start < other.end and self.end > other.start

def validate_period(period):
    errors = []
    if period.weekday not in range(6): errors.append("INVALID_WEEKDAY")
    if period.start >= period.end: errors.append("INVALID_TIME_RANGE")
    if not period.room: errors.append("MISSING_ROOM")
    if not period.faculty: errors.append("MISSING_FACULTY")
    if not period.group: errors.append("MISSING_STUDENT_GROUP")
    return errors

def detect_clashes(periods):
    clashes = []
    for left_index, left in enumerate(periods):
        for right_index in range(left_index + 1, len(periods)):
            right = periods[right_index]
            if not left.overlaps(right):
                continue
            reasons = []
            if left.room == right.room: reasons.append("ROOM")
            if left.faculty == right.faculty: reasons.append("FACULTY")
            if left.group == right.group: reasons.append("STUDENT_GROUP")
            if reasons:
                clashes.append({"left": left_index, "right": right_index, "reasons": reasons})
    return clashes

def faculty_period_load(periods):
    totals = {}
    for period in periods:
        totals[period.faculty] = totals.get(period.faculty, 0) + 1
    return totals

def validate_load_limits(loads, maximum):
    return {faculty: count for faculty, count in loads.items() if count > maximum}

def free_periods(periods, weekday, day_start, day_end):
    occupied = sorted((p.start, p.end) for p in periods if p.weekday == weekday)
    free, cursor = [], day_start
    for start, end in occupied:
        if start > cursor: free.append((cursor, start))
        cursor = max(cursor, end)
    if cursor < day_end: free.append((cursor, day_end))
    return free
