from datetime import timedelta
from decimal import Decimal

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import inspect, select, text, Table, MetaData
from sqlalchemy.orm import defer
from sqlalchemy.exc import IntegrityError, StatementError

from app.database import Base, make_engine, utcnow
from app.models import (
    Account, AuditStatus, Class, Diagnosis, ExamBank, ExamPaper,
    ExamPaperQuestion, ExamRecord, Grade, Parent, Question, QuestionType,
    ReviewPlan, School, Student, StudentAnswer, StudentParentBinding, Teacher,
    TeacherClassSubject, WrongBook,
)
from conftest import migration_config


def organization(session):
    school = School(name="测试学校")
    session.add(school)
    session.flush()
    grade = Grade(school=school, name="高一", year=2026)
    teacher = Teacher(school=school, display_name="教师甲")
    session.add_all([grade, teacher])
    session.flush()
    classroom = Class(grade=grade, name="一班")
    session.add(classroom)
    session.flush()
    student = Student(classroom=classroom, student_number="001", display_name="学生甲")
    session.add_all([student, TeacherClassSubject(teacher=teacher, classroom=classroom)])
    session.flush()
    return school, teacher, classroom, student


def teaching_data(session):
    school, teacher, classroom, student = organization(session)
    bank = ExamBank(school_id=school.school_id, teacher=teacher, name="基础题库")
    session.add(bank)
    session.flush()
    columns = {c['name'] for c in inspect(session.connection()).get_columns('questions')}
    if 'visual_content' not in columns:
        # Historical migration fixtures must write the historical schema, rather
        # than inserting current ORM defaults into a database not upgraded yet.
        table = Table('questions', MetaData(), autoload_with=session.connection())
        values = dict(bank_id=bank.bank_id, school_id=school.school_id, teacher_id=teacher.teacher_id,
                      content='水的化学式？', question_type='fill_blank', answer='H2O', options=None,
                      analysis=None, knowledge_points=['化学式'], difficulty='medium', source='manual',
                      audit_status='passed', audit_report=None,
                      created_at=utcnow(), updated_at=utcnow())
        ident = session.execute(table.insert().values(**{k: v for k, v in values.items() if k in columns})).inserted_primary_key[0]
        question = session.scalar(select(Question).options(*[defer(getattr(Question, c.name))
            for c in Question.__table__.columns if c.name not in columns]).where(Question.question_id == ident))
    else:
        question = Question(bank=bank, content="水的化学式？", question_type=QuestionType.FILL_BLANK,
                            answer="H2O", knowledge_points=["化学式"], audit_status=AuditStatus.PASSED)
    paper = ExamPaper(classroom=classroom, teacher=teacher, name="周测")
    session.add_all([question, paper])
    session.flush()
    item = ExamPaperQuestion(paper=paper, question=question, sort_order=1, max_score=Decimal("5"),
                             snapshot={"content": question.content, "question_type": "fill_blank", "options": None,
                                       "answer": question.answer, "analysis": None, "knowledge_points": ["化学式"]})
    session.add(item)
    session.flush()
    record = ExamRecord(student=student, paper=paper)
    session.add(record)
    session.flush()
    answer = StudentAnswer(record=record, paper_question=item, student_answer="HO", is_correct=False, score=Decimal("1.5"))
    session.add(answer)
    session.flush()
    return school, student, question, paper, item, record, answer


def test_full_learning_chain_and_repeated_exams(session):
    school, student, question, paper, item, record, answer = teaching_data(session)
    parent = Parent(display_name="家长甲")
    session.add(parent)
    session.flush()
    session.add(StudentParentBinding(parent=parent, student=student, status="active"))
    session.add(Account(username=" StudentA ", password_hash="test-hash-only", role="student", student=student))
    session.add(Diagnosis(student=student, record=record, weak_knowledge_points=[{"name": "化学式", "error_rate": 0.8}],
                          suggestions=["复习化学式书写"], barrier_profile={"concept": 0.5, "reading": 0.3, "expression": 0.2}))
    wrong = WrongBook(student=student, question=question, first_answer=answer)
    session.add(wrong)
    session.flush()
    review = ReviewPlan(wrong_entry=wrong, next_review_at=utcnow() + timedelta(days=1),
                        history=[{"level": 0, "reviewed_at": utcnow().isoformat(), "is_correct": False}])
    session.add_all([review, ExamRecord(student=student, paper=paper, attempt_number=2)])
    session.commit()
    session.expire_all()
    stored = session.get(ExamRecord, record.record_id)
    assert stored.total_score == Decimal("1.50")
    assert stored.student.classroom.grade.school.name == "测试学校"
    assert student.account.username == "studenta"
    assert parent.student_bindings[0].student.student_id == student.student_id
    assert review.wrong_entry.first_answer.record.student_id == student.student_id
    assert stored.taken_at.tzinfo is not None
    assert len(student.exam_records) == 2
    assert session.scalars(select(Diagnosis)).one().weak_knowledge_points[0]["name"] == "化学式"


def test_paper_snapshot_survives_source_update(session):
    _, _, question, _, item, _, _ = teaching_data(session)
    question.content = "修改后的题干"
    question.answer = "新答案"
    session.commit()
    session.expire_all()
    assert session.get(ExamPaperQuestion, item.item_id).snapshot["answer"] == "H2O"


@pytest.mark.parametrize("kind", ["student", "teaching", "paper_item"])
def test_cross_school_references_rejected(session, kind):
    _, student, _, paper, _, _, _ = teaching_data(session)
    other = School(name="另一学校")
    session.add(other)
    session.flush()
    if kind == "student":
        student.school_id = other.school_id
    elif kind == "teaching":
        session.add(TeacherClassSubject(school_id=other.school_id, teacher_id=paper.teacher_id, class_id=paper.class_id))
    else:
        bank = ExamBank(school_id=other.school_id, teacher_id=paper.teacher_id, name="非法题库")
        session.add(bank)
    with pytest.raises(IntegrityError):
        session.flush()


def test_cross_class_attempt_rejected(session):
    _, student, _, paper, _, _, _ = teaching_data(session)
    second = Class(grade=student.classroom.grade, name="二班")
    session.add(second)
    session.flush()
    outsider = Student(classroom=second, display_name="学生乙", student_number="002")
    session.add(outsider)
    session.flush()
    session.add(ExamRecord(paper=paper, student=outsider))
    with pytest.raises(IntegrityError):
        session.flush()


@pytest.mark.parametrize("invalid", ["profile", "history", "plan", "stats", "audit", "tags"])
def test_json_contract_rejects_invalid_data(session, invalid):
    _, student, question, paper, _, _, _ = teaching_data(session)
    if invalid == "profile":
        student.barrier_profile = {"concept": 0.9, "reading": 0.9, "expression": 0.2}
    elif invalid == "history":
        wrong = WrongBook(student=student, question=question)
        session.add(wrong)
        session.flush()
        session.add(ReviewPlan(wrong_entry=wrong, next_review_at=utcnow(), history=[{"level": 7, "reviewed_at": "bad", "is_correct": "yes"}]))
    elif invalid == "plan":
        student.current_plan = {"title": "缺少日期和任务"}
    elif invalid == "stats":
        paper.question_stats = {"average_score": -1}
    elif invalid == "audit":
        question.audit_report = {"overall": "passed"}
    else:
        question.knowledge_points = {"not": "a list"}
    with pytest.raises(StatementError):
        session.flush()


def test_json_replacement_persisted_and_defaults_independent(session):
    _, student, question, _, _, _, _ = teaching_data(session)
    student.current_plan = {"title": "周计划", "created_at": utcnow().isoformat(),
                            "daily_tasks": [{"day": 1, "topic": "化学式", "exercise_count": 3}]}
    session.commit()
    question.knowledge_points = [*question.knowledge_points, "水"]
    session.commit()
    session.expire_all()
    assert question.knowledge_points == ["化学式", "水"]
    assert student.current_plan["daily_tasks"][0]["exercise_count"] == 3


@pytest.mark.parametrize("score", ["-1", "6"])
def test_score_bounds(session, score):
    *_, answer = teaching_data(session)
    answer.score = Decimal(score)
    with pytest.raises((IntegrityError, ValueError)):
        session.flush()


def test_choice_options_are_complete(session):
    _, _, question, _, _, _, _ = teaching_data(session)
    question.question_type = QuestionType.CHOICE
    question.options = [{"label": "A", "text": "H2O"}]
    with pytest.raises(ValueError, match="A/B/C/D"):
        session.flush()
    question.options = [{"label": label, "text": label} for label in "ABCD"]
    session.flush()


def test_enum_and_role_profile_constraints(session):
    _, _, _, student = organization(session)
    session.add(Account(username="invalid", password_hash="hash", role="teacher", student=student))
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()
    school = School(name="枚举测试")
    session.add(school)
    session.flush()
    session.add(Teacher(school=school, display_name="教师", status="invalid"))
    with pytest.raises(StatementError):
        session.flush()


def test_username_and_binding_unique(session):
    _, _, _, student = organization(session)
    parent = Parent(display_name="家长")
    session.add(parent)
    session.flush()
    session.add_all([Account(username="User", password_hash="hash", role="student", student=student),
                     Account(username=" user ", password_hash="hash", role="parent", parent=parent)])
    with pytest.raises(IntegrityError):
        session.flush()


def test_restrict_delete_and_rollback(session):
    _, _, question, _, _, _, _ = teaching_data(session)
    session.commit()
    session.delete(question)
    with pytest.raises(IntegrityError):
        session.flush()
    session.rollback()
    assert session.scalar(select(Question).where(Question.question_id == question.question_id)) is not None


def test_review_terminal_state(session):
    _, student, question, _, _, _, _ = teaching_data(session)
    wrong = WrongBook(student=student, question=question)
    session.add(wrong)
    session.flush()
    plan = ReviewPlan(wrong_entry=wrong, review_level=5, status="done", next_review_at=utcnow())
    session.add(plan)
    with pytest.raises(IntegrityError):
        session.flush()


def test_diagnosis_cannot_reference_another_students_attempt(session):
    _, student, _, _, _, record, _ = teaching_data(session)
    other = Student(classroom=student.classroom, student_number="999", display_name="学生乙")
    session.add(other)
    session.flush()
    session.add(Diagnosis(student=other, record=record))
    with pytest.raises(ValueError, match="同一学生"):
        session.flush()


def test_loaded_relationship_does_not_bypass_fk_edit_validation(session):
    _, student, _, paper, _, record, _ = teaching_data(session)
    other = Student(classroom=student.classroom, student_number="999", display_name="学生乙")
    session.add(other)
    session.flush()
    other_record = ExamRecord(student=other, paper=paper)
    diagnosis = Diagnosis(student=student, record=record)
    session.add_all([other_record, diagnosis])
    session.flush()
    assert diagnosis.record is record
    diagnosis.record_id = other_record.record_id
    with pytest.raises(ValueError, match="同一学生"):
        session.flush()


def test_wrongbook_source_must_match_student_and_question(session):
    _, student, question, _, _, _, answer = teaching_data(session)
    other = Student(classroom=student.classroom, student_number="999", display_name="学生乙")
    session.add(other)
    session.flush()
    session.add(WrongBook(student=other, question=question, first_answer=answer))
    with pytest.raises(ValueError, match="错题来源"):
        session.flush()


def test_migration_roundtrip_and_no_schema_drift(tmp_path):
    url = f"sqlite:///{(tmp_path / 'roundtrip.db').as_posix()}"
    config = migration_config(url)
    command.upgrade(config, "head")
    engine = make_engine(url)
    assert set(inspect(engine).get_table_names()) == set(Base.metadata.tables) | {"alembic_version"}
    with engine.connect() as connection:
        assert connection.scalar(text("PRAGMA foreign_keys")) == 1
        assert connection.scalar(text("PRAGMA journal_mode")) == "wal"
        assert not connection.execute(text("PRAGMA foreign_key_check")).all()
        assert connection.scalar(text("SELECT version_num FROM alembic_version")) == ScriptDirectory.from_config(config).get_current_head()
    engine.dispose()
    command.check(config)
    command.downgrade(config, "base")
    command.upgrade(config, "head")


def test_existing_schema_conflict_is_atomic(tmp_path):
    url = f"sqlite:///{(tmp_path / 'conflict.db').as_posix()}"
    engine = make_engine(url)
    with engine.begin() as connection:
        connection.execute(text("CREATE TABLE schools (legacy_id INTEGER PRIMARY KEY)"))
        connection.execute(text("INSERT INTO schools VALUES (42)"))
    with pytest.raises(Exception, match="already exists"):
        command.upgrade(migration_config(url), "head")
    with engine.connect() as connection:
        assert connection.scalar(text("SELECT legacy_id FROM schools")) == 42
    assert "parents" not in inspect(engine).get_table_names()
    engine.dispose()
