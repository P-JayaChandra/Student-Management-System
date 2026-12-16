"""Student progress snapshots and academic intervention indicators."""
from statistics import mean
from django.core.exceptions import ValidationError

def normalized_score(score, maximum):
    if maximum <= 0 or score < 0 or score > maximum:
        raise ValidationError("Score must be between zero and maximum.")
    return round(score * 100 / maximum, 2)

def progress_trend(period_scores):
    values = [float(value) for value in period_scores]
    if len(values) < 2:
        return {"direction": "INSUFFICIENT_DATA", "change": 0.0}
    change = round(values[-1] - values[0], 2)
    direction = "IMPROVING" if change > 0 else "DECLINING" if change < 0 else "STABLE"
    return {"direction": direction, "change": change, "average": round(mean(values), 2)}

def intervention_flags(*, attendance, assessment_average, assignment_rate):
    flags = []
    if attendance < 75: flags.append("ATTENDANCE_SUPPORT")
    if assessment_average < 40: flags.append("ACADEMIC_SUPPORT")
    if assignment_rate < 60: flags.append("ASSIGNMENT_FOLLOW_UP")
    return flags

def build_progress_snapshot(student_id, attendance_rows, assessment_rows, assignment_rows):
    total_sessions = len(attendance_rows)
    present = sum(bool(row["present"]) for row in attendance_rows)
    attendance_rate = round(present * 100 / total_sessions, 2) if total_sessions else 0
    scores = [normalized_score(row["score"], row["maximum"]) for row in assessment_rows]
    completion = (sum(bool(row["submitted"]) for row in assignment_rows) * 100 / len(assignment_rows)
                  if assignment_rows else 0)
    average = round(mean(scores), 2) if scores else 0
    return {"student_id": student_id, "attendance": attendance_rate,
            "assessment_average": average, "assignment_completion": round(completion, 2),
            "intervention_flags": intervention_flags(attendance=attendance_rate,
                assessment_average=average, assignment_rate=completion)}
