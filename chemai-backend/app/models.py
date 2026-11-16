"""ChemAI SQLAlchemy models. Source: 产品设计/33 + current requested scope.

ExamPaper describes a reusable paper; ExamRecord is ONE student's ONE attempt.
JSON fields use schemas in json_schemas.py. They must be replaced when changed.
All credentials belong to Account; Parent never stores a second password hash.
"""

from datetime import datetime
from decimal import Decimal
from enum import StrEnum

from sqlalchemy import (
    Boolean, CheckConstraint, Enum, ForeignKey, ForeignKeyConstraint, Integer,
    Numeric, String, Text, UniqueConstraint, event, inspect, select, func, insert, update, JSON,
)
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship, validates

from .database import Base, UTCDateTime, utcnow
from .ocr_document import VisualContent
from .json_schemas import (
    AuditReport, BarrierProfile, LearningPlan, Option, QuestionSnapshot,
    QuestionStats, ReviewEntry, SchemaJSON, WeakKnowledgePoint, DiagnosisProfile,
)


class Role(StrEnum):
    TEACHER = "teacher"
    STUDENT = "student"
    PARENT = "parent"


class AccountStatus(StrEnum):
    ACTIVE = "active"
    DISABLED = "disabled"


class TeacherStatus(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class BarrierType(StrEnum):
    CONCEPT = "concept"
    READING = "reading"
    EXPRESSION = "expression"


class RecordType(StrEnum):
    MONTHLY = "monthly"
    PRACTICE = "practice"
    HOMEWORK = "homework"


class QuestionSource(StrEnum):
    AI = "ai"
    MANUAL = "manual"
    DAILY_PRACTICE = "daily_practice"
    OCR = "ocr"


class AuditStatus(StrEnum):
    PASSED = "passed"
    WARNING = "warning"
    BLOCKED = "blocked"


class Difficulty(StrEnum):
    EASY = "easy"
    MEDIUM = "medium"
    HARD = "hard"
    COMPETITION = "competition"


class QuestionType(StrEnum):
    CHOICE = "choice"
    FILL_BLANK = "fill_blank"
    CALCULATION = "calculation"
    EXPERIMENT = "experiment"


class BindingStatus(StrEnum):
    PENDING = "pending"
    ACTIVE = "active"
    INACTIVE = "inactive"


class ParentRelation(StrEnum):
    FATHER = "father"
    MOTHER = "mother"
    OTHER = "other"


class ReviewStatus(StrEnum):
    PENDING = "pending"
    OVERDUE = "overdue"
    DONE = "done"


def enum_type(cls):
    return Enum(cls, values_callable=lambda items: [x.value for x in items],
                native_enum=False, create_constraint=True, validate_strings=True,
                name=cls.__name__.lower())


def fk(target):
    return ForeignKey(target, ondelete="RESTRICT")


def same_school(local, remote, table):
    return ForeignKeyConstraint([local, "school_id"], [f"{table}.{remote}", f"{table}.school_id"], ondelete="RESTRICT")


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow, onupdate=utcnow)


class School(TimestampMixin, Base):
    __tablename__ = "schools"
    school_id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    region: Mapped[str | None] = mapped_column(String(100))
    address: Mapped[str | None] = mapped_column(String(300))
    phone: Mapped[str | None] = mapped_column(String(30))
    current_term: Mapped[str | None] = mapped_column(String(40))
    grades: Mapped[list["Grade"]] = relationship(back_populates="school", passive_deletes="all")
    teachers: Mapped[list["Teacher"]] = relationship(back_populates="school", passive_deletes="all")


class Grade(TimestampMixin, Base):
    __tablename__ = "grades"
    __table_args__ = (UniqueConstraint("school_id", "name", "year"), UniqueConstraint("grade_id", "school_id"))
    grade_id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(fk("schools.school_id"), index=True)
    name: Mapped[str] = mapped_column(String(50))
    year: Mapped[int] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    school: Mapped[School] = relationship(back_populates="grades")
    classes: Mapped[list["Class"]] = relationship(back_populates="grade", passive_deletes="all")


class Class(TimestampMixin, Base):
    __tablename__ = "classes"
    __table_args__ = (same_school("grade_id", "grade_id", "grades"),
                      UniqueConstraint("class_id", "school_id"), UniqueConstraint("grade_id", "name"))
    class_id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(fk("schools.school_id"), index=True)
    grade_id: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(80))
    stage: Mapped[str] = mapped_column(String(20), default="高中")
    subject: Mapped[str] = mapped_column(String(30), default="化学")
    grade: Mapped[Grade] = relationship(back_populates="classes")
    students: Mapped[list["Student"]] = relationship(back_populates="classroom", passive_deletes="all")
    teaching_assignments: Mapped[list["TeacherClassSubject"]] = relationship(back_populates="classroom", passive_deletes="all", overlaps="teacher,teaching_assignments")


class Teacher(TimestampMixin, Base):
    __tablename__ = "teachers"
    __table_args__ = (UniqueConstraint("teacher_id", "school_id"),)
    teacher_id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(fk("schools.school_id"), index=True)
    display_name: Mapped[str] = mapped_column(String(80))
    phone: Mapped[str | None] = mapped_column(String(30))
    status: Mapped[TeacherStatus] = mapped_column(enum_type(TeacherStatus), default=TeacherStatus.PENDING)
    school: Mapped[School] = relationship(back_populates="teachers")
    teaching_assignments: Mapped[list["TeacherClassSubject"]] = relationship(back_populates="teacher", passive_deletes="all", overlaps="classroom,teaching_assignments")
    account: Mapped["Account | None"] = relationship(back_populates="teacher", passive_deletes="all")


class TeacherClassSubject(TimestampMixin, Base):
    __tablename__ = "teacher_class_subject"
    __table_args__ = (same_school("teacher_id", "teacher_id", "teachers"),
                      same_school("class_id", "class_id", "classes"), UniqueConstraint("teacher_id", "class_id", "subject"))
    id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(Integer)
    teacher_id: Mapped[int] = mapped_column(Integer, index=True)
    class_id: Mapped[int] = mapped_column(Integer, index=True)
    subject: Mapped[str] = mapped_column(String(30), default="化学")
    is_class_teacher: Mapped[bool] = mapped_column(Boolean, default=False)
    teacher: Mapped[Teacher] = relationship(back_populates="teaching_assignments", overlaps="classroom,teaching_assignments")
    classroom: Mapped[Class] = relationship(back_populates="teaching_assignments", overlaps="teacher,teaching_assignments")


class Student(TimestampMixin, Base):
    __tablename__ = "students"
    __table_args__ = (same_school("class_id", "class_id", "classes"),
                      UniqueConstraint("school_id", "student_number"),
                      UniqueConstraint("student_id", "school_id", name="uq_students_student_id_school_id"),
                      UniqueConstraint("student_id", "class_id", name="uq_students_student_id_class_id"),
                      CheckConstraint("exercises_completed >= 0", name="exercise_count"))
    student_id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(Integer, index=True)
    class_id: Mapped[int] = mapped_column(Integer, index=True)
    student_number: Mapped[str] = mapped_column(String(50))
    display_name: Mapped[str] = mapped_column(String(80), comment="学生化名，不采集真实姓名")
    barrier_profile: Mapped[dict | None] = mapped_column(SchemaJSON(BarrierProfile))
    profile_updated_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    diagnosis_profile: Mapped[dict | None] = mapped_column(SchemaJSON(DiagnosisProfile))
    diagnosis_revision: Mapped[int] = mapped_column(default=0, server_default="0")
    diagnosis_origin: Mapped[str] = mapped_column(String(20), default="legacy", server_default="legacy")
    exercises_completed: Mapped[int] = mapped_column(default=0)
    last_practice_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    bind_code: Mapped[str | None] = mapped_column(String(6), unique=True)
    current_plan: Mapped[dict | None] = mapped_column(SchemaJSON(LearningPlan))
    classroom: Mapped[Class] = relationship(back_populates="students")
    account: Mapped["Account | None"] = relationship(back_populates="student", passive_deletes="all")
    parent_bindings: Mapped[list["StudentParentBinding"]] = relationship(back_populates="student", passive_deletes="all")
    exam_records: Mapped[list["ExamRecord"]] = relationship(back_populates="student", passive_deletes="all", overlaps="paper,records")

    @validates("bind_code")
    def validate_code(self, key, value):
        if value is not None and (len(value) != 6 or not value.isascii() or not value.isdigit()):
            raise ValueError("绑定码必须为 6 位数字")
        return value


class Parent(TimestampMixin, Base):
    __tablename__ = "parents"
    parent_id: Mapped[int] = mapped_column(primary_key=True)
    display_name: Mapped[str] = mapped_column(String(80))
    phone: Mapped[str | None] = mapped_column(String(30))
    email: Mapped[str | None] = mapped_column(String(254))
    account: Mapped["Account | None"] = relationship(back_populates="parent", passive_deletes="all")
    student_bindings: Mapped[list["StudentParentBinding"]] = relationship(back_populates="parent", passive_deletes="all")


class Account(TimestampMixin, Base):
    __tablename__ = "accounts"
    __table_args__ = (CheckConstraint(
        "(role='teacher' AND teacher_id IS NOT NULL AND student_id IS NULL AND parent_id IS NULL) OR "
        "(role='student' AND student_id IS NOT NULL AND teacher_id IS NULL AND parent_id IS NULL) OR "
        "(role='parent' AND parent_id IS NOT NULL AND teacher_id IS NULL AND student_id IS NULL)", name="role_profile"),)
    account_id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(100), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    token_version: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    role: Mapped[Role] = mapped_column(enum_type(Role))
    status: Mapped[AccountStatus] = mapped_column(enum_type(AccountStatus), default=AccountStatus.ACTIVE)
    teacher_id: Mapped[int | None] = mapped_column(fk("teachers.teacher_id"), unique=True)
    student_id: Mapped[int | None] = mapped_column(fk("students.student_id"), unique=True)
    parent_id: Mapped[int | None] = mapped_column(fk("parents.parent_id"), unique=True)
    teacher: Mapped[Teacher | None] = relationship(back_populates="account")
    student: Mapped[Student | None] = relationship(back_populates="account")
    parent: Mapped[Parent | None] = relationship(back_populates="account")

    @validates("username")
    def normalize_username(self, key, value):
        value = value.strip().casefold()
        if not value:
            raise ValueError("登录名不能为空")
        return value


class StudentParentBinding(TimestampMixin, Base):
    __tablename__ = "student_parent_bindings"
    access_epoch: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    __table_args__ = (CheckConstraint("access_epoch >= 0", name="binding_access_epoch"), UniqueConstraint("student_id", "parent_id"),)
    binding_id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(fk("students.student_id"), index=True)
    parent_id: Mapped[int] = mapped_column(fk("parents.parent_id"), index=True)
    relation: Mapped[ParentRelation] = mapped_column(enum_type(ParentRelation), default=ParentRelation.OTHER)
    status: Mapped[BindingStatus] = mapped_column(enum_type(BindingStatus), default=BindingStatus.PENDING)
    student: Mapped[Student] = relationship(back_populates="parent_bindings")
    parent: Mapped[Parent] = relationship(back_populates="student_bindings")


class ExamBank(TimestampMixin, Base):
    __tablename__ = "exam_banks"
    __table_args__ = (same_school("teacher_id", "teacher_id", "teachers"), UniqueConstraint("bank_id", "school_id"),
                      UniqueConstraint("bank_id", "teacher_id", "school_id", name="uq_exam_banks_owner"))
    bank_id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(Integer, index=True)
    teacher_id: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(Text)
    region: Mapped[str | None] = mapped_column(String(100))
    year: Mapped[int | None] = mapped_column(Integer)
    is_system: Mapped[bool] = mapped_column(Boolean, default=False, server_default="0")
    order_version: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    teacher: Mapped[Teacher] = relationship()
    questions: Mapped[list["Question"]] = relationship(back_populates="bank", passive_deletes="all")


class Question(TimestampMixin, Base):
    __tablename__ = "questions"
    __table_args__ = (same_school("bank_id", "bank_id", "exam_banks"), same_school("teacher_id", "teacher_id", "teachers"),
                      UniqueConstraint("question_id", "school_id"),
                      UniqueConstraint("question_id", "teacher_id", "school_id", name="uq_questions_owner"))
    question_id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(Integer, index=True)
    bank_id: Mapped[int | None] = mapped_column(Integer, index=True)
    teacher_id: Mapped[int] = mapped_column(Integer, index=True)
    content: Mapped[str] = mapped_column(Text)
    visual_content: Mapped[dict] = mapped_column(SchemaJSON(VisualContent), default=lambda: {'blocks': []}, server_default='{"blocks": []}')
    question_type: Mapped[QuestionType] = mapped_column(enum_type(QuestionType))
    options: Mapped[list | None] = mapped_column(SchemaJSON(list[Option]))
    answer: Mapped[str] = mapped_column(Text)
    analysis: Mapped[str | None] = mapped_column(Text)
    knowledge_points: Mapped[list] = mapped_column(SchemaJSON(list[str]), default=list)
    difficulty: Mapped[Difficulty] = mapped_column(enum_type(Difficulty), default=Difficulty.MEDIUM)
    source: Mapped[QuestionSource] = mapped_column(enum_type(QuestionSource), default=QuestionSource.MANUAL)
    audit_status: Mapped[AuditStatus] = mapped_column(enum_type(AuditStatus), default=AuditStatus.BLOCKED)
    audit_report: Mapped[dict | None] = mapped_column(SchemaJSON(AuditReport))
    bank: Mapped[ExamBank] = relationship(back_populates="questions")


class ExamBankQuestion(Base):
    __tablename__ = "exam_bank_questions"
    __table_args__ = (
        UniqueConstraint("bank_id", "question_id", name="uq_exam_bank_questions_member"),
        ForeignKeyConstraint(["bank_id", "teacher_id", "school_id"],
                             ["exam_banks.bank_id", "exam_banks.teacher_id", "exam_banks.school_id"], ondelete="CASCADE"),
        ForeignKeyConstraint(["question_id", "teacher_id", "school_id"],
                             ["questions.question_id", "questions.teacher_id", "questions.school_id"], ondelete="CASCADE"),
        CheckConstraint("position >= 0", name="member_position"),
    )
    item_id: Mapped[int] = mapped_column(primary_key=True)
    bank_id: Mapped[int] = mapped_column(Integer, index=True)
    question_id: Mapped[int] = mapped_column(Integer, index=True)
    teacher_id: Mapped[int] = mapped_column(Integer)
    school_id: Mapped[int] = mapped_column(Integer)
    position: Mapped[int] = mapped_column(Integer, default=0)
    added_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class ExamBankShare(Base):
    __tablename__ = "exam_bank_shares"
    __table_args__ = (
        UniqueConstraint("bank_id", "teacher_id", name="uq_exam_bank_shares_recipient"),
        ForeignKeyConstraint(["bank_id", "school_id"], ["exam_banks.bank_id", "exam_banks.school_id"], ondelete="CASCADE"),
        same_school("teacher_id", "teacher_id", "teachers"),
    )
    share_id: Mapped[int] = mapped_column(primary_key=True)
    bank_id: Mapped[int] = mapped_column(Integer, index=True)
    teacher_id: Mapped[int] = mapped_column(Integer, index=True)
    school_id: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


@event.listens_for(Session, "after_flush")
def initial_question_membership(session, flush_context):
    """Keep the legacy Question(bank=...) creation entry point consistent."""
    connection = session.connection()
    for question in session.new:
        if isinstance(question, Question) and question.bank_id is not None:
            position = connection.scalar(select(func.max(ExamBankQuestion.position)).where(
                ExamBankQuestion.bank_id == question.bank_id))
            connection.execute(insert(ExamBankQuestion).values(
                bank_id=question.bank_id, question_id=question.question_id, teacher_id=question.teacher_id,
                school_id=question.school_id, position=0 if position is None else position + 1,
                added_at=question.created_at))
            connection.execute(update(ExamBank).where(ExamBank.bank_id == question.bank_id).values(
                order_version=ExamBank.order_version + 1))


class ExamPaper(TimestampMixin, Base):
    __tablename__ = "exam_papers"
    __table_args__ = (same_school("class_id", "class_id", "classes"), same_school("teacher_id", "teacher_id", "teachers"),
                      UniqueConstraint("paper_id", "school_id", name="uq_exam_papers_paper_id_school_id"),
                      UniqueConstraint("paper_id", "class_id", name="uq_exam_papers_paper_id_class_id"))
    paper_id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(Integer, index=True)
    class_id: Mapped[int] = mapped_column(Integer, index=True)
    teacher_id: Mapped[int] = mapped_column(Integer, index=True)
    name: Mapped[str] = mapped_column(String(200))
    type: Mapped[RecordType] = mapped_column(enum_type(RecordType), default=RecordType.MONTHLY)
    question_stats: Mapped[dict | None] = mapped_column(SchemaJSON(QuestionStats))
    classroom: Mapped[Class] = relationship(overlaps="teacher")
    teacher: Mapped[Teacher] = relationship(overlaps="classroom")
    items: Mapped[list["ExamPaperQuestion"]] = relationship(back_populates="paper", order_by="ExamPaperQuestion.sort_order", passive_deletes="all", overlaps="question")
    records: Mapped[list["ExamRecord"]] = relationship(back_populates="paper", passive_deletes="all", overlaps="student,exam_records")


class ExamPaperQuestion(TimestampMixin, Base):
    __tablename__ = "exam_paper_questions"
    __table_args__ = (same_school("paper_id", "paper_id", "exam_papers"), same_school("question_id", "question_id", "questions"),
                      UniqueConstraint("item_id", "paper_id"),
                      UniqueConstraint("paper_id", "question_id", name="uq_exam_paper_questions_paper_id_question_id"),
                      UniqueConstraint("paper_id", "sort_order", name="uq_exam_paper_questions_paper_id_sort_order"),
                      CheckConstraint("sort_order >= 0", name="sort_order"),
                      CheckConstraint("max_score > 0", name="max_score"))
    item_id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(Integer)
    paper_id: Mapped[int] = mapped_column(Integer, index=True)
    question_id: Mapped[int] = mapped_column(Integer, index=True)
    sort_order: Mapped[int] = mapped_column(Integer)
    max_score: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    snapshot: Mapped[dict] = mapped_column(SchemaJSON(QuestionSnapshot))
    paper: Mapped[ExamPaper] = relationship(back_populates="items", overlaps="question")
    question: Mapped[Question] = relationship(overlaps="paper,items")


class ExamRecord(TimestampMixin, Base):
    __tablename__ = "exam_records"
    __table_args__ = (
        ForeignKeyConstraint(["student_id", "class_id"], ["students.student_id", "students.class_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["paper_id", "class_id"], ["exam_papers.paper_id", "exam_papers.class_id"], ondelete="RESTRICT"),
        UniqueConstraint("record_id", "paper_id"), UniqueConstraint("student_id", "paper_id", "attempt_number"),
        CheckConstraint("attempt_number >= 1", name="attempt_number"),
    )
    record_id: Mapped[int] = mapped_column(primary_key=True)
    class_id: Mapped[int] = mapped_column(Integer, index=True)
    student_id: Mapped[int] = mapped_column(Integer, index=True)
    paper_id: Mapped[int] = mapped_column(Integer, index=True)
    attempt_number: Mapped[int] = mapped_column(Integer, default=1)
    taken_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    student: Mapped[Student] = relationship(back_populates="exam_records", overlaps="paper,records")
    paper: Mapped[ExamPaper] = relationship(back_populates="records", overlaps="student,exam_records")
    answers: Mapped[list["StudentAnswer"]] = relationship(back_populates="record", passive_deletes="all", overlaps="paper_question")

    @property
    def total_score(self) -> Decimal:
        """Derived from persisted item scores, avoiding a drifting cached total."""
        return sum((answer.score for answer in self.answers), Decimal("0"))


class StudentAnswer(TimestampMixin, Base):
    __tablename__ = "student_answers"
    __table_args__ = (
        ForeignKeyConstraint(["record_id", "paper_id"], ["exam_records.record_id", "exam_records.paper_id"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["item_id", "paper_id"], ["exam_paper_questions.item_id", "exam_paper_questions.paper_id"], ondelete="RESTRICT"),
        UniqueConstraint("record_id", "item_id"), CheckConstraint("score >= 0", name="score"),
        CheckConstraint("consecutive_correct >= 0 AND consecutive_errors >= 0", name="answer_counts"),
    )
    answer_id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(Integer, index=True)
    paper_id: Mapped[int] = mapped_column(Integer)
    item_id: Mapped[int] = mapped_column(Integer, index=True)
    student_answer: Mapped[str] = mapped_column(Text)
    is_correct: Mapped[bool] = mapped_column(Boolean)
    score: Mapped[Decimal] = mapped_column(Numeric(8, 2))
    barrier_type: Mapped[BarrierType | None] = mapped_column(enum_type(BarrierType))
    consecutive_correct: Mapped[int] = mapped_column(default=0)
    consecutive_errors: Mapped[int] = mapped_column(default=0)
    record: Mapped[ExamRecord] = relationship(back_populates="answers", overlaps="paper_question")
    paper_question: Mapped[ExamPaperQuestion] = relationship(overlaps="record,answers")


class Diagnosis(TimestampMixin, Base):
    __tablename__ = "diagnoses"
    diagnosis_id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(fk("students.student_id"), index=True)
    record_id: Mapped[int | None] = mapped_column(fk("exam_records.record_id"), index=True)
    weak_knowledge_points: Mapped[list] = mapped_column(SchemaJSON(list[WeakKnowledgePoint]), default=list)
    suggestions: Mapped[list] = mapped_column(SchemaJSON(list[str]), default=list)
    barrier_profile: Mapped[dict | None] = mapped_column(SchemaJSON(BarrierProfile))
    student: Mapped[Student] = relationship()
    record: Mapped[ExamRecord | None] = relationship()


class AnswerDiagnosis(TimestampMixin, Base):
    __tablename__ = "answer_diagnoses"
    diagnosis_id: Mapped[int] = mapped_column(primary_key=True)
    answer_id: Mapped[int] = mapped_column(fk("student_answers.answer_id"), unique=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    result: Mapped[dict] = mapped_column(JSON(none_as_null=True))


class DiagnosisJob(TimestampMixin, Base):
    __tablename__ = "diagnosis_jobs"
    __table_args__ = (UniqueConstraint("record_id", "fingerprint", name="uq_diagnosis_jobs_source"),
                      CheckConstraint("processed_count >= 0 AND total_count >= 0", name="diagnosis_job_counts"))
    job_id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[int] = mapped_column(fk("exam_records.record_id"))
    fingerprint: Mapped[str] = mapped_column(String(64))
    state: Mapped[str] = mapped_column(String(20), default="pending")
    token: Mapped[str | None] = mapped_column(String(64))
    lease_until: Mapped[datetime | None] = mapped_column(UTCDateTime())
    profile_revision: Mapped[int] = mapped_column(Integer, default=0)
    processed_count: Mapped[int] = mapped_column(Integer, default=0)
    total_count: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str | None] = mapped_column(String(100))


class DiagnosisConfig(TimestampMixin, Base):
    __tablename__ = "diagnosis_configs"
    config_id: Mapped[int] = mapped_column(primary_key=True)
    teacher_id: Mapped[int] = mapped_column(fk("teachers.teacher_id"), unique=True)
    thresholds: Mapped[dict] = mapped_column(JSON(none_as_null=True))


class DiagnosisEvent(Base):
    __tablename__ = "diagnosis_events"
    event_id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int | None] = mapped_column(fk("students.student_id"))
    teacher_id: Mapped[int] = mapped_column(fk("teachers.teacher_id"))
    kind: Mapped[str] = mapped_column(String(40))
    detail: Mapped[dict] = mapped_column(JSON(none_as_null=True))
    created_at: Mapped[datetime] = mapped_column(UTCDateTime(), default=utcnow)


class WrongBook(TimestampMixin, Base):
    __tablename__ = "wrong_books"
    __table_args__ = (same_school("student_id", "student_id", "students"), same_school("question_id", "question_id", "questions"),
                      UniqueConstraint("student_id", "question_id"), CheckConstraint("error_count >= 1 OR (error_count = 0 AND is_mastered = 1)", name="error_count"))
    wrong_id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(Integer)
    student_id: Mapped[int] = mapped_column(Integer, index=True)
    question_id: Mapped[int] = mapped_column(Integer, index=True)
    first_answer_id: Mapped[int | None] = mapped_column(fk("student_answers.answer_id"))
    first_practice_answer_id: Mapped[int | None] = mapped_column(fk("practice_answers.answer_id"))
    historical_error_count: Mapped[int | None] = mapped_column(Integer)
    error_count: Mapped[int] = mapped_column(default=1)
    is_mastered: Mapped[bool] = mapped_column(Boolean, default=False)
    notes: Mapped[str | None] = mapped_column(Text)
    student: Mapped[Student] = relationship(overlaps="question")
    question: Mapped[Question] = relationship(overlaps="student")
    first_answer: Mapped[StudentAnswer | None] = relationship()
    review_plan: Mapped["ReviewPlan | None"] = relationship(back_populates="wrong_entry", passive_deletes="all")


class ReviewPlan(TimestampMixin, Base):
    __tablename__ = "review_plans"
    __table_args__ = (CheckConstraint("review_level BETWEEN 0 AND 5", name="review_level"),
                      CheckConstraint("consecutive_correct >= 0 AND consecutive_errors >= 0", name="review_counts"),
                      CheckConstraint("(status = 'done' AND review_level = 5 AND next_review_at IS NULL) OR "
                                      "(status IN ('pending','overdue') AND review_level < 5 AND next_review_at IS NOT NULL)", name="review_state"))
    plan_id: Mapped[int] = mapped_column(primary_key=True)
    wrong_id: Mapped[int] = mapped_column(fk("wrong_books.wrong_id"), unique=True)
    review_level: Mapped[int] = mapped_column(default=0)
    status: Mapped[ReviewStatus] = mapped_column(enum_type(ReviewStatus), default=ReviewStatus.PENDING)
    first_review_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    next_review_at: Mapped[datetime | None] = mapped_column(UTCDateTime(), index=True)
    completed_at: Mapped[datetime | None] = mapped_column(UTCDateTime())
    consecutive_correct: Mapped[int] = mapped_column(default=0)
    consecutive_errors: Mapped[int] = mapped_column(default=0)
    history: Mapped[list] = mapped_column(SchemaJSON(list[ReviewEntry]), default=list)
    revision: Mapped[int] = mapped_column(default=0)
    cycle: Mapped[int] = mapped_column(default=0)
    mastery_source: Mapped[str | None] = mapped_column(String(30))
    mastery_source_id: Mapped[str | None] = mapped_column(String(100))
    baseline: Mapped[dict] = mapped_column(JSON, default=dict)
    wrong_entry: Mapped[WrongBook] = relationship(back_populates="review_plan")


def related(session, obj, name, id_name, model):
    """Honor direct FK edits even when an old relationship is already loaded."""
    state = inspect(obj)
    identity = getattr(obj, id_name)
    if state.attrs[id_name].history.has_changes() and not state.attrs[name].history.has_changes():
        return session.get(model, identity) if identity is not None else None
    value = getattr(obj, name)
    return value if value is not None else (session.get(model, identity) if identity is not None else None)


@event.listens_for(Session, "before_flush")
def validate_domain(session, flush_context, instances):
    """Validate cross-row rules that cannot be expressed as SQLite CHECKs.

    Normal ORM flushes use this guard. Core/bulk SQL bypasses ORM events and is
    not a supported domain write entry point for these cross-row rules.
    """
    for obj in session.new.union(session.dirty):
        if obj in session.deleted:
            continue
        if isinstance(obj, Question):
            bank = related(session, obj, "bank", "bank_id", ExamBank)
            if obj.teacher_id is None and bank is not None:
                obj.teacher_id = bank.teacher_id or (bank.teacher.teacher_id if bank.teacher else None)
            if bank is not None and obj.teacher_id != (bank.teacher_id or (bank.teacher.teacher_id if bank.teacher else None)):
                raise ValueError("题目和题库必须属于同一教师")
            if obj.question_type == QuestionType.CHOICE:
                labels = [x["label"] for x in (obj.options or [])]
                if sorted(labels) != ["A", "B", "C", "D"]:
                    raise ValueError("选择题必须包含 A/B/C/D 四个不同选项")
            elif obj.options:
                raise ValueError("非选择题不能设置选择题选项")
        if isinstance(obj, StudentAnswer):
            item = related(session, obj, "paper_question", "item_id", ExamPaperQuestion)
            if item is None or Decimal(str(obj.score)) > item.max_score:
                raise ValueError("作答得分不能超过题目满分")
        if isinstance(obj, Diagnosis):
            record = related(session, obj, "record", "record_id", ExamRecord)
            student = related(session, obj, "student", "student_id", Student)
            if record is not None and related(session, record, "student", "student_id", Student) is not student:
                raise ValueError("诊断考试记录必须属于同一学生")
        if isinstance(obj, WrongBook) and (obj.first_answer or obj.first_answer_id):
            answer = related(session, obj, "first_answer", "first_answer_id", StudentAnswer)
            if answer is None:
                raise ValueError("错题作答来源不存在")
            record = related(session, answer, "record", "record_id", ExamRecord)
            item = related(session, answer, "paper_question", "item_id", ExamPaperQuestion)
            student = related(session, obj, "student", "student_id", Student)
            question = related(session, obj, "question", "question_id", Question)
            if (record is None or item is None or related(session, record, "student", "student_id", Student) is not student
                    or related(session, item, "question", "question_id", Question) is not question or answer.is_correct):
                raise ValueError("错题来源必须是该学生对该题的错误作答")

# Register the independent practice domain for migrations and metadata.
from . import practice_models  # noqa: E402,F401
from . import review_models  # noqa: E402,F401
from . import analytics_models  # noqa: E402,F401
from . import ocr_models  # noqa: E402,F401
from . import student_models  # noqa: E402,F401

from . import parent_models  # noqa: E402,F401
from .agent import tool_models  # noqa: E402,F401
from .agent import management_models  # noqa: E402,F401
from .agent import content_models  # noqa: E402,F401

from .services import parent_events  # noqa: E402,F401

from . import teacher_chat_models  # noqa: F401
from . import visual_models  # noqa: F401
