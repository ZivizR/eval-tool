import secrets
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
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
from app.reports import assessment_pdf
from app.rubric_gen import build_bands
from app.seed_data import SUBMISSION_TYPES
from app.services import matching_band, rubric_max, score_guidance, score_map, sorted_bands, totals

PACKAGE = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(PACKAGE / "templates"))
router = APIRouter()


def csrf_token(request: Request) -> str:
    token = request.session.get("csrf")
    if not token:
        token = secrets.token_urlsafe(32)
        request.session["csrf"] = token
    return token


def verify_csrf(request: Request, submitted: str) -> None:
    expected = request.session.get("csrf", "")
    if not submitted or not secrets.compare_digest(expected, submitted):
        raise HTTPException(status_code=400, detail="This form expired. Reload the page and try again.")


def render(request: Request, name: str, status_code: int = 200, **context) -> HTMLResponse:
    context["request"] = request
    context["csrf"] = csrf_token(request)
    return templates.TemplateResponse(
        request=request,
        name=name,
        context=context,
        status_code=status_code,
    )


def rubric_query():
    return select(Rubric).options(
        selectinload(Rubric.criteria).selectinload(Criterion.bands),
        selectinload(Rubric.work_types),
    )


def get_rubric(db: Session, rubric_id: int | None = None) -> Rubric:
    statement = rubric_query()
    if rubric_id is not None:
        statement = statement.where(Rubric.id == rubric_id)
    else:
        statement = (
            statement.where(
                Rubric.work_types.any(
                    RubricWorkType.work_type == "Seminar report"
                )
            )
            .order_by(Rubric.id.desc())
        )
    rubric = db.scalar(statement)
    if rubric is None:
        if rubric_id is not None:
            raise HTTPException(status_code=404, detail="Assessment rubric not found.")
        raise HTTPException(status_code=503, detail="The seminar evaluation rubric is not initialized.")
    return rubric


def rubric_work_type_names(rubric: Rubric) -> list[str]:
    return [item.work_type for item in rubric.work_types]


def rubric_supports_work_type(rubric: Rubric, work_type: str) -> bool:
    return work_type in rubric_work_type_names(rubric)


def default_work_type(rubric: Rubric) -> str:
    work_types = rubric_work_type_names(rubric)
    if not work_types:
        raise HTTPException(status_code=400, detail="This rubric has no supported submission type.")
    return next((item for item in SUBMISSION_TYPES if item in work_types), work_types[0])


def selection_context(
    db: Session,
    rubric: Rubric,
    draft: dict[str, str],
    error: str | None = None,
) -> dict:
    rubrics = db.scalars(rubric_query().order_by(Rubric.name)).all()
    profiles = [
        {
            "rubric": item,
            "work_types": rubric_work_type_names(item),
        }
        for item in rubrics
    ]
    available_submission_types = [
        work_type
        for work_type in SUBMISSION_TYPES
        if any(work_type in profile["work_types"] for profile in profiles)
    ]
    return {
        "rubric": rubric,
        "profiles": profiles,
        "submission_types": available_submission_types,
        "draft": draft,
        "error": error,
    }


def evaluation_context(
    rubric: Rubric,
    submission: dict[str, str],
    score_draft: dict[str, str],
    error: str | None = None,
    assessment_id: int | None = None,
) -> dict:
    return {
        "rubric": rubric,
        "groups": grouped_criteria(rubric),
        "maximum": rubric_max(rubric),
        "sorted_bands": sorted_bands,
        "submission": submission,
        "score_draft": score_draft,
        "error": error,
        "assessment_id": assessment_id,
    }


def score_draft_fields(draft: dict[str, str]) -> dict[str, str]:
    return {
        key: value
        for key, value in draft.items()
        if key == "conclusion"
        or key.startswith("score_")
        or key.startswith("teacher_comment_")
        or key.startswith("guidance_label_")
    }


def validate_submission_details(draft: dict[str, str], rubric: Rubric) -> list[str]:
    errors = []
    first_name = draft.get("first_name", "").strip()
    last_name = draft.get("last_name", "").strip()
    matriculation_number = draft.get("matriculation_number", "").strip()
    title = draft.get("report_title", "").strip()
    email = draft.get("email", "").strip()
    program = draft.get("program", "").strip()
    course = draft.get("course", "Educational Technologies").strip()
    work_type = draft.get("work_type", "").strip()

    if not first_name or not last_name:
        errors.append("Enter the student's first and last name.")
    if not matriculation_number:
        errors.append("Enter the matriculation number.")
    if not title:
        errors.append("Enter the submission title.")
    if email and "@" not in email:
        errors.append("Enter a valid email address or leave the field empty.")
    if work_type not in SUBMISSION_TYPES:
        errors.append("Choose a valid submission type.")
    elif not rubric_supports_work_type(rubric, work_type):
        errors.append("Choose a rubric that matches the selected submission type.")
    if len(matriculation_number) > 40:
        errors.append("The matriculation number must be 40 characters or fewer.")
    if len(title) > 240:
        errors.append("The submission title must be 240 characters or fewer.")
    if len(email) > 160 or len(program) > 160 or len(course) > 160:
        errors.append("Email, degree programme, and course must be 160 characters or fewer.")
    if len(f"{first_name} {last_name}") > 160:
        errors.append("The student's full name must be 160 characters or fewer.")
    return errors


def grouped_criteria(rubric: Rubric) -> list[tuple[str, list[Criterion]]]:
    groups: dict[str, list[Criterion]] = {}
    for criterion in rubric.criteria:
        groups.setdefault(criterion.category, []).append(criterion)
    return list(groups.items())


def load_assessment(db: Session, assessment_id: int) -> Assessment:
    assessment = db.scalar(
        select(Assessment)
        .where(Assessment.id == assessment_id)
        .options(
            selectinload(Assessment.scores),
            selectinload(Assessment.grader),
            selectinload(Assessment.submission).selectinload(Submission.student),
            selectinload(Assessment.rubric)
            .selectinload(Rubric.criteria)
            .selectinload(Criterion.bands),
        )
    )
    if assessment is None:
        raise HTTPException(status_code=404, detail="Evaluation not found.")
    return assessment


def parse_score(raw: str, criterion: Criterion) -> Decimal:
    try:
        points = Decimal(raw)
    except (InvalidOperation, TypeError) as exc:
        raise ValueError(f"Enter a valid score for {criterion.title}.") from exc
    if not points.is_finite() or points < 0 or points > criterion.max_points:
        raise ValueError(
            f"The score for {criterion.title} must be between 0 and {criterion.max_points}."
        )
    if points != points.quantize(Decimal("0.01")):
        raise ValueError(f"The score for {criterion.title} can have at most two decimal places.")
    return points


def validate_scores(
    draft: dict[str, str],
    rubric: Rubric,
    unchanged_scores: dict[int, Decimal] | None = None,
) -> tuple[dict[int, Decimal], list[str]]:
    parsed_scores: dict[int, Decimal] = {}
    errors = []
    unchanged_scores = unchanged_scores or {}
    for criterion in rubric.criteria:
        field = f"score_{criterion.id}"
        try:
            points = parse_score(draft.get(field, ""), criterion)
            unchanged = points == unchanged_scores.get(criterion.id)
            if points % Decimal("0.5") != 0 and not unchanged:
                raise ValueError(
                    f"The score for {criterion.title} must use increments of 0.5 points."
                )
            if matching_band(criterion, points) is None and not unchanged:
                raise ValueError(f"The score for {criterion.title} does not match a guidance band.")
            parsed_scores[criterion.id] = points
        except ValueError as exc:
            errors.append(str(exc))
        if len(draft.get(f"teacher_comment_{criterion.id}", "")) > 2750:
            errors.append(f"Feedback for {criterion.title} must be 2,750 characters or fewer.")
    return parsed_scores, errors


def assessment_submission_fields(assessment: Assessment) -> dict[str, str]:
    student = assessment.submission.student
    return {
        "first_name": student.name,
        "last_name": "",
        "matriculation_number": student.matriculation_number,
        "email": student.email,
        "program": student.program,
        "work_type": assessment.submission.notes,
        "report_title": assessment.submission.title,
        "course": assessment.submission.course,
        "rubric_id": str(assessment.rubric_id),
    }


def assessment_score_draft(assessment: Assessment) -> dict[str, str]:
    draft = {"conclusion": assessment.overall_comment}
    for score in assessment.scores:
        draft[f"score_{score.criterion_id}"] = str(score.points)
        draft[f"teacher_comment_{score.criterion_id}"] = score.comment
        if score.guidance_label is not None:
            draft[f"guidance_label_{score.criterion_id}"] = score.guidance_label
    return draft


def parse_rubric_form(form) -> tuple[dict, list[str], list[dict[str, str]]]:
    name = str(form.get("name", "")).strip()
    description = str(form.get("description", "")).strip()
    work_types = list(dict.fromkeys(str(item) for item in form.getlist("work_types")))
    categories = [str(item).strip() for item in form.getlist("criterion_category")]
    titles = [str(item).strip() for item in form.getlist("criterion_title")]
    raw_points = [str(item).strip() for item in form.getlist("criterion_max_points")]
    descriptions = [str(item).strip() for item in form.getlist("criterion_description")]
    row_count = max(len(categories), len(titles), len(raw_points), len(descriptions))
    rows = []
    criteria = []
    errors = []

    if not name:
        errors.append("Enter a rubric name.")
    elif len(name) > 200:
        errors.append("The rubric name must be 200 characters or fewer.")
    if len(description) > 4000:
        errors.append("The rubric description must be 4,000 characters or fewer.")
    if not work_types or any(item not in SUBMISSION_TYPES for item in work_types):
        errors.append("Choose at least one valid submission type.")
    if row_count == 0:
        errors.append("Add at least one criterion.")
    elif row_count > 50:
        errors.append("A rubric can have at most 50 criteria.")

    for index in range(row_count):
        category = categories[index] if index < len(categories) else ""
        title = titles[index] if index < len(titles) else ""
        points = raw_points[index] if index < len(raw_points) else ""
        focus = descriptions[index] if index < len(descriptions) else ""
        rows.append(
            {
                "category": category,
                "title": title,
                "max_points": points,
                "description": focus,
            }
        )
        if not any((category, title, points, focus)):
            continue
        if not category or not title or not points:
            errors.append(f"Complete the category, title, and maximum points for criterion {index + 1}.")
            continue
        if len(category) > 80:
            errors.append(f"The category for criterion {index + 1} must be 80 characters or fewer.")
        if len(title) > 200:
            errors.append(f"The title for criterion {index + 1} must be 200 characters or fewer.")
        try:
            maximum = int(points)
        except ValueError:
            errors.append(f"Maximum points for criterion {index + 1} must be a whole number.")
            continue
        if maximum < 1 or maximum > 100:
            errors.append(f"Maximum points for criterion {index + 1} must be between 1 and 100.")
            continue
        criteria.append(
            {
                "category": category,
                "title": title,
                "max_points": maximum,
                "description": focus,
                "position": index,
                "bands": build_bands(title, maximum, focus),
            }
        )
    if not criteria and row_count:
        errors.append("Add at least one complete criterion.")
    return (
        {
            "name": name,
            "description": description,
            "work_types": work_types,
            "criteria": criteria,
        },
        errors,
        rows,
    )


def rubric_name_in_use(db: Session, name: str, exclude_id: int | None = None) -> bool:
    statement = select(Rubric.id).where(Rubric.name == name)
    if exclude_id is not None:
        statement = statement.where(Rubric.id != exclude_id)
    return db.scalar(statement.limit(1)) is not None


def next_rubric_version_name(db: Session, name: str) -> str:
    base_name = name
    suffix = name.rpartition(" (v")
    if suffix[1] and suffix[2].endswith(")") and suffix[2][:-1].isdigit():
        base_name = suffix[0]
    existing_names = set(db.scalars(select(Rubric.name)).all())
    version = 2
    candidate = f"{base_name} (v{version})"
    while candidate in existing_names:
        version += 1
        candidate = f"{base_name} (v{version})"
    return candidate


def apply_rubric_form(rubric: Rubric, spec: dict) -> None:
    rubric.name = spec["name"]
    rubric.description = spec["description"]
    rubric.source = "manual"
    rubric.criteria = [
        Criterion(
            title=item["title"],
            category=item["category"],
            description=item["description"],
            max_points=item["max_points"],
            position=item["position"],
            bands=[Band(**band) for band in item["bands"]],
        )
        for item in spec["criteria"]
    ]
    rubric.work_types = [
        RubricWorkType(work_type=work_type)
        for work_type in spec["work_types"]
    ]


def rubric_editor_context(
    rubric: Rubric | None = None,
    criteria_rows: list[dict[str, str]] | None = None,
    selected_work_types: list[str] | None = None,
    error: str | None = None,
) -> dict:
    if criteria_rows is None:
        criteria_rows = [
            {
                "category": criterion.category,
                "title": criterion.title,
                "max_points": str(criterion.max_points),
                "description": criterion.description,
            }
            for criterion in rubric.criteria
        ] if rubric else [{"category": "Report", "title": "", "max_points": "", "description": ""}]
    if selected_work_types is None:
        selected_work_types = rubric_work_type_names(rubric) if rubric else []
    return {
        "rubric": rubric,
        "criteria_rows": criteria_rows,
        "selected_work_types": selected_work_types,
        "submission_types": SUBMISSION_TYPES,
        "error": error,
    }


@router.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/", response_class=HTMLResponse)
def home(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    assessments = db.scalars(
        select(Assessment)
        .options(
            selectinload(Assessment.submission).selectinload(Submission.student),
            selectinload(Assessment.rubric).selectinload(Rubric.criteria),
            selectinload(Assessment.scores),
        )
        .order_by(Assessment.updated_at.desc())
        .limit(5)
    ).all()
    rows = [{"assessment": item, "totals": totals(item)} for item in assessments]
    return render(request, "home.html", rows=rows, evaluation_count=len(rows))


@router.get("/grade", response_class=HTMLResponse)
def grade_form(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    draft: dict[str, str] = {}
    rubric_id = request.query_params.get("rubric_id")
    try:
        selected_id = int(rubric_id) if rubric_id else None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Invalid rubric selection.") from exc
    rubric = get_rubric(db, selected_id)
    work_type = draft.get("work_type", default_work_type(rubric))
    if work_type not in rubric_work_type_names(rubric):
        work_type = default_work_type(rubric)
    draft.update({"rubric_id": str(rubric.id), "work_type": work_type})
    return render(
        request,
        "grade_form.html",
        **selection_context(db, rubric, draft),
    )


@router.post("/grade/continue")
async def continue_to_evaluation(request: Request, db: Session = Depends(get_db)) -> Response:
    form = await request.form()
    verify_csrf(request, str(form.get("csrf", "")))

    draft = {key: str(value) for key, value in form.items()}
    raw_rubric_id = draft.get("rubric_id", "").strip()
    try:
        selected_rubric_id = int(raw_rubric_id) if raw_rubric_id else None
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Select a valid assessment rubric.") from exc
    rubric = get_rubric(db, selected_rubric_id)
    errors = validate_submission_details(draft, rubric)
    if errors:
        return render(
            request,
            "grade_form.html",
            status_code=400,
            **selection_context(db, rubric, draft, " ".join(errors)),
        )

    submission_fields = {
        field: draft.get(field, "").strip()
        for field in (
            "first_name",
            "last_name",
            "matriculation_number",
            "email",
            "program",
            "work_type",
            "report_title",
            "course",
            "rubric_id",
        )
    }
    return render(
        request,
        "grade_evaluation.html",
        **evaluation_context(rubric, submission_fields, score_draft_fields(draft)),
    )


@router.post("/grade/edit", response_class=HTMLResponse)
async def edit_submission_details(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    form = await request.form()
    verify_csrf(request, str(form.get("csrf", "")))
    draft = {key: str(value) for key, value in form.items()}
    try:
        rubric_id = int(draft.get("rubric_id", ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Select a valid assessment rubric.") from exc
    rubric = get_rubric(db, rubric_id)
    return render(
        request,
        "grade_form.html",
        **selection_context(db, rubric, draft),
    )


@router.post("/grade/submit")
async def grade_submission(request: Request, db: Session = Depends(get_db)) -> Response:
    form = await request.form()
    verify_csrf(request, str(form.get("csrf", "")))
    draft = {key: str(value) for key, value in form.items()}
    try:
        rubric_id = int(draft.get("rubric_id", ""))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="Select a valid assessment rubric.") from exc
    rubric = get_rubric(db, rubric_id)
    errors = validate_submission_details(draft, rubric)
    conclusion = draft.get("conclusion", "").strip()
    if not conclusion:
        errors.append("A conclusion is required before the evaluation can be completed.")
    if len(conclusion) > 1600:
        errors.append("The overall conclusion must be 1,600 characters or fewer.")

    parsed_scores, score_errors = validate_scores(draft, rubric)
    errors.extend(score_errors)

    if errors:
        return render(
            request,
            "grade_evaluation.html",
            status_code=400,
            **evaluation_context(rubric, draft, draft, " ".join(errors)),
        )

    grader = db.scalar(select(User).order_by(User.id).limit(1))
    if grader is None:
        raise HTTPException(status_code=503, detail="The demo evaluator is not initialized.")

    student_name = f"{draft['first_name']} {draft['last_name']}"
    student = db.scalar(
        select(Student).where(
            Student.matriculation_number == draft["matriculation_number"]
        )
    )
    if student is None:
        student = Student(
            name=student_name,
            matriculation_number=draft["matriculation_number"],
            email=draft.get("email", ""),
            program=draft.get("program", ""),
        )
        db.add(student)
        db.flush()
    else:
        student.name = student_name
        student.email = draft.get("email", "")
        student.program = draft.get("program", "")

    saved_submission = Submission(
        student=student,
        title=draft["report_title"],
        course=draft.get("course", "").strip() or "Educational Technologies",
        notes=draft["work_type"],
    )
    assessment = Assessment(
        submission=saved_submission,
        rubric=rubric,
        grader=grader,
        overall_comment=conclusion,
    )
    for criterion in rubric.criteria:
        band = matching_band(criterion, parsed_scores[criterion.id])
        if band is None:
            raise HTTPException(
                status_code=500,
                detail=f"No evaluation guidance is configured for {criterion.title}.",
            )
        assessment.scores.append(
            Score(
                criterion=criterion,
                points=parsed_scores[criterion.id],
                comment=draft.get(f"teacher_comment_{criterion.id}", "").strip(),
                guidance_label=band.label,
                guidance_description=band.description,
            )
        )

    db.add(assessment)
    db.commit()
    db.refresh(assessment)
    return RedirectResponse(url=f"/reports/{assessment.id}", status_code=303)


@router.get("/reports/{assessment_id}/edit", response_class=HTMLResponse)
def edit_assessment_page(
    assessment_id: int,
    request: Request,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    assessment = load_assessment(db, assessment_id)
    return render(
        request,
        "grade_evaluation.html",
        **evaluation_context(
            assessment.rubric,
            assessment_submission_fields(assessment),
            assessment_score_draft(assessment),
            assessment_id=assessment.id,
        ),
    )


@router.post("/reports/{assessment_id}/edit")
async def update_assessment(
    assessment_id: int,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    form = await request.form()
    verify_csrf(request, str(form.get("csrf", "")))
    draft = {key: str(value) for key, value in form.items()}
    assessment = load_assessment(db, assessment_id)
    rubric = assessment.rubric
    submission = assessment_submission_fields(assessment)
    conclusion = draft.get("conclusion", "").strip()
    errors = []
    if not conclusion:
        errors.append("A conclusion is required before the evaluation can be completed.")
    if len(conclusion) > 1600:
        errors.append("The overall conclusion must be 1,600 characters or fewer.")
    parsed_scores, score_errors = validate_scores(
        draft,
        rubric,
        {score.criterion_id: score.points for score in assessment.scores},
    )
    errors.extend(score_errors)
    if errors:
        return render(
            request,
            "grade_evaluation.html",
            status_code=400,
            **evaluation_context(
                rubric,
                submission,
                draft,
                " ".join(errors),
                assessment_id=assessment.id,
            ),
        )

    existing_scores = score_map(assessment)
    for criterion in rubric.criteria:
        score = existing_scores.get(criterion.id)
        if score is None:
            score = Score(criterion=criterion)
            assessment.scores.append(score)
        previous_points = score.points
        score.points = parsed_scores[criterion.id]
        score.comment = draft.get(f"teacher_comment_{criterion.id}", "").strip()
        if score.guidance_label is None or previous_points != score.points:
            band = matching_band(criterion, score.points)
            if band is None:
                raise HTTPException(
                    status_code=500,
                    detail=f"No evaluation guidance is configured for {criterion.title}.",
                )
            score.guidance_label = band.label
            score.guidance_description = band.description
    assessment.overall_comment = conclusion
    db.commit()
    return RedirectResponse(url=f"/reports/{assessment.id}", status_code=303)


@router.get("/rubric/manage", response_class=HTMLResponse)
def rubric_management(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    rubrics = db.scalars(rubric_query().order_by(Rubric.name)).all()
    used_ids = set(db.scalars(select(Assessment.rubric_id).distinct()).all())
    return render(
        request,
        "rubric_manage.html",
        rubrics=rubrics,
        maximums={rubric.id: rubric_max(rubric) for rubric in rubrics},
        used_ids=used_ids,
        notice=request.query_params.get("notice"),
    )


@router.get("/rubric/manage/new", response_class=HTMLResponse)
def new_rubric_page(request: Request) -> HTMLResponse:
    return render(
        request,
        "rubric_editor.html",
        **rubric_editor_context(),
    )


@router.post("/rubric/manage/new")
async def create_rubric(request: Request, db: Session = Depends(get_db)) -> Response:
    form = await request.form()
    verify_csrf(request, str(form.get("csrf", "")))
    spec, errors, criteria_rows = parse_rubric_form(form)
    if not errors and rubric_name_in_use(db, spec["name"]):
        errors.append("A rubric with this name already exists.")
    if errors:
        return render(
            request,
            "rubric_editor.html",
            status_code=400,
            **rubric_editor_context(
                criteria_rows=criteria_rows,
                selected_work_types=spec["work_types"],
                error=" ".join(errors),
            ),
        )

    rubric = Rubric()
    apply_rubric_form(rubric, spec)
    db.add(rubric)
    db.commit()
    return RedirectResponse(url="/rubric/manage?notice=Rubric+created.", status_code=303)


@router.get("/rubric/manage/{rubric_id}/edit", response_class=HTMLResponse)
def edit_rubric_page(
    rubric_id: int,
    request: Request,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    rubric = get_rubric(db, rubric_id)
    return render(
        request,
        "rubric_editor.html",
        **rubric_editor_context(rubric),
    )


@router.post("/rubric/manage/{rubric_id}/edit")
async def update_rubric(
    rubric_id: int,
    request: Request,
    db: Session = Depends(get_db),
) -> Response:
    form = await request.form()
    verify_csrf(request, str(form.get("csrf", "")))
    rubric = get_rubric(db, rubric_id)
    spec, errors, criteria_rows = parse_rubric_form(form)
    if not errors and rubric_name_in_use(db, spec["name"], exclude_id=rubric.id):
        errors.append("A rubric with this name already exists.")
    if errors:
        return render(
            request,
            "rubric_editor.html",
            status_code=400,
            **rubric_editor_context(
                rubric,
                criteria_rows,
                spec["work_types"],
                " ".join(errors),
            ),
        )

    has_assessments = db.scalar(
        select(Assessment.id).where(Assessment.rubric_id == rubric.id).limit(1)
    ) is not None
    if has_assessments:
        version = Rubric()
        apply_rubric_form(version, spec)
        version.name = next_rubric_version_name(db, spec["name"])
        rubric.source = "superseded"
        rubric.work_types = []
        db.add(version)
        notice = "Rubric+saved+as+a+new+version.+Existing+reports+are+unchanged."
    else:
        apply_rubric_form(rubric, spec)
        notice = "Rubric+updated."
    db.commit()
    return RedirectResponse(url=f"/rubric/manage?notice={notice}", status_code=303)


@router.get("/rubric", response_class=HTMLResponse)
def rubric_page(request: Request, db: Session = Depends(get_db)) -> HTMLResponse:
    rubrics = db.scalars(rubric_query().order_by(Rubric.name)).all()
    return render(
        request,
        "rubrics.html",
        rubrics=rubrics,
        maximums={rubric.id: rubric_max(rubric) for rubric in rubrics},
        seminar_id=next(
            (rubric.id for rubric in rubrics if rubric.name == "Seminar Project Evaluation"),
            None,
        ),
    )


@router.get("/rubric/{rubric_id}", response_class=HTMLResponse)
def rubric_detail(
    rubric_id: int,
    request: Request,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    rubric = get_rubric(db, rubric_id)
    return render(
        request,
        "rubric.html",
        rubric=rubric,
        groups=grouped_criteria(rubric),
        maximum=rubric_max(rubric),
        sorted_bands=sorted_bands,
    )


@router.get("/reports/{assessment_id}", response_class=HTMLResponse)
def report_page(
    assessment_id: int,
    request: Request,
    db: Session = Depends(get_db),
) -> HTMLResponse:
    assessment = load_assessment(db, assessment_id)
    return render(
        request,
        "report.html",
        assessment=assessment,
        scores=score_map(assessment),
        totals=totals(assessment),
        score_guidance=score_guidance,
        groups=grouped_criteria(assessment.rubric),
    )


@router.get("/reports/{assessment_id}/pdf")
def report_pdf(assessment_id: int, db: Session = Depends(get_db)) -> Response:
    assessment = load_assessment(db, assessment_id)
    filename = f"academic-evaluation-{assessment_id}.pdf"
    return Response(
        content=assessment_pdf(assessment),
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
