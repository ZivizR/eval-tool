from decimal import Decimal
from decimal import ROUND_HALF_UP

from app.models import Assessment, Criterion, Score


def sorted_bands(criterion: Criterion):
    return sorted(criterion.bands, key=lambda band: band.max_points, reverse=True)


def matching_band(criterion: Criterion, points: int):
    if isinstance(points, Decimal):
        points = points.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    for band in sorted_bands(criterion):
        if band.min_points <= points <= band.max_points:
            return band
    return None


def score_map(assessment: Assessment) -> dict[int, Score]:
    return {score.criterion_id: score for score in assessment.scores}


def totals(assessment: Assessment) -> dict:
    awarded = sum((score.points for score in assessment.scores), Decimal("0"))
    maximum = sum(criterion.max_points for criterion in assessment.rubric.criteria)
    percent = round(100 * float(awarded) / maximum, 1) if maximum else 0
    return {"awarded": awarded, "maximum": maximum, "percent": percent}


def rubric_max(rubric) -> int:
    return sum(criterion.max_points for criterion in rubric.criteria)
