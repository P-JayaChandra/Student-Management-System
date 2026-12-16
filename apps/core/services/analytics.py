"""Deterministic institutional analytics built from local database records."""
from collections import Counter, defaultdict
from statistics import mean
from apps.academics.models import Student, Attendance, Mark

def department_enrollment():
    return {row["department__name"]: row["count"] for row in
            Student.objects.filter(active=True).values("department__name").annotate(count=Count("id"))}

def attendance_distribution(queryset=None):
    queryset = queryset if queryset is not None else Attendance.objects.all()
    counts = Counter()
    for row in queryset.values("present"):
        counts["present" if row["present"] else "absent"] += 1
    total = sum(counts.values())
    return {"present": counts["present"], "absent": counts["absent"], "total": total,
            "present_rate": round(counts["present"] * 100 / total, 2) if total else 0}

def subject_average_marks():
    buckets = defaultdict(list)
    rows = Mark.objects.select_related("examination")
    for mark in rows:
        maximum = mark.examination.max_marks
        buckets[mark.examination.subject_id].append(float(mark.score) * 100 / maximum)
    return {subject: round(mean(values), 2) for subject, values in buckets.items() if values}

def grade_distribution():
    counts = Counter()
    for mark in Mark.objects.select_related("examination"):
        counts[mark.grade()] += 1
    return dict(sorted(counts.items()))
