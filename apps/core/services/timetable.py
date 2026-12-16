"""Timetable conflict checks and deterministic slot allocation helpers."""
from dataclasses import dataclass
from datetime import time
from django.core.exceptions import ValidationError
from apps.operations.models import TimetableEntry

@dataclass(frozen=True)
class Slot:
    day: int
    starts_at: time
    ends_at: time
    classroom_id: int
    semester_id: int
    faculty_id: int | None

def overlaps(a_start, a_end, b_start, b_end):
    return a_start < b_end and a_end > b_start

def validate_slot(slot):
    if slot.starts_at >= slot.ends_at:
        raise ValidationError("A timetable slot must end after it starts.")
    if slot.day not in range(6):
        raise ValidationError("Invalid weekday.")
    conflicts = TimetableEntry.objects.filter(day=slot.day,
        starts_at__lt=slot.ends_at, ends_at__gt=slot.starts_at)
    for item in conflicts:
        same_room = item.classroom_id == slot.classroom_id
        same_semester = item.semester_id == slot.semester_id
        same_faculty = slot.faculty_id and item.subject.faculty_id == slot.faculty_id
        if same_room or same_semester or same_faculty:
            return False
    return True

def find_available_rooms(*, day, starts_at, ends_at, classrooms):
    busy = TimetableEntry.objects.filter(day=day, starts_at__lt=ends_at,
                                         ends_at__gt=starts_at).values_list("classroom_id", flat=True)
    busy_ids = set(busy)
    return [room for room in classrooms if room.pk not in busy_ids]

def validate_weekly_load(entries, maximum_periods=24):
    loads = {}
    for entry in entries:
        faculty_id = entry.subject.faculty_id
        if faculty_id:
            loads[faculty_id] = loads.get(faculty_id, 0) + 1
    return {faculty: count for faculty, count in loads.items() if count > maximum_periods}
