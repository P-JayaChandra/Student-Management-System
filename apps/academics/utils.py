"""Helper utilities for academic grade and attendance evaluations."""
from __future__ import annotations

GRADE_POINTS: dict[str, int] = {
    "O": 10,
    "A+": 9,
    "A": 8,
    "B": 7,
    "C": 6,
    "F": 0,
}


def grade_to_point(grade: str) -> int:
    """Convert a letter grade to its 10-point scale value."""
    return GRADE_POINTS.get(grade.strip().upper(), 0)


def meets_attendance_threshold(percentage: float, minimum: float = 75.0) -> bool:
    """Return True if attendance percentage satisfies the minimum threshold."""
    return float(percentage) >= float(minimum)
