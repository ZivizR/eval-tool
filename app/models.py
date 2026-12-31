from datetime import datetime, timezone

from decimal import Decimal

from sqlalchemy import DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    display_name: Mapped[str] = mapped_column(String(120))


class Student(Base):
    __tablename__ = "students"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    matriculation_number: Mapped[str] = mapped_column(String(40), unique=True)
    email: Mapped[str] = mapped_column(String(160), default="")
    program: Mapped[str] = mapped_column(String(160), default="")

    submissions: Mapped[list["Submission"]] = relationship(back_populates="student")


class Submission(Base):
    __tablename__ = "submissions"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("students.id"))
    title: Mapped[str] = mapped_column(String(240))
    course: Mapped[str] = mapped_column(String(160), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    student: Mapped[Student] = relationship(back_populates="submissions")
    assessments: Mapped[list["Assessment"]] = relationship(back_populates="submission")


class Rubric(Base):
    __tablename__ = "rubrics"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default="")
    source: Mapped[str] = mapped_column(String(40), default="manual")

    criteria: Mapped[list["Criterion"]] = relationship(
        back_populates="rubric",
        cascade="all, delete-orphan",
        order_by="Criterion.position",
    )
    work_types: Mapped[list["RubricWorkType"]] = relationship(
        back_populates="rubric",
        cascade="all, delete-orphan",
        order_by="RubricWorkType.work_type",
    )


class RubricWorkType(Base):
    __tablename__ = "rubric_work_types"

    rubric_id: Mapped[int] = mapped_column(ForeignKey("rubrics.id"), primary_key=True)
    work_type: Mapped[str] = mapped_column(String(80), primary_key=True)

    rubric: Mapped[Rubric] = relationship(back_populates="work_types")


class Criterion(Base):
    __tablename__ = "criteria"

    id: Mapped[int] = mapped_column(primary_key=True)
    rubric_id: Mapped[int] = mapped_column(ForeignKey("rubrics.id"))
    title: Mapped[str] = mapped_column(String(200))
    category: Mapped[str] = mapped_column(String(80), default="Report")
    description: Mapped[str] = mapped_column(Text, default="")
    max_points: Mapped[int] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer, default=0)

    rubric: Mapped[Rubric] = relationship(back_populates="criteria")
    bands: Mapped[list["Band"]] = relationship(
        back_populates="criterion",
        cascade="all, delete-orphan",
        order_by="Band.max_points",
    )


class Band(Base):
    __tablename__ = "bands"

    id: Mapped[int] = mapped_column(primary_key=True)
    criterion_id: Mapped[int] = mapped_column(ForeignKey("criteria.id"))
    label: Mapped[str] = mapped_column(String(40))
    min_points: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    max_points: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    description: Mapped[str] = mapped_column(Text)

    criterion: Mapped[Criterion] = relationship(back_populates="bands")


class Assessment(Base):
    __tablename__ = "assessments"
    __table_args__ = (UniqueConstraint("submission_id", "rubric_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    submission_id: Mapped[int] = mapped_column(ForeignKey("submissions.id"))
    rubric_id: Mapped[int] = mapped_column(ForeignKey("rubrics.id"))
    grader_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    overall_comment: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    submission: Mapped[Submission] = relationship(back_populates="assessments")
    rubric: Mapped[Rubric] = relationship()
    grader: Mapped[User] = relationship()
    scores: Mapped[list["Score"]] = relationship(
        back_populates="assessment", cascade="all, delete-orphan"
    )


class Score(Base):
    __tablename__ = "scores"
    __table_args__ = (UniqueConstraint("assessment_id", "criterion_id"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    assessment_id: Mapped[int] = mapped_column(ForeignKey("assessments.id"))
    criterion_id: Mapped[int] = mapped_column(ForeignKey("criteria.id"))
    points: Mapped[Decimal] = mapped_column(Numeric(6, 2))
    comment: Mapped[str] = mapped_column(Text, default="")
    guidance_label: Mapped[str | None] = mapped_column(String(40), nullable=True)
    guidance_description: Mapped[str | None] = mapped_column(Text, nullable=True)

    assessment: Mapped[Assessment] = relationship(back_populates="scores")
    criterion: Mapped[Criterion] = relationship()
