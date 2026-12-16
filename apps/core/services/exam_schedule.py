"""Exam calendar checks, seating capacity estimates, and timetable grouping."""
from collections import defaultdict
from datetime import date
from django.core.exceptions import ValidationError

def validate_exam_date(exam_date, semester_start, semester_end, holidays=()):
    if not semester_start <= exam_date <= semester_end:
        raise ValidationError("Exam date must fall within the semester.")
    if exam_date in set(holidays):
        raise ValidationError("Exam cannot be scheduled on an institutional holiday.")
    return True

def detect_student_exam_clashes(exams):
    by_student_date = defaultdict(list)
    for exam in exams:
        for student_id in exam.get("student_ids", ()):
            by_student_date[(student_id, exam["date"])].append(exam["id"])
    return [{"student_id": student, "date": exam_date, "exams": ids}
            for (student, exam_date), ids in by_student_date.items() if len(ids) > 1]

def estimate_rooms(candidate_count, room_capacities):
    if candidate_count < 0:
        raise ValidationError("Candidate count cannot be negative.")
    rooms, remaining = [], candidate_count
    for room, capacity in sorted(room_capacities, key=lambda item: item[1], reverse=True):
        if capacity <= 0:
            continue
        if remaining <= 0:
            break
        rooms.append({"room": room, "capacity_used": min(capacity, remaining)})
        remaining -= min(capacity, remaining)
    return {"rooms": rooms, "unseated": remaining}

def group_exams_by_date(exams):
    grouped = defaultdict(list)
    for exam in exams:
        grouped[exam["date"]].append(exam)
    return {key: sorted(value, key=lambda item: item.get("start_time"))
            for key, value in sorted(grouped.items())}
