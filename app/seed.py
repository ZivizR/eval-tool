from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.auth import hash_password
from app.models import (
    Assessment,
    Band,
    Criterion,
    Rubric,
    RubricWorkType,
    Score,
    Student,
    Submission,
    User,
)
from app.rubric_gen import academic_band_overrides, build_bands
from app.seed_data import DEMO_SCORES, RUBRICS, RUBRIC_WORK_TYPES

DEMO_PASSWORD = "demo"


def save_rubric(db: Session, spec: dict, source: str) -> Rubric:
    rubric = Rubric(name=spec["name"], description=spec.get("description", ""), source=source)
    for index, item in enumerate(spec["criteria"]):
        focus = item.get("description", "")
        overrides = item.get("bands")
        if spec.get("band_style") == "academic":
            overrides = academic_band_overrides(item["title"], focus)
        criterion = Criterion(
            title=item["title"],
            category=item.get("category", "Report"),
            description=focus,
            max_points=item["max_points"],
            position=item.get("position", index),
        )
        for band in build_bands(item["title"], item["max_points"], focus, overrides):
            criterion.bands.append(Band(**band))
        rubric.criteria.append(criterion)
    db.add(rubric)
    return rubric


def seed_if_empty(db: Session) -> None:
    tutor = db.scalar(select(User).order_by(User.id).limit(1))
    create_demo_assessment = tutor is None
    if tutor is None:
        tutor = User(
            username="tutor",
            password_hash=hash_password(DEMO_PASSWORD),
            display_name="Demo tutor",
        )
        db.add(tutor)
        db.flush()

    for spec in RUBRICS:
        existing = db.scalar(
            select(Rubric)
            .where(Rubric.name == spec["name"])
            .options(selectinload(Rubric.criteria).selectinload(Criterion.bands))
        )
        if existing is None:
            existing = save_rubric(db, spec, "seed")
        elif spec.get("band_style") == "academic" and existing.source == "seed":
            criteria_by_title = {item["title"]: item for item in spec["criteria"]}
            for criterion in existing.criteria:
                details = academic_band_overrides(
                    criterion.title,
                    criteria_by_title[criterion.title].get("description", ""),
                )
                for band in criterion.bands:
                    band.description = details[band.label]
        if existing is not None and existing.source == "seed":
            existing_work_types = {item.work_type for item in existing.work_types}
            for work_type in RUBRIC_WORK_TYPES.get(spec["name"], []):
                if work_type not in existing_work_types:
                    existing.work_types.append(RubricWorkType(work_type=work_type))
    db.flush()

    if not create_demo_assessment:
        db.commit()
        return

    student = Student(
        name="Alex Example",
        matriculation_number="7654321",
        email="alex.example@example.edu",
        program="B.Sc. Computer Science",
    )
    db.add(student)
    db.flush()

    submission = Submission(
        student=student,
        title="Evaluation Tool project",
        course="Educational Technologies",
        notes="Seminar Report",
    )
    db.add(submission)
    db.flush()

    rubric = db.scalar(select(Rubric).where(Rubric.name == RUBRICS[0]["name"]))
    assessment = Assessment(
        submission=submission,
        rubric=rubric,
        grader=tutor,
        overall_comment=(
            "The project meets its main objectives and demonstrates a working evaluation "
            "flow. The database design and future testing scope could be explained in more detail."
        ),
    )
    for criterion in rubric.criteria:
        points, comment = DEMO_SCORES[criterion.title]
        assessment.scores.append(
            Score(criterion=criterion, points=Decimal(str(points)), comment=comment)
        )
    db.add(assessment)
    db.commit()
