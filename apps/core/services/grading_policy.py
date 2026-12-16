"""Configurable grade bands, moderation, and academic progression policies."""
from dataclasses import dataclass
from decimal import Decimal, ROUND_HALF_UP
from django.core.exceptions import ValidationError

@dataclass(frozen=True)
class GradeBand:
    minimum: Decimal
    letter: str
    points: Decimal
    passed: bool = True

DEFAULT_BANDS = (
    GradeBand(Decimal("90"), "O", Decimal("10")),
    GradeBand(Decimal("80"), "A+", Decimal("9")),
    GradeBand(Decimal("70"), "A", Decimal("8")),
    GradeBand(Decimal("60"), "B+", Decimal("7")),
    GradeBand(Decimal("50"), "B", Decimal("6")),
    GradeBand(Decimal("40"), "C", Decimal("5")),
    GradeBand(Decimal("0"), "F", Decimal("0"), False),
)

def validate_grade_bands(bands):
    if not bands:
        raise ValidationError("At least one grade band is required.")
    ordered = sorted(bands, key=lambda band: band.minimum, reverse=True)
    if ordered[-1].minimum != 0:
        raise ValidationError("Grade bands must include a zero threshold.")
    if any(not 0 <= band.minimum <= 100 for band in ordered):
        raise ValidationError("Grade thresholds must be percentages.")
    if len({band.letter for band in ordered}) != len(ordered):
        raise ValidationError("Grade labels must be unique.")
    return ordered

def grade_for_score(score, maximum=100, bands=DEFAULT_BANDS):
    score, maximum = Decimal(str(score)), Decimal(str(maximum))
    if maximum <= 0 or score < 0 or score > maximum:
        raise ValidationError("Score must be within the maximum marks.")
    percentage = score * 100 / maximum
    for band in validate_grade_bands(bands):
        if percentage >= band.minimum:
            return {"percentage": percentage.quantize(Decimal("0.01")),
                    "letter": band.letter, "points": band.points, "passed": band.passed}
    raise ValidationError("No grade band matched this score.")

def weighted_gpa(results):
    weighted = Decimal("0")
    credits = Decimal("0")
    for result in results:
        credit = Decimal(str(result["credits"]))
        if credit <= 0:
            raise ValidationError("Subject credits must be positive.")
        weighted += Decimal(str(result["points"])) * credit
        credits += credit
    return (weighted / credits).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP) if credits else Decimal("0")

def moderation_adjustment(score, adjustment, maximum):
    result = Decimal(str(score)) + Decimal(str(adjustment))
    return min(max(result, Decimal("0")), Decimal(str(maximum)))

def progression_decision(*, earned_credits, required_credits, failed_subjects, max_failures=0):
    if earned_credits < 0 or required_credits < 0:
        raise ValidationError("Credit values cannot be negative.")
    eligible = earned_credits >= required_credits and failed_subjects <= max_failures
    return {"eligible": eligible, "missing_credits": max(required_credits-earned_credits, 0),
            "excess_failures": max(failed_subjects-max_failures, 0)}
