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
from app.seed import save_rubric, seed_if_empty
from app.seed_data import RUBRICS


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

    response = test_client.post("/grade/submit", data=score_form)
    assert response.status_code == 400
    assert "must be between 0 and" in response.text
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
