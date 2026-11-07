"""ORM and real migrated SQLite constraints, including rollback behavior.

Core/text writes below intentionally probe DATABASE constraints independently
of ORM guards; application business writes must still use the ORM guards.
"""

from copy import deepcopy

import pytest
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import models as m
from model_factory import ModelFactory


REQUIRED_FIELDS = [
    (m.School, "name"), (m.Grade, "name"), (m.Class, "name"), (m.Teacher, "display_name"),
    (m.TeacherClassSubject, "subject"), (m.Student, "display_name"), (m.Parent, "display_name"),
    (m.Account, "password_hash"), (m.StudentParentBinding, "relation"), (m.ExamBank, "name"),
    (m.Question, "content"), (m.ExamPaper, "name"), (m.ExamPaperQuestion, "snapshot"),
    (m.ExamRecord, "taken_at"), (m.StudentAnswer, "student_answer"), (m.Diagnosis, "suggestions"),
    (m.WrongBook, "error_count"), (m.ReviewPlan, "status"),
]


@pytest.mark.parametrize("model,field", REQUIRED_FIELDS, ids=[f"{c.__name__}.{f}" for c, f in REQUIRED_FIELDS])
def test_required_fields_cannot_be_cleared(engine, session, model, field):
    target = ModelFactory(session).get(model)
    identity = inspect(target).identity[0]
    previous = deepcopy(getattr(target, field))
    session.commit()
    setattr(target, field, None)
    with pytest.raises(IntegrityError, match="NOT NULL constraint failed"):
        session.commit()
    session.rollback()
    with Session(engine) as reader:
        assert getattr(reader.get(model, identity), field) == previous


FOREIGN_KEYS = [
    (m.Grade, "school_id"), (m.Class, "grade_id"), (m.Class, "school_id"), (m.Teacher, "school_id"),
    (m.TeacherClassSubject, "teacher_id"), (m.TeacherClassSubject, "class_id"),
    (m.Student, "class_id"), (m.Student, "school_id"), (m.Account, "parent_id"),
    (m.StudentParentBinding, "student_id"), (m.StudentParentBinding, "parent_id"),
    (m.ExamBank, "teacher_id"), (m.ExamBank, "school_id"), (m.Question, "bank_id"), (m.Question, "school_id"),
    (m.ExamPaper, "teacher_id"), (m.ExamPaper, "class_id"), (m.ExamPaper, "school_id"),
    (m.ExamPaperQuestion, "paper_id"), (m.ExamPaperQuestion, "question_id"), (m.ExamPaperQuestion, "school_id"),
    (m.ExamRecord, "student_id"), (m.ExamRecord, "paper_id"), (m.ExamRecord, "class_id"),
    (m.StudentAnswer, "record_id"), (m.StudentAnswer, "item_id"), (m.StudentAnswer, "paper_id"),
    (m.Diagnosis, "student_id"), (m.Diagnosis, "record_id"), (m.WrongBook, "student_id"),
    (m.WrongBook, "question_id"), (m.WrongBook, "school_id"), (m.WrongBook, "first_answer_id"),
    (m.ReviewPlan, "wrong_id"),
]


@pytest.mark.parametrize("model,field", FOREIGN_KEYS, ids=[f"{c.__name__}.{f}" for c, f in FOREIGN_KEYS])
def test_migrated_foreign_keys_reject_missing_parents(engine, session, model, field):
    target = ModelFactory(session).get(model)
    identity = inspect(target).identity[0]
    previous = getattr(target, field)
    session.commit()
    pk = inspect(model).primary_key[0]
    with pytest.raises(IntegrityError, match="FOREIGN KEY constraint failed"):
        with engine.begin() as connection:
            connection.execute(model.__table__.update().where(pk == identity).values({field: 999999}))
    with Session(engine) as reader:
        assert getattr(reader.get(model, identity), field) == previous


NUMERIC_CASES = [
    (m.Student, "exercises_completed", -1), (m.ExamPaperQuestion, "sort_order", -1),
    (m.ExamPaperQuestion, "max_score", 0), (m.ExamPaperQuestion, "max_score", -1),
    (m.ExamRecord, "attempt_number", 0), (m.StudentAnswer, "score", -1),
    (m.StudentAnswer, "consecutive_correct", -1), (m.StudentAnswer, "consecutive_errors", -1),
    (m.WrongBook, "error_count", 0), (m.ReviewPlan, "review_level", -1), (m.ReviewPlan, "review_level", 6),
    (m.ReviewPlan, "consecutive_correct", -1), (m.ReviewPlan, "consecutive_errors", -1),
]


@pytest.mark.parametrize("model,field,value", NUMERIC_CASES, ids=[f"{c.__name__}.{f}={v}" for c, f, v in NUMERIC_CASES])
def test_numeric_boundaries(session, model, field, value):
    target = ModelFactory(session).get(model)
    session.commit()
    setattr(target, field, value)
    with pytest.raises(IntegrityError, match="CHECK constraint failed"):
        session.commit()
    session.rollback()


ENUM_FIELDS = [
    (m.Account, "role"), (m.Account, "status"), (m.Teacher, "status"),
    (m.StudentParentBinding, "relation"), (m.StudentParentBinding, "status"),
    (m.Question, "question_type"), (m.Question, "difficulty"), (m.Question, "source"), (m.Question, "audit_status"),
    (m.ExamPaper, "type"), (m.StudentAnswer, "barrier_type"), (m.ReviewPlan, "status"),
]


@pytest.mark.parametrize("model,field", ENUM_FIELDS, ids=[f"{c.__name__}.{f}" for c, f in ENUM_FIELDS])
def test_migrated_database_rejects_unknown_enums(engine, session, model, field):
    target = ModelFactory(session).get(model)
    identity = inspect(target).identity[0]
    session.commit()
    pk = inspect(model).primary_key[0].name
    # Names come only from the explicit test cases, values stay parameterized.
    sql = text(f"UPDATE {model.__tablename__} SET {field} = :value WHERE {pk} = :identity")
    with pytest.raises(IntegrityError, match="CHECK constraint failed"):
        with engine.begin() as connection:
            connection.execute(sql, {"value": "unknown-value", "identity": identity})


UNIQUE_CASES = [
    (m.Grade, {}), (m.Class, {}), (m.TeacherClassSubject, {}), (m.Student, {}),
    (m.Account, {"username": "second-account-same-profile"}), (m.StudentParentBinding, {}),
    (m.ExamPaperQuestion, {"sort_order": 1}), (m.ExamPaperQuestion, "same-order"),
    (m.ExamRecord, {}), (m.StudentAnswer, {}), (m.WrongBook, {}), (m.ReviewPlan, {}),
]


@pytest.mark.parametrize("model,overrides", UNIQUE_CASES, ids=[
    "grade-name-year", "class-name", "teaching-assignment", "school-student-number", "one-account-per-profile",
    "parent-student-pair", "paper-question", "paper-sort-order", "attempt-number", "attempt-answer", "wrong-entry", "review-entry",
])
def test_unique_relationships_and_identifiers(session, model, overrides):
    factory = ModelFactory(session)
    target = factory.get(model)
    values = {column.key: deepcopy(getattr(target, column.key)) for column in inspect(model).columns if not column.primary_key}
    if overrides == "same-order":
        question = m.Question(bank=factory.get(m.ExamBank), content="另一题", answer="O2", question_type="fill_blank")
        session.add(question)
        session.flush()
        values["question_id"] = question.question_id
    else:
        values.update(overrides)
    session.commit()
    session.add(model(**values))
    with pytest.raises(IntegrityError, match="UNIQUE constraint failed"):
        session.commit()
    session.rollback()


RESTRICT_CASES = [
    (m.School, m.Grade), (m.Grade, m.Class), (m.Class, m.Student), (m.Teacher, m.ExamBank),
    (m.Student, m.ExamRecord), (m.Parent, m.StudentParentBinding), (m.ExamBank, m.Question),
    (m.Question, m.ExamPaperQuestion), (m.ExamPaper, m.ExamPaperQuestion), (m.ExamPaperQuestion, m.StudentAnswer),
    (m.ExamRecord, m.StudentAnswer), (m.StudentAnswer, m.WrongBook), (m.WrongBook, m.ReviewPlan),
]


@pytest.mark.parametrize("parent,child", RESTRICT_CASES, ids=[f"{p.__name__}-{c.__name__}" for p, c in RESTRICT_CASES])
def test_referenced_parents_cannot_be_deleted(engine, session, parent, child):
    factory = ModelFactory(session)
    child_obj = factory.get(child)
    parent_obj = factory.get(parent)
    parent_id, child_id = inspect(parent_obj).identity[0], inspect(child_obj).identity[0]
    session.commit()
    session.delete(parent_obj)
    with pytest.raises(IntegrityError, match="FOREIGN KEY constraint failed"):
        session.commit()
    session.rollback()
    with Session(engine) as reader:
        assert reader.get(parent, parent_id) is not None
        assert reader.get(child, child_id) is not None


@pytest.mark.parametrize("role,profile_model,profile_field", [
    ("teacher", m.Teacher, "teacher"), ("student", m.Student, "student"), ("parent", m.Parent, "parent"),
])
def test_each_account_profile_foreign_key_and_one_to_one(engine, session, role, profile_model, profile_field):
    profile = ModelFactory(session).get(profile_model)
    account = m.Account(username="role-account", role=role, password_hash="test-hash", **{profile_field: profile})
    session.add(account)
    session.commit()
    identity = account.account_id
    with Session(engine) as reader:
        stored = reader.get(m.Account, identity)
        assert getattr(stored, profile_field).account is stored
    with pytest.raises(IntegrityError, match="FOREIGN KEY constraint failed"):
        with engine.begin() as connection:
            connection.execute(m.Account.__table__.update().where(m.Account.account_id == identity)
                               .values({profile_field + "_id": 999999}))


@pytest.mark.parametrize("kind", ["no-profile", "multiple-profiles", "wrong-role"])
def test_account_requires_exactly_one_matching_profile(session, kind):
    factory = ModelFactory(session)
    parent = factory.get(m.Parent)
    student = factory.get(m.Student)
    account = m.Account(username="invalid", role="parent", password_hash="test-hash")
    if kind != "no-profile":
        account.parent = parent
    if kind == "multiple-profiles":
        account.student = student
    if kind == "wrong-role":
        account.role = "teacher"
    session.add(account)
    with pytest.raises(IntegrityError, match="CHECK constraint failed"):
        session.commit()
    session.rollback()


@pytest.mark.parametrize("code", ["", "12345", "1234567", "12ab56", "１２３４５６", " 12345"])
def test_binding_code_format_is_rejected(session, code):
    student = ModelFactory(session).get(m.Student)
    with pytest.raises(ValueError, match="6 位数字"):
        student.bind_code = code


def test_binding_code_unique_but_optional(session):
    factory = ModelFactory(session)
    student = factory.get(m.Student)
    second = m.Student(classroom=factory.get(m.Class), display_name="另一学生", student_number="002")
    session.add(second)
    session.commit()
    assert student.bind_code is second.bind_code is None
    student.bind_code = second.bind_code = "123456"
    with pytest.raises(IntegrityError, match="UNIQUE constraint failed"):
        session.commit()
    session.rollback()


@pytest.mark.parametrize("question_type", ["choice", "fill_blank", "calculation", "experiment"])
def test_all_question_types_persist(session, question_type):
    question = ModelFactory(session).get(m.Question)
    question.question_type = question_type
    question.options = [{"label": label, "text": label} for label in "ABCD"] if question_type == "choice" else None
    session.commit()
    session.expire_all()
    assert question.question_type == question_type


def test_default_json_lists_are_independent_and_utc_is_preserved(session):
    from datetime import datetime, timedelta, timezone
    from sqlalchemy.exc import StatementError

    factory = ModelFactory(session)
    question = factory.get(m.Question)
    second = m.Question(bank=factory.get(m.ExamBank), content="另一题", question_type="fill_blank", answer="O2")
    session.add(second)
    session.flush()
    assert second.knowledge_points == []
    assert second.knowledge_points is not question.knowledge_points
    question.knowledge_points = ["化学式", "原子数"]
    question.created_at = datetime(2026, 11, 7, 8, tzinfo=timezone(timedelta(hours=8)))
    session.commit()
    session.expire_all()
    assert second.knowledge_points == []
    assert question.created_at == datetime(2026, 11, 7, tzinfo=timezone.utc)
    question.updated_at = datetime(2026, 11, 7)
    with pytest.raises(StatementError, match="时间必须包含时区"):
        session.commit()
    session.rollback()
