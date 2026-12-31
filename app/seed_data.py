"""The seminar's report and application criteria, combined for one evaluation."""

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

RUBRIC = {
    "name": "Seminar Project Evaluation",
    "description": (
        "Assessment rubric for the Educational Technologies seminar project. "
        "Report criteria total 40 points and application criteria total 30 points."
    ),
    "criteria": [
        {
            "category": "Report",
            "title": "Introduction",
            "max_points": 5,
            "description": "Problem statement, background, motivation, scope definition, and structure.",
        },
        {
            "category": "Report",
            "title": "Project overview & objectives",
            "max_points": 5,
            "description": "Specific, measurable, achievable, relevant objectives, intended users, and key deliverables.",
        },
        {
            "category": "Report",
            "title": "System requirements",
            "max_points": 5,
            "description": "Functional requirements and non-functional requirements, including AI approach and performance.",
        },
        {
            "category": "Report",
            "title": "Core functionality & feature implementation",
            "max_points": 10,
            "description": "Demonstration of key features, functionality walkthrough, and relevant technologies.",
        },
        {
            "category": "Report",
            "title": "System design",
            "max_points": 5,
            "description": "Architecture, database schema, and justification for selected technologies.",
        },
        {
            "category": "Report",
            "title": "Results, challenges & discussion",
            "max_points": 5,
            "description": "Results against objectives, roadblocks, bottlenecks, and lessons learned.",
        },
        {
            "category": "Report",
            "title": "Outlook",
            "max_points": 5,
            "description": "Conclusion, limitations, future work, and concrete next steps.",
        },
        {
            "category": "Application",
            "title": "Feature completeness & working software",
            "max_points": 10,
            "description": "Required features are implemented completely and function as intended.",
        },
        {
            "category": "Application",
            "title": "UI design & usability",
            "max_points": 8,
            "description": "Visual design, layout, responsiveness, navigation, clear instructions, and accessibility.",
        },
        {
            "category": "Application",
            "title": "Code quality & documentation",
            "max_points": 4,
            "description": "Readable code, useful comments, modular structure, and coding standards.",
        },
        {
            "category": "Application",
            "title": "Containerized DevOps",
            "max_points": 6,
            "description": "Dockerfile quality and an application that starts with docker compose up.",
        },
        {
            "category": "Application",
            "title": "Testing & reliability",
            "max_points": 2,
            "description": "Test cases, error handling, robustness, and stability.",
        },
    ],
}

GENERAL_ASPECTS = [
    {
        "category": "General aspects",
        "title": "Project management",
        "max_points": 5,
        "description": "Planning, progress, and responsible execution of the project.",
    },
    {
        "category": "General aspects",
        "title": "Difficulty",
        "max_points": 5,
        "description": "The level of challenge and the work required for the project.",
    },
    {
        "category": "General aspects",
        "title": "Originality",
        "max_points": 5,
        "description": "The independent contribution and novelty of the work.",
    },
    {
        "category": "General aspects",
        "title": "Applicability",
        "max_points": 5,
        "description": "The relevance and potential usefulness of the outcome.",
    },
    {
        "category": "General aspects",
        "title": "Readability and structure",
        "max_points": 10,
        "description": "Clarity, organization, and academic presentation of the report.",
    },
]


def general_aspects() -> list[dict]:
    return [item.copy() for item in GENERAL_ASPECTS]


EDUTEC_NOTE = (
    "Adapted for this demo from the EduTec Assessment Rubrics V2.1 (2021). "
    "The main section weights follow that reference; some subcriterion weights "
    "are an illustrative breakdown and must be confirmed with the supervisor. "
    "Choose the profile by project approach, not degree level."
)

RUBRICS = [
    RUBRIC,
    {
        "name": "Research-driven work",
        "band_style": "academic",
        "description": (
            "100-point profile for a research paper or research-driven thesis. "
            "It assesses general aspects (30), literature/theory/research questions (30), "
            "and research (40). " + EDUTEC_NOTE
        ),
        "criteria": general_aspects()
        + [
            {
                "category": "Literature, theory & research questions",
                "title": "Literature review",
                "max_points": 10,
                "description": "Coverage, relevance, and critical synthesis of related work.",
            },
            {
                "category": "Literature, theory & research questions",
                "title": "Theoretical framework",
                "max_points": 10,
                "description": "Selection and coherent use of concepts and theoretical foundations.",
            },
            {
                "category": "Literature, theory & research questions",
                "title": "Research questions",
                "max_points": 10,
                "description": "Clarity, focus, and alignment of the research questions with the topic.",
            },
            {
                "category": "Research",
                "title": "Research design and methods",
                "max_points": 10,
                "description": "Suitability and explanation of the research design and methods.",
            },
            {
                "category": "Research",
                "title": "Data collection",
                "max_points": 10,
                "description": "Quality and transparency of the data collection process.",
            },
            {
                "category": "Research",
                "title": "Analysis",
                "max_points": 10,
                "description": "Appropriateness and clarity of the analysis.",
            },
            {
                "category": "Research",
                "title": "Discussion and conclusions",
                "max_points": 10,
                "description": "Interpretation of findings, limitations, and answers to the research questions.",
            },
        ],
    },
    {
        "name": "Design-driven thesis",
        "band_style": "academic",
        "description": (
            "100-point profile for a thesis whose primary outcome is a developed system: "
            "general aspects (30) and system development (70). " + EDUTEC_NOTE
        ),
        "criteria": general_aspects()
        + [
            {
                "category": "System development",
                "title": "Requirements analysis",
                "max_points": 20,
                "description": "Identification, analysis, and prioritization of system requirements.",
            },
            {
                "category": "System development",
                "title": "System design",
                "max_points": 20,
                "description": "Coherent architecture and design decisions connected to requirements.",
            },
            {
                "category": "System development",
                "title": "Implementation",
                "max_points": 30,
                "description": "Completeness, quality, and documentation of the implemented system.",
            },
        ],
    },
    {
        "name": "Design-driven thesis with small evaluation",
        "band_style": "academic",
        "description": (
            "100-point profile for a development thesis with a limited evaluation: "
            "general aspects (30), system development (50), and evaluation (20). "
            + EDUTEC_NOTE
        ),
        "criteria": general_aspects()
        + [
            {
                "category": "System development",
                "title": "Requirements analysis",
                "max_points": 15,
                "description": "Identification, analysis, and prioritization of system requirements.",
            },
            {
                "category": "System development",
                "title": "System design",
                "max_points": 15,
                "description": "Coherent architecture and design decisions connected to requirements.",
            },
            {
                "category": "System development",
                "title": "Implementation",
                "max_points": 20,
                "description": "Completeness, quality, and documentation of the implemented system.",
            },
            {
                "category": "Evaluation",
                "title": "Evaluation design",
                "max_points": 10,
                "description": "Clear evaluation goals, suitable method, and appropriate participants or data.",
            },
            {
                "category": "Evaluation",
                "title": "Evaluation results and discussion",
                "max_points": 10,
                "description": "Analysis of the evaluation results, limitations, and implications.",
            },
        ],
    },
]

DEMO_SCORES = {
    "Introduction": (4, "The problem and motivation are clear, with scope stated."),
    "Project overview & objectives": (4, "The target users and deliverables are identified."),
    "System requirements": (4, "Main functional and non-functional requirements are covered."),
    "Core functionality & feature implementation": (8.5, "The main workflow is demonstrated; a few details need refinement."),
    "System design": (4, "Architecture is explained and technology choices are justified."),
    "Results, challenges & discussion": (4, "Results are connected to the objectives and challenges are discussed."),
    "Outlook": (4, "Limitations and next steps are stated."),
    "Feature completeness & working software": (8.5, "The central grading workflow is functional."),
    "UI design & usability": (7, "The interface is clear and works across common screen sizes."),
    "Code quality & documentation": (3.5, "The code is organized and the main setup steps are documented."),
    "Containerized DevOps": (5, "The Docker Compose setup starts the application and persists its data."),
    "Testing & reliability": (1.5, "Core validation paths have focused tests."),
}
