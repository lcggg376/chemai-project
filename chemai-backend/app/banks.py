"""Teacher-owned question folders and revocable, grade-scoped read-only sharing."""
from typing import Annotated, Literal
from contextlib import contextmanager

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select, func, update, delete, exists
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.exc import IntegrityError, OperationalError

from .api import DB, BankUser, PositiveID, Offset, Limit, find, paginate
from .auth import owned_banks
from .models import (ExamBank, ExamBankQuestion as Member, ExamBankShare as Share,
                     Question, Teacher, TeacherClassSubject, Class, Account, Difficulty, QuestionType)

router = APIRouter(tags=["题库管理"])
ID = Annotated[int, Field(strict=True, gt=0, le=2**63 - 1)]


class BankData(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    name: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=5000)
    region: str | None = Field(default=None, max_length=100)
    year: int | None = Field(default=None, ge=1900, le=2100, strict=True)


class MembersData(BaseModel):
    model_config = ConfigDict(extra="forbid")
    question_ids: list[ID] = Field(min_length=1, max_length=100)


class PositionData(BaseModel):
    model_config = ConfigDict(extra="forbid")
    position: int = Field(ge=0, strict=True)
    expected_version: int = Field(ge=0, strict=True)


class ShareData(BaseModel):
    model_config = ConfigDict(extra="forbid")
    teacher_id: ID


@contextmanager
def write_transaction(session):
    try:
        yield
        session.commit()
    except (IntegrityError, OperationalError):
        session.rollback()
        raise HTTPException(409, "数据已变化或正在处理，请刷新后重试") from None


def question_info(q):
    return {key: getattr(q, key) for key in (
        "question_id", "bank_id", "visual_content", "content", "question_type", "options", "answer", "analysis",
        "knowledge_points", "difficulty", "source", "audit_status", "audit_report", "created_at", "updated_at")}


def owned_questions(principal):
    return select(Question).where(Question.teacher_id == principal.profile_id, Question.school_id == principal.school_id)


def literal_term(value):
    return value.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def filter_questions(query, q="", difficulty=None, source=None, question_type=None):
    if q.strip():
        term = literal_term(q)
        tags = func.json_each(Question.knowledge_points).table_valued("key", "value")
        tag_match = select(1).select_from(tags).where(tags.c.value.contains(term, escape="\\")).exists()
        query = query.where(Question.content.contains(term, escape="\\") | tag_match)
    for column, value in ((Question.difficulty, difficulty), (Question.source, source), (Question.question_type, question_type)):
        if value is not None:
            query = query.where(column == value)
    return query


def active_teacher(session, teacher_id, school_id):
    return session.scalar(select(Teacher).join(Account, Account.teacher_id == Teacher.teacher_id).where(
        Teacher.teacher_id == teacher_id, Teacher.school_id == school_id, Teacher.status == "approved",
        Account.role == "teacher", Account.status == "active"))


def grade_ids(session, teacher_id, school_id):
    return set(session.scalars(select(Class.grade_id).join(TeacherClassSubject, TeacherClassSubject.class_id == Class.class_id).where(
        TeacherClassSubject.teacher_id == teacher_id, TeacherClassSubject.school_id == school_id, Class.school_id == school_id)))


def eligible(session, owner_id, recipient_id, school_id):
    return (owner_id != recipient_id and active_teacher(session, owner_id, school_id) is not None
            and active_teacher(session, recipient_id, school_id) is not None
            and bool(grade_ids(session, owner_id, school_id) & grade_ids(session, recipient_id, school_id)))


def shared_bank_ids(session, principal):
    candidates = session.scalars(select(ExamBank).join(Share, Share.bank_id == ExamBank.bank_id).where(
        Share.teacher_id == principal.profile_id, Share.school_id == principal.school_id,
        ExamBank.school_id == principal.school_id))
    return [bank.bank_id for bank in candidates if eligible(session, bank.teacher_id, principal.profile_id, principal.school_id)]


def bank_for_read(session, principal, bank_id):
    bank = find(session, select(ExamBank).where(ExamBank.bank_id == bank_id, ExamBank.school_id == principal.school_id))
    if bank.teacher_id != principal.profile_id:
        share = session.scalar(select(Share.share_id).where(Share.bank_id == bank_id, Share.teacher_id == principal.profile_id))
        if share is None or not eligible(session, bank.teacher_id, principal.profile_id, principal.school_id):
            raise HTTPException(404, "资源不存在")
    return bank


def bank_for_write(session, principal, bank_id):
    return find(session, owned_banks(principal).where(ExamBank.bank_id == bank_id))


def bank_info(session, bank, principal):
    count = session.scalar(select(func.count()).select_from(Member).where(Member.bank_id == bank.bank_id))
    owner = session.get(Teacher, bank.teacher_id)
    return {**{key: getattr(bank, key) for key in ("bank_id", "name", "description", "region", "year", "is_system",
                                                   "order_version", "created_at", "updated_at")},
            "question_count": count, "can_manage": bank.teacher_id == principal.profile_id,
            "owner_name": owner.display_name, "teacher_id": bank.teacher_id}


def member_query(bank_id):
    return select(Question).join(Member, Member.question_id == Question.question_id).where(Member.bank_id == bank_id)


@router.get("")
def banks(session: DB, principal: BankUser, offset: Offset = 0, limit: Limit = 20,
          q: str = Query("", max_length=200), region: str | None = Query(None, max_length=100),
          year: int | None = Query(None, ge=1900, le=2100), scope: Literal["owned", "shared"] = "owned"):
    query = owned_banks(principal) if scope == "owned" else select(ExamBank).where(ExamBank.bank_id.in_(shared_bank_ids(session, principal)))
    if q.strip():
        query = query.where(ExamBank.name.contains(literal_term(q), escape="\\"))
    if region:
        query = query.where(ExamBank.region == region.strip())
    if year:
        query = query.where(ExamBank.year == year)
    rows, total = paginate(session, query.order_by(ExamBank.created_at.desc(), ExamBank.bank_id.desc()), offset, limit)
    return {"items": [bank_info(session, b, principal) for b in rows], "total": total, "offset": offset, "limit": limit}


@router.post("", status_code=201)
def create_bank(data: BankData, session: DB, principal: BankUser):
    bank = ExamBank(**data.model_dump(), teacher_id=principal.profile_id, school_id=principal.school_id)
    bank.region = bank.region or None
    with write_transaction(session):
        session.add(bank)
    return bank_info(session, bank, principal)


@router.get("/{bank_id}")
def bank_detail(bank_id: PositiveID, session: DB, principal: BankUser):
    bank = bank_for_read(session, principal, bank_id)
    rows = session.scalars(member_query(bank_id).order_by(Member.position, Member.item_id))
    return {**bank_info(session, bank, principal), "questions": [question_info(q) for q in rows]}


@router.put("/{bank_id}")
def update_bank(bank_id: PositiveID, data: BankData, session: DB, principal: BankUser):
    bank = bank_for_write(session, principal, bank_id)
    with write_transaction(session):
        for key, value in data.model_dump(exclude_unset=True).items():
            setattr(bank, key, value or None if key == "region" else value)
    return bank_info(session, bank, principal)


def clear_legacy_pointer(session, bank_id, question_ids=None):
    query = update(Question).where(Question.bank_id == bank_id)
    if question_ids is not None:
        query = query.where(Question.question_id.in_(question_ids))
    session.execute(query.values(bank_id=None, updated_at=Question.updated_at), execution_options={"synchronize_session": False})


@router.delete("/{bank_id}", status_code=204)
def delete_bank(bank_id: PositiveID, session: DB, principal: BankUser):
    bank = bank_for_write(session, principal, bank_id)
    with write_transaction(session):
        delete_bank_folder(session, bank)
    return Response(status_code=204)


def delete_bank_folder(session, bank):
    """Shared transaction-free mutation; caller owns authorization and commit."""
    if bank.is_system:
        raise HTTPException(409, "系统预设题库不能删除")
    clear_legacy_pointer(session, bank.bank_id)
    session.execute(delete(Member).where(Member.bank_id == bank.bank_id))
    session.execute(delete(Share).where(Share.bank_id == bank.bank_id))
    session.delete(bank)


@router.get("/{bank_id}/questions")
def questions(bank_id: PositiveID, session: DB, principal: BankUser, offset: Offset = 0, limit: Limit = 20,
              q: str = Query("", max_length=200), difficulty: Difficulty | None = None,
              source: Literal["manual", "ai", "ocr"] | None = None, question_type: QuestionType | None = None):
    bank = bank_for_read(session, principal, bank_id)
    query = filter_questions(member_query(bank_id), q, difficulty, source, question_type)
    rows, total = paginate(session, query.order_by(Member.position, Member.item_id), offset, limit)
    positions = dict(session.execute(select(Member.question_id, Member.position).where(Member.bank_id == bank_id)).all())
    return {"items": [{**question_info(q), "position": positions[q.question_id]} for q in rows],
            "total": total, "offset": offset, "limit": limit, "order_version": bank.order_version}


def validate_members(session, principal, ids):
    ids = list(dict.fromkeys(ids))
    found = session.scalars(owned_questions(principal).where(Question.question_id.in_(ids))).all()
    if len(found) != len(ids):
        raise HTTPException(404, "资源不存在")
    return ids


def add_members(session, bank, ids):
    position = session.scalar(select(func.max(Member.position)).where(Member.bank_id == bank.bank_id))
    position = 0 if position is None else position + 1
    added = 0
    for question_id in ids:
        result = session.execute(insert(Member).values(bank_id=bank.bank_id, question_id=question_id,
            teacher_id=bank.teacher_id, school_id=bank.school_id, position=position).on_conflict_do_nothing(
                index_elements=[Member.bank_id, Member.question_id]))
        if result.rowcount:
            position += 1
            added += 1
    if added:
        session.execute(update(ExamBank).where(ExamBank.bank_id == bank.bank_id).values(order_version=ExamBank.order_version + 1))
    return added


@router.post("/{bank_id}/questions")
def add_questions(bank_id: PositiveID, data: MembersData, session: DB, principal: BankUser):
    bank = bank_for_write(session, principal, bank_id)
    ids = validate_members(session, principal, data.question_ids)
    with write_transaction(session):
        added = add_members(session, bank, ids)
    return {"added_count": added, "existing_count": len(ids) - added}


def remove_members(session, bank, ids):
    removed = session.execute(delete(Member).where(Member.bank_id == bank.bank_id, Member.question_id.in_(ids))).rowcount
    clear_legacy_pointer(session, bank.bank_id, ids)
    if removed:
        members = session.scalars(select(Member).where(Member.bank_id == bank.bank_id).order_by(Member.position, Member.item_id)).all()
        for position, member in enumerate(members):
            member.position = position
        session.execute(update(ExamBank).where(ExamBank.bank_id == bank.bank_id).values(order_version=ExamBank.order_version + 1))
    return removed


@router.post("/{bank_id}/questions/remove")
def remove_questions(bank_id: PositiveID, data: MembersData, session: DB, principal: BankUser):
    bank = bank_for_write(session, principal, bank_id)
    ids = validate_members(session, principal, data.question_ids)
    with write_transaction(session):
        removed = remove_members(session, bank, ids)
    return {"removed_count": removed, "not_linked_count": len(ids) - removed}


@router.delete("/{bank_id}/questions/{question_id}", status_code=204)
def remove_question(bank_id: PositiveID, question_id: PositiveID, session: DB, principal: BankUser):
    bank = bank_for_write(session, principal, bank_id)
    ids = validate_members(session, principal, [question_id])
    with write_transaction(session):
        remove_members(session, bank, ids)
    return Response(status_code=204)


@router.put("/{bank_id}/questions/{question_id}/position")
def reorder(bank_id: PositiveID, question_id: PositiveID, data: PositionData, session: DB, principal: BankUser):
    bank = bank_for_write(session, principal, bank_id)
    members = session.scalars(select(Member).where(Member.bank_id == bank_id).order_by(Member.position, Member.item_id)).all()
    item = next((m for m in members if m.question_id == question_id), None)
    if item is None:
        raise HTTPException(404, "资源不存在")
    if data.position >= len(members):
        raise HTTPException(422, "目标顺序超出题库范围")
    with write_transaction(session):
        changed = session.execute(update(ExamBank).where(ExamBank.bank_id == bank_id,
            ExamBank.order_version == data.expected_version).values(order_version=ExamBank.order_version + 1)).rowcount
        if changed != 1:
            raise HTTPException(409, "题目顺序已变化，请刷新后重试")
        members.remove(item)
        members.insert(data.position, item)
        for position, member in enumerate(members):
            member.position = position
    return {"order_version": data.expected_version + 1}


@router.get("/{bank_id}/share-candidates")
def candidates(bank_id: PositiveID, session: DB, principal: BankUser):
    bank = bank_for_write(session, principal, bank_id)
    people = session.scalars(select(Teacher).where(Teacher.school_id == principal.school_id).order_by(Teacher.teacher_id))
    return {"items": [{"teacher_id": t.teacher_id, "display_name": t.display_name} for t in people
                      if eligible(session, bank.teacher_id, t.teacher_id, bank.school_id)]}


@router.get("/{bank_id}/shares")
def shares(bank_id: PositiveID, session: DB, principal: BankUser):
    bank_for_write(session, principal, bank_id)
    rows = session.execute(select(Share, Teacher.display_name).join(Teacher, Teacher.teacher_id == Share.teacher_id).where(
        Share.bank_id == bank_id).order_by(Share.share_id)).all()
    return {"items": [{"teacher_id": share.teacher_id, "display_name": name, "created_at": share.created_at,
                       "eligible": eligible(session, principal.profile_id, share.teacher_id, principal.school_id)} for share, name in rows]}


@router.post("/{bank_id}/shares")
def grant(bank_id: PositiveID, data: ShareData, session: DB, principal: BankUser):
    bank = bank_for_write(session, principal, bank_id)
    if not eligible(session, bank.teacher_id, data.teacher_id, bank.school_id):
        raise HTTPException(404, "接收教师不存在或不符合同校同年级条件")
    with write_transaction(session):
        session.execute(insert(Share).values(bank_id=bank_id, teacher_id=data.teacher_id, school_id=bank.school_id)
                        .on_conflict_do_nothing(index_elements=[Share.bank_id, Share.teacher_id]))
    return {"teacher_id": data.teacher_id, "permission": "read"}


@router.delete("/{bank_id}/shares/{teacher_id}", status_code=204)
def revoke(bank_id: PositiveID, teacher_id: PositiveID, session: DB, principal: BankUser):
    bank_for_write(session, principal, bank_id)
    with write_transaction(session):
        session.execute(delete(Share).where(Share.bank_id == bank_id, Share.teacher_id == teacher_id))
    return Response(status_code=204)
