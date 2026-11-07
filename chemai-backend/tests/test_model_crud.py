"""Persisted CRUD for EVERY model, independent of the session identity cache."""

from copy import deepcopy
from decimal import Decimal

import pytest
from sqlalchemy import inspect, select, func
from sqlalchemy.orm import Session

from app import models as m
from model_factory import ModelFactory


CRUD_CASES = [
    (m.School, "name", "更新学校"),
    (m.Grade, "name", "高二"),
    (m.Class, "name", "二班"),
    (m.Teacher, "display_name", "教师乙"),
    (m.TeacherClassSubject, "is_class_teacher", True),
    (m.Student, "exercises_completed", 2),
    (m.Parent, "email", "parent@example.test"),
    (m.Account, "username", "updatedparent"),
    (m.StudentParentBinding, "relation", "mother"),
    (m.ExamBank, "description", "期末复习题库"),
    (m.Question, "content", "氧气的化学式？"),
    (m.ExamPaper, "name", "期末考试"),
    (m.ExamPaperQuestion, "max_score", Decimal("7.50")),
    (m.ExamRecord, "attempt_number", 2),
    (m.StudentAnswer, "score", Decimal("3.25")),
    (m.Diagnosis, "suggestions", ["先复习概念", "再做巩固题"]),
    (m.WrongBook, "notes", "注意原子数"),
    (m.ReviewPlan, "review_level", 1),
]


@pytest.mark.parametrize("model,field,new_value", CRUD_CASES, ids=[case[0].__name__ for case in CRUD_CASES])
def test_persisted_create_read_update_delete(engine, session, model, field, new_value):
    target = ModelFactory(session).get(model)
    identity = inspect(target).identity[0]
    original = deepcopy(getattr(target, field))
    session.commit()

    with Session(engine) as reader:
        stored = reader.get(model, identity)
        assert stored is not None
        assert getattr(stored, field) == original
        assert stored.created_at.utcoffset().total_seconds() == 0
        assert stored.updated_at >= stored.created_at
        setattr(stored, field, new_value)
        reader.commit()

    with Session(engine) as reader:
        stored = reader.get(model, identity)
        assert getattr(stored, field) == new_value
        reader.delete(stored)
        reader.commit()

    with Session(engine) as reader:
        assert reader.get(model, identity) is None
        if model is not m.School and model is not m.Parent and model is not m.Account:
            # Deleting a child must not remove its ancestor school.
            assert reader.scalar(select(func.count()).select_from(m.School)) == 1


def test_relationships_roundtrip_across_fresh_session(engine, session):
    factory = ModelFactory(session)
    review = factory.get(m.ReviewPlan)
    diagnosis = factory.get(m.Diagnosis)
    binding = factory.get(m.StudentParentBinding)
    account = factory.get(m.Account)
    teaching = factory.get(m.TeacherClassSubject)
    identities = {model: inspect(obj).identity[0] for model, obj in factory.objects.items()}
    session.commit()

    with Session(engine) as reader:
        plan = reader.get(m.ReviewPlan, identities[m.ReviewPlan])
        wrong = plan.wrong_entry
        answer = wrong.first_answer
        assert wrong.review_plan is plan
        assert answer.record.student is wrong.student
        assert answer.paper_question.question is wrong.question
        assert answer.paper_question.paper is answer.record.paper
        assert wrong.question.bank.teacher.school is wrong.student.classroom.grade.school
        assert answer.record in wrong.student.exam_records
        assert answer in answer.record.answers
        assert answer.paper_question in answer.record.paper.items
        assert wrong.question in wrong.question.bank.questions
        assert wrong.student in wrong.student.classroom.students
        assert wrong.student.classroom in wrong.student.classroom.grade.classes
        assert wrong.student.classroom.grade in wrong.student.classroom.grade.school.grades
        assert wrong.question.bank.teacher in wrong.question.bank.teacher.school.teachers

        report = reader.get(m.Diagnosis, identities[m.Diagnosis])
        assert report.student is wrong.student and report.record is answer.record
        link = reader.get(m.StudentParentBinding, identities[m.StudentParentBinding])
        login = reader.get(m.Account, identities[m.Account])
        assert link.student is wrong.student
        assert link.parent is login.parent and login.parent.account is login
        assert link in link.student.parent_bindings and link in link.parent.student_bindings
        assignment = reader.get(m.TeacherClassSubject, identities[m.TeacherClassSubject])
        assert assignment.teacher is wrong.question.bank.teacher
        assert assignment.classroom is wrong.student.classroom
        assert assignment in assignment.teacher.teaching_assignments
        assert assignment in assignment.classroom.teaching_assignments
