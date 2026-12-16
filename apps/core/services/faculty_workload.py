"""Faculty workload balancing and teaching allocation calculations."""
from collections import defaultdict
from django.core.exceptions import ValidationError

def workload_by_faculty(assignments):
    totals = defaultdict(int)
    subjects = defaultdict(set)
    for item in assignments:
        faculty = item["faculty_id"]
        periods = int(item.get("weekly_periods", 0))
        if periods < 0:
            raise ValidationError("Weekly periods cannot be negative.")
        totals[faculty] += periods
        subjects[faculty].add(item["subject_id"])
    return {faculty: {"weekly_periods": periods, "subject_count": len(subjects[faculty])}
            for faculty, periods in totals.items()}

def overloaded_faculty(workloads, maximum_periods):
    return {faculty: values for faculty, values in workloads.items()
            if values["weekly_periods"] > maximum_periods}

def allocation_capacity(workloads, maximum_periods):
    return {faculty: max(maximum_periods-values["weekly_periods"], 0)
            for faculty, values in workloads.items()}

def suggest_faculty(subject_requirements, workloads, maximum_periods):
    candidates = []
    for requirement in subject_requirements:
        eligible = []
        for faculty, values in workloads.items():
            remaining = maximum_periods - values["weekly_periods"]
            if remaining >= requirement["weekly_periods"]:
                eligible.append((remaining, faculty))
        eligible.sort(reverse=True)
        candidates.append({"subject_id": requirement["subject_id"],
                           "faculty_candidates": [faculty for _, faculty in eligible]})
    return candidates
