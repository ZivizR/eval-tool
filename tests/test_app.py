import re
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, func, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import get_db
from app.main import app
from app.models import Assessment, Base, Criterion, Rubric, Student, User
from app.migrations import upgrade_scoring_data
from app.rubric_gen import point_bands
from app.seed import save_rubric, seed_if_empty
from app.seed_data import RUBRICS
from app.services import score_guidance


@pytest.fixture
def client():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)
    with testing_sessions() as db:
        seed_if_empty(db)

    def override_get_db():
        with testing_sessions() as db:
            yield db

    app.dependency_overrides[get_db] = override_get_db
    test_client = TestClient(app)
    yield test_client, testing_sessions
    app.dependency_overrides.clear()
    engine.dispose()


def csrf_from(client: TestClient) -> str:
    response = client.get("/grade")
    assert response.status_code == 200
    match = re.search(r'name="csrf" value="([^"]+)"', response.text)
    assert match is not None
    return match.group(1)


def test_complete_evaluation_saves_decimal_scores_and_offers_pdf(client):
    test_client, sessions = client
    csrf = csrf_from(test_client)
    assert "Point distribution" not in test_client.get("/grade").text
    with sessions() as db:
        rubric = db.scalar(
            select(Rubric)
            .where(Rubric.name == "Seminar Project Evaluation")
        )
        criteria = db.scalars(
            select(Criterion).where(Criterion.rubric_id == rubric.id)
        ).all()

    form = {
        "csrf": csrf,
        "rubric_id": str(rubric.id),
        "first_name": "Jamie",
        "last_name": "Example",
        "matriculation_number": "TEST-100",
        "email": "jamie@example.edu",
        "program": "B.Sc. Computer Science",
        "work_type": "Seminar report",
        "report_title": "Evaluation Tool",
        "course": "Educational Technologies",
    }
    response = test_client.post("/grade/continue", data=form, follow_redirects=False)
    assert response.status_code == 200
    evaluation_page = response
    assert "Jamie Example" in evaluation_page.text
    assert "Evaluation Tool" in evaluation_page.text
    assert 'id="score-estimate"' in evaluation_page.text
    assert "Points awarded" in evaluation_page.text
    assert "Additional teacher feedback" in evaluation_page.text

    score_form = {
        **form,
        "conclusion": "The project meets the main objectives and has clear next steps.",
    }
    for criterion in criteria:
        score_form[f"score_{criterion.id}"] = "0"
        score_form[f"teacher_comment_{criterion.id}"] = ""
    decimal_criterion = next(item for item in criteria if item.max_points == 10)
    score_form[f"score_{decimal_criterion.id}"] = "8.5"
    score_form[f"teacher_comment_{decimal_criterion.id}"] = "Add a specific example in the next revision."
    edit_page = test_client.post("/grade/edit", data=score_form)
    assert edit_page.status_code == 200
    assert "Jamie" in edit_page.text
    assert "Evaluation Tool" in edit_page.text
    assert "Add a specific example in the next revision." in edit_page.text
    returned_evaluation = test_client.post("/grade/continue", data=score_form)
    assert returned_evaluation.status_code == 200
    score_value = score_form[f"score_{decimal_criterion.id}"]
    assert f'value="{score_value}"' in returned_evaluation.text
    assert "Add a specific example in the next revision." in returned_evaluation.text

    response = test_client.post("/grade/submit", data=score_form, follow_redirects=False)
    assert response.status_code == 303
    report_path = response.headers["location"]
    page = test_client.get(report_path)
    assert page.status_code == 200
    assert "8.50" in page.text
    assert "Good" in page.text
    assert "The project meets the main objectives" in page.text
    assert "Standardized guidance:" in page.text
    assert "Add a specific example in the next revision." in page.text

    pdf = test_client.get(f"{report_path}/pdf")
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.content.startswith(b"%PDF")

    with sessions() as db:
        saved = db.scalar(select(Assessment).order_by(Assessment.id.desc()))
        assert saved is not None
        assert any(score.points == Decimal("8.50") for score in saved.scores)
        assert db.scalar(
            select(func.count()).select_from(Student).where(
                Student.matriculation_number == "TEST-100"
            )
        ) == 1


def test_invalid_score_and_missing_conclusion_do_not_save_evaluation(client):
    test_client, sessions = client
    csrf = csrf_from(test_client)
    with sessions() as db:
        rubric = db.scalar(
            select(Rubric).where(Rubric.name == "Seminar Project Evaluation")
        )
        criteria = db.scalars(
            select(Criterion).where(Criterion.rubric_id == rubric.id)
        ).all()
        before = db.scalar(select(func.count()).select_from(Assessment))

    submission_form = {
        "csrf": csrf,
        "rubric_id": str(rubric.id),
        "first_name": "Taylor",
        "last_name": "Example",
        "matriculation_number": "TEST-101",
        "work_type": "Seminar report",
        "report_title": "Needs validation",
    }
    response = test_client.post("/grade/continue", data=submission_form)
    assert response.status_code == 200

    score_form = {**submission_form, "conclusion": ""}
    for criterion in criteria:
        score_form[f"score_{criterion.id}"] = "0"
        score_form[f"teacher_comment_{criterion.id}"] = ""
    score_form[f"score_{criteria[0].id}"] = str(criteria[0].max_points + 1)
    score_form[f"score_{criteria[1].id}"] = "0.25"

    response = test_client.post("/grade/submit", data=score_form)
    assert response.status_code == 400
    assert "must be between 0 and" in response.text
    assert "increments of 0.5 points" in response.text
    assert "A conclusion is required" in response.text
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Assessment)) == before
        assert db.scalar(
            select(func.count()).select_from(Student).where(
                Student.matriculation_number == "TEST-101"
            )
        ) == 0


def test_health_and_rubric_sum_match_seminar_brief(client):
    test_client, sessions = client
    assert test_client.get("/health").json() == {"status": "ok"}
    assert test_client.get("/").status_code == 200
    rubric_page = test_client.get("/rubric")
    assert rubric_page.status_code == 200
    assert "Research-driven work" in rubric_page.text
    assert "Design-driven thesis" in rubric_page.text

    with sessions() as db:
        rubric = db.scalar(
            select(Rubric).where(Rubric.name == "Seminar Project Evaluation")
        )
        research = db.scalar(
            select(Rubric).where(Rubric.name == "Research-driven work")
        )
        all_rubrics = db.scalars(select(Rubric)).all()
        totals_by_name = {
            item.name: sum(criterion.max_points for criterion in item.criteria)
            for item in all_rubrics
        }
        category_totals = {
            item.name: {
                category: sum(
                    criterion.max_points
                    for criterion in item.criteria
                    if criterion.category == category
                )
                for category in {criterion.category for criterion in item.criteria}
            }
            for item in all_rubrics
        }
    assert totals_by_name == {
        "Seminar Project Evaluation": 70,
        "Research-driven work": 100,
        "Design-driven thesis": 100,
        "Design-driven thesis with small evaluation": 100,
    }
    assert category_totals["Research-driven work"] == {
        "General aspects": 30,
        "Literature, theory & research questions": 30,
        "Research": 40,
    }
    assert category_totals["Design-driven thesis"] == {
        "General aspects": 30,
        "System development": 70,
    }
    assert category_totals["Design-driven thesis with small evaluation"] == {
        "General aspects": 30,
        "System development": 50,
        "Evaluation": 20,
    }

    rubric_page = test_client.get(f"/rubric/{rubric.id}")
    assert rubric_page.status_code == 200
    assert "40 points" in rubric_page.text
    assert "30 points" in rubric_page.text
    assert "70 pts" in rubric_page.text
    research_page = test_client.get(f"/rubric/{research.id}")
    assert "addressed comprehensively and accurately" in research_page.text
    assert "is only partly addressed and has substantial weaknesses" in research_page.text


def test_research_profile_scores_out_of_100_and_rejects_mismatched_submission(client):
    test_client, sessions = client
    csrf = csrf_from(test_client)
    with sessions() as db:
        rubric = db.scalar(select(Rubric).where(Rubric.name == "Research-driven work"))
        criteria = db.scalars(
            select(Criterion).where(Criterion.rubric_id == rubric.id)
        ).all()
        assert sum(item.max_points for item in criteria) == 100

    submission_form = {
        "csrf": csrf,
        "rubric_id": str(rubric.id),
        "first_name": "Jordan",
        "last_name": "Example",
        "matriculation_number": "TEST-102",
        "work_type": "Research paper",
        "report_title": "A research paper",
    }
    response = test_client.post("/grade/continue", data=submission_form)
    assert response.status_code == 200
    evaluation_page = response
    assert "Research paper" in evaluation_page.text

    score_form = {
        **submission_form,
        "conclusion": "The research question is answered and limitations are identified.",
    }
    for criterion in criteria:
        score_form[f"score_{criterion.id}"] = "0"
        score_form[f"teacher_comment_{criterion.id}"] = ""
    score_form[f"score_{criteria[0].id}"] = "5"

    response = test_client.post("/grade/submit", data=score_form, follow_redirects=False)
    assert response.status_code == 303
    report = test_client.get(response.headers["location"])
    assert report.status_code == 200
    assert "Research paper" in report.text
    assert "5.0" in report.text
    assert "/ 100" in report.text

    submission_form["matriculation_number"] = "TEST-103"
    submission_form["work_type"] = "Seminar report"
    response = test_client.post("/grade/continue", data=submission_form)
    assert response.status_code == 400
    assert "matches the selected submission type" in response.text
    with sessions() as db:
        assert db.scalar(
            select(func.count()).select_from(Student).where(
                Student.matriculation_number == "TEST-103"
            )
        ) == 0


def test_existing_database_gets_missing_rubric_profiles():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    testing_sessions = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
    Base.metadata.create_all(bind=engine)
    try:
        with testing_sessions() as db:
            db.add(User(username="existing", password_hash="hash", display_name="Existing"))
            save_rubric(db, RUBRICS[0], "seed")
            db.commit()

            seed_if_empty(db)

            assert db.scalar(select(func.count()).select_from(Rubric)) == 4
            assert db.scalar(select(func.count()).select_from(Assessment)) == 0
    finally:
        engine.dispose()


def test_custom_rubric_can_be_created_and_selected_for_its_work_type(client):
    test_client, sessions = client
    csrf = csrf_from(test_client)
    form = {
        "csrf": csrf,
        "name": "Seminar presentation rubric",
        "description": "Assess a seminar presentation.",
        "work_types": ["Seminar report"],
        "criterion_category": ["Presentation", "Peer activities"],
        "criterion_title": ["Delivery", "Collaboration"],
        "criterion_max_points": ["15", "10"],
        "criterion_description": ["Clarity and engagement.", "Contribution to peer work."],
    }

    response = test_client.post("/rubric/manage/new", data=form, follow_redirects=False)
    assert response.status_code == 303

    with sessions() as db:
        rubric = db.scalar(
            select(Rubric).where(Rubric.name == "Seminar presentation rubric")
        )
        assert rubric is not None
        assert sum(criterion.max_points for criterion in rubric.criteria) == 25
        assert [item.work_type for item in rubric.work_types] == ["Seminar report"]
        assert len(rubric.criteria[0].bands) > 0

    intake = test_client.get(f"/grade?rubric_id={rubric.id}")
    assert intake.status_code == 200
    assert 'data-work-types="Seminar report"' in intake.text


def test_used_rubric_edits_create_a_version_and_preserve_existing_report(client):
    test_client, sessions = client
    csrf = csrf_from(test_client)
    with sessions() as db:
        rubric = db.scalar(
            select(Rubric).where(Rubric.name == "Seminar Project Evaluation")
        )
        assessment = db.scalar(
            select(Assessment).where(Assessment.rubric_id == rubric.id)
        )
        criteria = list(rubric.criteria)
        original_maximum = sum(criterion.max_points for criterion in criteria)
        work_types = [item.work_type for item in rubric.work_types]

    form = {
        "csrf": csrf,
        "name": rubric.name,
        "description": "Updated seminar project assessment.",
        "work_types": work_types,
        "criterion_category": [],
        "criterion_title": [],
        "criterion_max_points": [],
        "criterion_description": [],
    }
    for index, criterion in enumerate(criteria):
        form["criterion_category"].append(criterion.category)
        form["criterion_title"].append(criterion.title)
        form["criterion_max_points"].append(
            str(criterion.max_points + 1 if index == 0 else criterion.max_points)
        )
        form["criterion_description"].append(criterion.description)

    response = test_client.post(
        f"/rubric/manage/{rubric.id}/edit",
        data=form,
        follow_redirects=False,
    )
    assert response.status_code == 303
    assert "new+version" in response.headers["location"]

    with sessions() as db:
        original = db.get(Rubric, rubric.id)
        version = db.scalar(
            select(Rubric).where(Rubric.name == "Seminar Project Evaluation (v2)")
        )
        assert original is not None
        assert sum(item.max_points for item in original.criteria) == original_maximum
        assert original.work_types == []
        assert original.source == "superseded"
        assert version is not None
        assert sum(item.max_points for item in version.criteria) == original_maximum + 1
        assert db.get(Assessment, assessment.id).rubric_id == original.id
        seed_if_empty(db)
        assert original.work_types == []

    report = test_client.get(f"/reports/{assessment.id}")
    assert report.status_code == 200
    assert f"/ {original_maximum}" in report.text
    assert "Seminar Project Evaluation (v2)" in test_client.get("/grade").text


def test_saved_evaluation_can_be_updated_without_creating_another(client):
    test_client, sessions = client
    with sessions() as db:
        assessment = db.scalar(select(Assessment).order_by(Assessment.id))
        assessment_id = assessment.id
        scores = list(assessment.scores)
        updated_score_id = scores[0].criterion_id
        updated_value = Decimal("1.5")
        assessment_count = db.scalar(select(func.count()).select_from(Assessment))
    edit_page = test_client.get(f"/reports/{assessment_id}/edit")
    assert edit_page.status_code == 200
    match = re.search(r'name="csrf" value="([^"]+)"', edit_page.text)
    assert match is not None
    form = {"csrf": match.group(1), "conclusion": "Updated conclusion."}
    for score in scores:
        form[f"score_{score.criterion_id}"] = str(
            updated_value if score.criterion_id == updated_score_id else score.points
        )
        form[f"teacher_comment_{score.criterion_id}"] = score.comment

    response = test_client.post(
        f"/reports/{assessment_id}/edit",
        data=form,
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(Assessment)) == assessment_count
        updated = db.get(Assessment, assessment_id)
        assert updated is not None
        assert updated.overall_comment == "Updated conclusion."
        assert any(
            score.criterion_id == updated_score_id and score.points == updated_value
            for score in updated.scores
        )
    report = test_client.get(f"/reports/{assessment_id}")
    assert report.status_code == 200
    assert "Updated conclusion." in report.text


def test_half_point_guidance_bands_cover_every_allowed_score_without_overlap():
    assert point_bands(5) == [
        (Decimal("5"), Decimal("5")),
        (Decimal("4"), Decimal("4.5")),
        (Decimal("3"), Decimal("3.5")),
        (Decimal("2"), Decimal("2.5")),
        (Decimal("0"), Decimal("1.5")),
    ]

    for maximum in (1, 2, 3, 4, 5, 8, 10, 15, 30, 100):
        bands = point_bands(maximum)
        for half_point in range(maximum * 2 + 1):
            score = Decimal(half_point) / 2
            matches = [
                (minimum, high)
                for minimum, high in bands
                if minimum <= score <= high
            ]
            assert len(matches) == 1, (maximum, score, bands)


def test_existing_score_guidance_is_snapshotted_before_band_migration(client):
    test_client, sessions = client
    with sessions() as db:
        criterion = db.scalar(
            select(Criterion).where(
                Criterion.title == "Core functionality & feature implementation"
            )
        )
        bands = sorted(criterion.bands, key=lambda band: band.max_points, reverse=True)
        old_ranges = [(9, 10), (7, 8), (5, 6), (3, 4), (0, 2)]
        for band, (minimum, maximum) in zip(bands, old_ranges):
            band.min_points = minimum
            band.max_points = maximum
        assessment = db.scalar(
            select(Assessment).where(Assessment.rubric_id == criterion.rubric_id)
        )
        saved_score = next(item for item in assessment.scores if item.criterion_id == criterion.id)
        saved_value = saved_score.points
        saved_score.guidance_label = None
        saved_score.guidance_description = None
        legacy_criterion = next(
            item for item in assessment.rubric.criteria if item.title == "Introduction"
        )
        legacy_bands = sorted(
            legacy_criterion.bands,
            key=lambda band: band.max_points,
            reverse=True,
        )
        for band, (minimum, maximum) in zip(
            legacy_bands,
            [(5, 5), (4, 4), (3, 3), (2, 2), (0, 1)],
        ):
            band.min_points = minimum
            band.max_points = maximum
        legacy_score = next(
            item for item in assessment.scores if item.criterion_id == legacy_criterion.id
        )
        legacy_score.points = Decimal("1.75")
        legacy_score.guidance_label = None
        legacy_score.guidance_description = None
        db.commit()

        upgrade_scoring_data(db)

        db.refresh(saved_score)
        assert saved_score.points == saved_value == Decimal("8.50")
        assert saved_score.guidance_label == "Excellent"
        original_guidance = saved_score.guidance_description
        db.refresh(legacy_score)
        assert legacy_score.guidance_label == "Weak"
        assert legacy_score.points == Decimal("1.75")
        upgrade_scoring_data(db)
        db.refresh(saved_score)
        assert saved_score.guidance_label == "Excellent"
        assert saved_score.guidance_description == original_guidance
        assert score_guidance(criterion, saved_score).label == "Excellent"
        assessment_id = assessment.id
        saved_scores = list(assessment.scores)

    edit_page = test_client.get(f"/reports/{assessment_id}/edit")
    csrf = re.search(r'name="csrf" value="([^"]+)"', edit_page.text).group(1)
    form = {"csrf": csrf, "conclusion": "Historical report updated."}
    for score in saved_scores:
        form[f"score_{score.criterion_id}"] = str(score.points)
        form[f"teacher_comment_{score.criterion_id}"] = score.comment
    response = test_client.post(f"/reports/{assessment_id}/edit", data=form)
    assert response.status_code == 200
    with sessions() as db:
        saved = db.get(Assessment, assessment_id)
        legacy_score = next(
            item
            for item in saved.scores
            if item.criterion.title == "Introduction"
        )
        assert legacy_score.points == Decimal("1.75")
        assert legacy_score.guidance_label == "Weak"
        assert test_client.get(f"/reports/{assessment_id}").status_code == 200
