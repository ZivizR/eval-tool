import secrets
from decimal import Decimal, InvalidOperation
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.database import get_db
from app.models import Assessment, Criterion, Rubric, Score, Student, Submission, User
from app.reports import assessment_pdf
from app.services import matching_band, rubric_max, score_map, sorted_bands, totals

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
        selectinload(Rubric.criteria).selectinload(Criterion.bands)
    )


def get_rubric(db: Session, rubric_id: int | None = None) -> Rubric:
    statement = rubric_query()
    if rubric_id is not None:
        statement = statement.where(Rubric.id == rubric_id)
    else:
        statement = statement.where(Rubric.name == "Seminar Project Evaluation")
    rubric = db.scalar(statement)
    if rubric is None:
        if rubric_id is not None:
            raise HTTPException(status_code=404, detail="Assessment rubric not found.")
        raise HTTPException(status_code=503, detail="The seminar evaluation rubric is not initialized.")
    return rubric


SUBMISSION_TYPES = [
    "Seminar report",
    "Research paper",
    "Bachelor thesis",
    "Master thesis",
]
RUBRIC_WORK_TYPES = {
    "Seminar Project Evaluation": ["Seminar report"],
    "Research-driven work": ["Research paper", "Bachelor thesis", "Master thesis"],
    "Design-driven thesis": ["Bachelor thesis", "Master thesis"],
    "Design-driven thesis with small evaluation": ["Bachelor thesis", "Master thesis"],
}


def allowed_rubrics(work_type: str) -> list[str]:
    return [
        rubric_name
        for rubric_name, work_types in RUBRIC_WORK_TYPES.items()
        if work_type in work_types
    ]


def default_work_type(rubric: Rubric) -> str:
    work_types = RUBRIC_WORK_TYPES.get(rubric.name, [])
    if not work_types:
        raise HTTPException(status_code=400, detail="This rubric has no supported submission type.")
    return work_types[0]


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
            "work_types": RUBRIC_WORK_TYPES.get(item.name, []),
            "maximum": rubric_max(item),
            "groups": grouped_criteria(item),
        }
        for item in rubrics
    ]
    return {
        "rubric": rubric,
        "profiles": profiles,
        "submission_types": SUBMISSION_TYPES,
        "draft": draft,
        "error": error,
    }


def evaluation_context(
    rubric: Rubric,
    submission: dict[str, str],
    score_draft: dict[str, str],
    error: str | None = None,
) -> dict:
    return {
        "rubric": rubric,
        "groups": grouped_criteria(rubric),
        "maximum": rubric_max(rubric),
        "sorted_bands": sorted_bands,
        "submission": submission,
        "score_draft": score_draft,
        "error": error,
    }


def score_draft_fields(draft: dict[str, str]) -> dict[str, str]:
    return {
        key: value
        for key, value in draft.items()
        if key == "conclusion"
        or key.startswith("score_")
        or key.startswith("teacher_comment_")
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
    elif rubric.name not in allowed_rubrics(work_type):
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
    if work_type not in RUBRIC_WORK_TYPES.get(rubric.name, []):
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

    parsed_scores: dict[int, Decimal] = {}
    for criterion in rubric.criteria:
        field = f"score_{criterion.id}"
        try:
            parsed_scores[criterion.id] = parse_score(draft.get(field, ""), criterion)
        except ValueError as exc:
            errors.append(str(exc))
        if len(draft.get(f"teacher_comment_{criterion.id}", "")) > 2750:
            errors.append(f"Feedback for {criterion.title} must be 2,750 characters or fewer.")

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
        assessment.scores.append(
            Score(
                criterion=criterion,
                points=parsed_scores[criterion.id],
                comment=draft.get(f"teacher_comment_{criterion.id}", "").strip(),
            )
        )

    db.add(assessment)
    db.commit()
    db.refresh(assessment)
    return RedirectResponse(url=f"/reports/{assessment.id}", status_code=303)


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
        matching_band=matching_band,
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
