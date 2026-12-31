"""Local rubric generator.

The seminar asks for a demonstration of structured, report-specific rubrics.
This module builds those bands on the same scale as the sample introduction
criterion (10–9, 8–7, 6–5, 4–3, 0–2). It does not call an external model,
so the application runs without an API key.
"""

from decimal import Decimal

LABELS = ["Excellent", "Good", "Satisfactory", "Weak", "Poor"]


class RubricInputError(ValueError):
    pass


def point_bands(max_points: int) -> list[tuple[Decimal, Decimal]]:
    """Return half-point bands that cover the criterion's full scoring scale."""
    if max_points < 1:
        raise RubricInputError("Maximum points must be at least 1.")
    count = max_points + 1
    if count < 5:
        integer_bands = [(value, value) for value in range(max_points, -1, -1)]
    else:
        width = count // 5
        remainder = count % 5
        widths = [width] * 5
        widths[-1] += remainder
        integer_bands = []
        high = max_points
        for size in widths:
            low = high - size + 1
            integer_bands.append((low, high))
            high = low - 1

    return [
        (
            Decimal(low),
            Decimal(high)
            if high == max_points
            else Decimal(high) + Decimal("0.5"),
        )
        for low, high in integer_bands
    ]


def labels_for(count: int) -> list[str]:
    if count <= 0:
        return []
    if count == 1:
        return ["Score"]
    if count == len(LABELS):
        return list(LABELS)
    indexes = [round(i * (len(LABELS) - 1) / (count - 1)) for i in range(count)]
    return [LABELS[index] for index in indexes]


def band_text(title: str, label: str, focus: str) -> str:
    focus = focus.strip() or "The submission should address this criterion directly."
    patterns = {
        "Excellent": (
            f"{title} is engaging, clear, and well-developed. {focus}"
        ),
        "Good": (
            f"{title} is clear and informative, with relevant context. {focus}"
        ),
        "Satisfactory": (
            f"{title} identifies the topic, but the context is basic or unclear. {focus}"
        ),
        "Weak": (
            f"{title} is unclear or weak. The topic is mentioned but lacks development. {focus}"
        ),
        "Poor": (
            f"{title} is very poor or unrelated. There is minimal content and no clear treatment. {focus}"
        ),
        "Score": f"{title} is scored against the stated expectation. {focus}",
    }
    return patterns.get(label, f"{title} ({label}). {focus}")


def academic_band_overrides(title: str, focus: str) -> dict[str, str]:
    focus = focus.strip()
    return {
        "Excellent": f"{title} is addressed comprehensively and accurately. {focus}",
        "Good": f"{title} is addressed well, with only minor gaps. {focus}",
        "Satisfactory": f"{title} is addressed at a basic level, but notable gaps remain. {focus}",
        "Weak": f"{title} is only partly addressed and has substantial weaknesses. {focus}",
        "Poor": f"{title} is missing, seriously flawed, or unsupported. {focus}",
    }


def build_bands(title: str, max_points: int, focus: str, overrides: dict | None = None) -> list[dict]:
    ranges = point_bands(max_points)
    labels = labels_for(len(ranges))
    overrides = overrides or {}
    bands = []
    for label, (low, high) in zip(labels, ranges):
        bands.append(
            {
                "label": label,
                "min_points": low,
                "max_points": high,
                "description": overrides.get(label) or band_text(title, label, focus),
            }
        )
    return bands


def parse_criteria_lines(text: str) -> list[tuple[str, int]]:
    rows = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if "|" in line:
            title, points = line.rsplit("|", 1)
            title = title.strip()
            try:
                value = int(points.strip())
            except ValueError as exc:
                raise RubricInputError(f"Points must be a whole number: {line}") from exc
        else:
            title = line
            value = 10
        if not title:
            raise RubricInputError("Every criterion needs a name.")
        if value < 1 or value > 100:
            raise RubricInputError(f"Points for “{title}” must be between 1 and 100.")
        rows.append((title, value))
    if not rows:
        raise RubricInputError("Add at least one criterion, one per line.")
    return rows


def generate_rubric(name: str, context: str, lines: str) -> dict:
    name = name.strip()
    context = context.strip()
    if not name:
        raise RubricInputError("The rubric needs a name.")
    if not context:
        raise RubricInputError("Describe the report or assignment this rubric is for.")
    criteria = []
    for index, (title, points) in enumerate(parse_criteria_lines(lines)):
        criteria.append(
            {
                "title": title,
                "description": context,
                "max_points": points,
                "position": index,
                "bands": build_bands(title, points, context),
            }
        )
    return {
        "name": name,
        "description": context,
        "source": "generated",
        "criteria": criteria,
    }
