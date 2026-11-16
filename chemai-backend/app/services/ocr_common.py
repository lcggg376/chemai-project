"""Shared ownership, version and audit boundary for UI, workers and Agent."""
from fastapi import HTTPException
from sqlalchemy import select
from .adaptive_practice import digest, transaction
from ..auth import load_principal, managed_exams
from ..models import TeacherClassSubject
from ..ocr_models import OCRBatch, OCRSheet, OCRAnswerDraft, OCRAudit


def check_class(db, user, class_id):
    fresh = load_principal(db, user.account_id)
    if fresh.role != 'teacher':
        raise HTTPException(403, '仅教师可使用OCR工作台')
    link = db.scalar(select(TeacherClassSubject).where(TeacherClassSubject.teacher_id == fresh.profile_id,
        TeacherClassSubject.school_id == fresh.school_id, TeacherClassSubject.class_id == class_id,
        TeacherClassSubject.subject == '化学'))
    if link is None:
        raise HTTPException(404, '材料或任教班级不存在')
    return fresh


def batch_guard(db, user, batch_id, mutate=False, *, include_deleted=False):
    batch = db.get(OCRBatch, batch_id)
    if user.role != 'teacher':
        raise HTTPException(403, '仅教师可使用OCR工作台')
    if not batch or batch.account_id != user.account_id or batch.teacher_id != user.profile_id or batch.school_id != user.school_id:
        raise HTTPException(404, '材料不存在')
    check_class(db, user, batch.class_id)
    if batch.session_state == 'DELETED' and not include_deleted:
        raise HTTPException(404, '批次已删除')
    if mutate and batch.cancelled:
        raise HTTPException(409, '批次已取消，已发布记录仍然保留')
    return batch


def sheet_guard(db, user, sheet_id, mutate=False):
    sheet = db.get(OCRSheet, sheet_id)
    if not sheet:
        raise HTTPException(404, '学生作答不存在')
    return sheet, batch_guard(db, user, sheet.batch_id, mutate)


def version(obj, expected):
    if obj.revision != expected:
        raise HTTPException(409, '内容已变化，请保留本地修改并重新读取当前版本')


def audit(db, user, batch_id, kind, target, detail):
    db.add(OCRAudit(batch_id=batch_id, account_id=user.account_id, kind=kind,
                    target_id=target, detail=detail))


def answers(db, sheet):
    return list(db.scalars(select(OCRAnswerDraft).where(OCRAnswerDraft.sheet_id == sheet.sheet_id).order_by(OCRAnswerDraft.draft_id)))


def invalidate(db, sheet):
    sheet.revision += 1
    sheet.state = 'review'
    for answer in answers(db, sheet):
        answer.suggestion = None
        answer.confirmed = False
        answer.revision += 1


def sheet_fingerprint(db, sheet):
    return digest([sheet.sheet_id, sheet.revision, sheet.student_id, sheet.paper_id, sheet.taken_at,
        sheet.grouping_confirmed, sheet.issues, [[a.draft_id, a.revision, a.answer, a.final_score, a.confirmed]
                                              for a in answers(db, sheet)]])
