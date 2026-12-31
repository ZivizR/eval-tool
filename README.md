# EduGrade

EduGrade is a web demo for assessing academic work. It collects student and submission details, guides an evaluator through a selected rubric, and produces an HTML assessment plus a downloadable PDF.

## Assessment profiles

- **Seminar Project Evaluation** preserves the seminar assignment's 70 rubric points (40 for the report and 30 for the application).
- **Research-driven work** is a 100-point profile for research papers or research-driven theses.
- **Design-driven thesis** is a 100-point profile for work whose main outcome is a developed system.
- **Design-driven thesis with small evaluation** is a 100-point profile for system development that also includes a limited evaluation.

The thesis profiles are adapted from [EduTec Assessment Rubrics V2.1 (2021)](https://edutec.science/wp-content/uploads/2021/08/2021_Assessment_Rubrics_EduTec_V_2.1.pdf). The overall section weights follow that reference; some subcriterion weights are an illustrative breakdown for this demo and should be confirmed with the supervisor. EduTec's [current templates and assessment page](https://edutec.science/templates/) may link to newer guidance. Choose a thesis rubric by project approach, not only by whether it is a Bachelor or Master thesis. The app allows up to two decimal places per criterion and reports the final result on a common 0–100 point scale. It does not convert points into a German grade.

Evaluation follows two steps: enter the submission details and select a rubric, then review those details while scoring. Scores can be entered in half-point increments. Each guidance band shows its point range and description before selection; choosing one suggests its upper-bound score. Additional teacher feedback is entered separately and appears alongside the standardized guidance in the final report and PDF. A conclusion is required before an evaluation can be saved. Existing databases are seeded with any missing profiles on startup; no manual database reset is required.

Rubrics can be created and managed from **Manage rubrics**. A rubric defines its available submission types and criteria; guidance bands are generated from the criterion descriptions. Editing a rubric already used by an evaluation creates a new version for future use and retains the old version only for its existing reports. Saved evaluations can also be reopened from their report and updated.

This demo does not authenticate users. Do not expose it publicly or enter real student data until authentication and appropriate data-protection controls are added.

## Run with Docker

From the project directory:

```sh
docker compose up --build
```

Open [http://localhost:8000](http://localhost:8000). The SQLite database is stored in the `evaldata` Docker volume and survives container restarts.

## Run locally

Use Python 3.12 or newer:

```sh
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
# macOS/Linux:
# source .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

The local database is created at `data/evaltool.db` on first startup. Set `DATABASE_URL` to use another SQLAlchemy database URL. Set `SECRET_KEY` to a private random value when running outside a local demo.

## Tests

```sh
pytest
```

## Demo data

On an empty database, the app seeds a sample student and seminar evaluation so the report preview and PDF export can be explored immediately. Choose a profile from **Rubrics** or while starting a new evaluation. The optional email and degree-programme fields can be left blank.
