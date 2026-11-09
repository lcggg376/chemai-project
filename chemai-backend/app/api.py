"""Small real resource APIs exercising role AND object permissions."""

from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .auth import (
    Permission, Principal, db_session, managed_exams, owned_banks,
    require_permission, teaching_classes, visible_students,
)
from .models import Class, Diagnosis, ExamBank, ExamPaper, ExamRecord, RecordType, ReviewPlan, Student, WrongBook

router = APIRouter(prefix="/api", tags=["教学资源"])
DB = Annotated[Session, Depends(db_session)]
BankUser = Annotated[Principal, Depends(require_permission(Permission.BANK_MANAGE))]
ExamUser = Annotated[Principal, Depends(require_permission(Permission.EXAM_MANAGE))]
ReportUser = Annotated[Principal, Depends(require_permission(Permission.REPORT_READ))]
ClassUser = Annotated[Principal, Depends(require_permission(Permission.CLASS_READ))]
PositiveID = Annotated[int, Path(gt=0, le=2**63 - 1)]
Offset = Annotated[int, Query(ge=0, le=2**63 - 1)]
Limit = Annotated[int, Query(ge=1, le=100)]


class BankData(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)


class ExamData(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=200)
    class_id: int = Field(gt=0, le=2**63 - 1)
    type: RecordType = RecordType.MONTHLY


def find(session, query):
    obj = session.scalar(query)
    if obj is None:
        raise HTTPException(404, "资源不存在")
    return obj


def paginate(session, query, offset, limit):
    total = session.scalar(select(func.count()).select_from(query.subquery()))
    return session.scalars(query.offset(offset).limit(limit)).all(), total


def bank_info(bank):
    return {"bank_id": bank.bank_id, "name": bank.name, "description": bank.description}


def exam_info(exam):
    return {"paper_id": exam.paper_id, "name": exam.name, "class_id": exam.class_id, "type": exam.type}


def delete_resource(session, obj):
    try:
        session.delete(obj)
        session.commit()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "资源仍被题目或学习记录引用，不能删除") from None


@router.get("/classes/{class_id}/students")
def students(class_id: PositiveID, session: DB, principal: ClassUser, offset: Offset = 0, limit: Limit = 20):
    find(session, select(Class).where(Class.class_id == class_id, Class.school_id == principal.school_id,
                                     Class.class_id.in_(teaching_classes(principal))))
    rows, total = paginate(session, visible_students(principal).where(Student.class_id == class_id).order_by(Student.student_id), offset, limit)
    return {"items": [{"student_id": row.student_id, "display_name": row.display_name,
                       "student_number": row.student_number} for row in rows], "total": total, "offset": offset, "limit": limit}


@router.get("/exams")
def exams(session: DB, principal: ExamUser, offset: Offset = 0, limit: Limit = 20):
    rows, total = paginate(session, managed_exams(principal).order_by(ExamPaper.paper_id), offset, limit)
    return {"items": [exam_info(row) for row in rows], "total": total, "offset": offset, "limit": limit}


@router.get("/exams/{paper_id}")
def exam_detail(paper_id: PositiveID, session: DB, principal: ExamUser):
    paper = find(session, managed_exams(principal).where(ExamPaper.paper_id == paper_id))
    return {**exam_info(paper), "items": [{"item_id": item.item_id, "sort_order": item.sort_order,
            "max_score": item.max_score, "snapshot": item.snapshot} for item in paper.items]}


@router.post("/exams", status_code=201)
def create_exam(data: ExamData, session: DB, principal: ExamUser):
    find(session, select(Class).where(Class.class_id == data.class_id, Class.school_id == principal.school_id,
                                     Class.class_id.in_(teaching_classes(principal))))
    paper = ExamPaper(**data.model_dump(), teacher_id=principal.profile_id, school_id=principal.school_id)
    session.add(paper)
    session.commit()
    return exam_info(paper)


@router.put("/exams/{paper_id}")
def update_exam(paper_id: PositiveID, data: ExamData, session: DB, principal: ExamUser):
    paper = find(session, managed_exams(principal).where(ExamPaper.paper_id == paper_id))
    from .ocr_models import OCRPaperConfiguration
    ocr_config = session.get(OCRPaperConfiguration, paper_id)
    if ocr_config and ocr_config.frozen_hash and data.type != paper.type:
        raise HTTPException(409, "OCR引用后的考试类型已冻结，请建立新试卷")
    # Changing the target class after construction would invalidate historical attempts.
    if data.class_id != paper.class_id:
        raise HTTPException(409, "不能修改已有试卷的班级归属")
    paper.name, paper.type = data.name, data.type
    session.commit()
    return exam_info(paper)


@router.delete("/exams/{paper_id}", status_code=204)
def delete_exam(paper_id: PositiveID, session: DB, principal: ExamUser):
    delete_resource(session, find(session, managed_exams(principal).where(ExamPaper.paper_id == paper_id)))
    return Response(status_code=204)


@router.get("/students/{student_id}/learning-summary")
def learning_summary(student_id: PositiveID, session: DB, principal: ReportUser):
    student = find(session, visible_students(principal).where(Student.student_id == student_id))
    records = session.scalars(select(ExamRecord).where(ExamRecord.student_id == student_id).order_by(ExamRecord.record_id)).all()
    diagnoses = session.scalars(select(Diagnosis).where(Diagnosis.student_id == student_id).order_by(Diagnosis.diagnosis_id)).all()
    reviews = session.scalars(select(ReviewPlan).join(WrongBook).where(WrongBook.student_id == student_id).order_by(ReviewPlan.plan_id)).all()
    return {"student_id": student.student_id, "display_name": student.display_name,
            "scores": [{"record_id": r.record_id, "name": r.paper.name, "type": r.paper.type,
                        "attempt_number": r.attempt_number, "score": r.total_score,
                        "max_score": sum((item.max_score for item in r.paper.items), Decimal(0))} for r in records],
            "diagnoses": [{"diagnosis_id": d.diagnosis_id, "record_id": d.record_id,
                           "weak_knowledge_points": d.weak_knowledge_points, "suggestions": d.suggestions,
                           "barrier_profile": d.barrier_profile} for d in diagnoses],
            "reviews": [{"plan_id": r.plan_id, "question_id": r.wrong_entry.question_id,
                         "review_level": r.review_level, "status": r.status,
                         "next_review_at": r.next_review_at, "completed_at": r.completed_at} for r in reviews]}
