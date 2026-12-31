from dataclasses import dataclass
from decimal import Decimal
from decimal import ROUND_HALF_UP

from app.models import Assessment, Band, Criterion, Score
from app.rubric_gen import build_bands, point_bands


def sorted_bands(criterion: Criterion):
    return sorted(criterion.bands, key=lambda band: band.max_points, reverse=True)


@dataclass(frozen=True)
class BandGuidance:
    label: str
    description: str


def matching_band(criterion: Criterion, points: Decimal | int):
    for band in sorted_bands(criterion):
        if band.min_points <= points <= band.max_points:
            return band
    return None


def matching_legacy_band(criterion: Criterion, points: Decimal):
    rounded_points = points.quantize(Decimal("1"), rounding=ROUND_HALF_UP)
    for band in sorted_bands(criterion):
        if band.min_points <= rounded_points <= band.max_points:
            return band
    return None


def score_guidance(criterion: Criterion, score: Score | None) -> BandGuidance | None:
    if score is None:
        return None
    if score.guidance_label is not None:
        return BandGuidance(
            label=score.guidance_label,
            description=score.guidance_description or "",
        )
    band = matching_band(criterion, score.points)
    if band is None:
        return None
    return BandGuidance(label=band.label, description=band.description)


def update_band_ranges(criterion: Criterion) -> None:
    ranges = point_bands(criterion.max_points)
    bands = sorted_bands(criterion)
    if len(bands) != len(ranges):
        descriptions = {band.label: band.description for band in bands}
        generated = build_bands(
            criterion.title,
            criterion.max_points,
            criterion.description,
        )
        for item in generated:
            item["description"] = descriptions.get(item["label"], item["description"])
        criterion.bands = [Band(**item) for item in generated]
        return
    for band, (minimum, maximum) in zip(bands, ranges):
        band.min_points = minimum
        band.max_points = maximum


def score_map(assessment: Assessment) -> dict[int, Score]:
    return {score.criterion_id: score for score in assessment.scores}


def totals(assessment: Assessment) -> dict:
    awarded = sum((score.points for score in assessment.scores), Decimal("0"))
    maximum = sum(criterion.max_points for criterion in assessment.rubric.criteria)
    percent = round(100 * float(awarded) / maximum, 1) if maximum else 0
    return {"awarded": awarded, "maximum": maximum, "percent": percent}


def rubric_max(rubric) -> int:
    return sum(criterion.max_points for criterion in rubric.criteria)
