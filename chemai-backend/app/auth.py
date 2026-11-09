"""Password authentication, python-jose JWTs and reusable authorization rules."""

import os
import re
import secrets
import time
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Annotated

from fastapi import APIRouter, Depends, Form, HTTPException, Request
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from pwdlib import PasswordHash
from pwdlib.exceptions import UnknownHashError
from sqlalchemy import select
from sqlalchemy.orm import Session

from .models import (
    Account, AccountStatus, BindingStatus, ExamBank, ExamPaper, ExamRecord, Parent,
    Role, Student, StudentParentBinding, Teacher, TeacherClassSubject, TeacherStatus,
)

ALGORITHM = "HS256"
password_hasher = PasswordHash.recommended()
_dummy_hash = password_hasher.hash(secrets.token_urlsafe(32))
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)
router = APIRouter(prefix="/api/auth", tags=["认证"])


@dataclass(frozen=True)
class AuthSettings:
    secret_key: str = field(repr=False)
    expire_minutes: int = 30

    def __post_init__(self):
        if not self.secret_key.strip() or len(self.secret_key.encode("utf-8")) < 32:
            raise ValueError("JWT_SECRET_KEY 必须至少为 32 字节")
        if type(self.expire_minutes) is not int or not 1 <= self.expire_minutes <= 10080:
            raise ValueError("ACCESS_TOKEN_EXPIRE_MINUTES 必须为 1 至 10080 的整数")

    @classmethod
    def from_env(cls):
        raw = os.environ.get("ACCESS_TOKEN_EXPIRE_MINUTES", "30")
        if not raw.isascii() or not raw.isdigit():
            raise ValueError("ACCESS_TOKEN_EXPIRE_MINUTES 必须为正整数")
        return cls(os.environ.get("JWT_SECRET_KEY", ""), int(raw))


class Permission(StrEnum):
    BANK_MANAGE = "banks:manage"
    EXAM_MANAGE = "exams:manage"
    ANSWER_SUBMIT = "answers:submit"
    REPORT_READ = "reports:read"
    CLASS_READ = "classes:read"


ROLE_PERMISSIONS = {
    Role.TEACHER: frozenset({Permission.BANK_MANAGE, Permission.EXAM_MANAGE, Permission.REPORT_READ, Permission.CLASS_READ}),
    Role.STUDENT: frozenset({Permission.ANSWER_SUBMIT, Permission.REPORT_READ}),
    Role.PARENT: frozenset({Permission.REPORT_READ}),
}


@dataclass(frozen=True)
class Principal:
    account_id: int
    username: str
    role: Role
    profile_id: int
    school_id: int | None = None
    class_id: int | None = None
    token_version: int = 0

    def allows(self, permission: Permission) -> bool:
        return permission in ROLE_PERMISSIONS.get(self.role, ())


def unauthorized():
    return HTTPException(401, "账号、密码或登录凭证无效", headers={"WWW-Authenticate": "Bearer"})


def hash_password(password: str) -> str:
    if not 12 <= len(password) <= 128:
        raise ValueError("密码长度必须为 12 至 128 个字符")
    return password_hasher.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    try:
        return password_hasher.verify(password, hashed)
    except (ValueError, UnknownHashError):
        return False


def load_principal(session: Session, account_id: int) -> Principal:
    account = session.get(Account, account_id)
    if account is None or account.status != AccountStatus.ACTIVE:
        raise unauthorized()
    if account.role == Role.TEACHER:
        profile = session.get(Teacher, account.teacher_id)
        if profile is None or profile.status != TeacherStatus.APPROVED:
            raise unauthorized()
        return Principal(account.account_id, account.username, account.role, profile.teacher_id, profile.school_id)
    if account.role == Role.STUDENT:
        profile = session.get(Student, account.student_id)
        if profile is None:
            raise unauthorized()
        return Principal(account.account_id, account.username, account.role, profile.student_id, profile.school_id, profile.class_id)
    if account.role == Role.PARENT and session.get(Parent, account.parent_id) is not None:
        return Principal(account.account_id, account.username, account.role, account.parent_id)
    raise unauthorized()


def create_access_token(account_id: int, settings: AuthSettings, token_version: int = 0) -> str:
    now = int(time.time())
    return jwt.encode({"sub": str(account_id), "iat": now, "exp": now + settings.expire_minutes * 60, "ver": token_version},
                      settings.secret_key, algorithm=ALGORITHM)


def decode_access_token(token: str, settings: AuthSettings) -> int:
    try:
        claims = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM], options={
            "require_sub": True, "require_iat": True, "require_exp": True,
        })
        subject, issued, expiry = claims["sub"], claims["iat"], claims["exp"]
        if (not isinstance(subject, str) or not re.fullmatch(r"[1-9][0-9]{0,18}", subject)
                or int(subject) > 2**63 - 1 or type(issued) is not int or type(expiry) is not int
                or issued > int(time.time()) or expiry <= issued or expiry <= time.time()):
            raise unauthorized()
        return int(subject)
    except (JWTError, ValueError, TypeError, KeyError, OverflowError):
        raise unauthorized() from None


def authenticate_token(token: str, settings: AuthSettings, session_factory) -> Principal:
    account_id = decode_access_token(token, settings)
    with session_factory() as session:
        principal = load_principal(session, account_id)
        version = jwt.decode(token, settings.secret_key, algorithms=[ALGORITHM]).get('ver', 0)
        account = session.get(Account, account_id)
        if type(version) is not int or version != account.token_version:
            raise unauthorized()
        from dataclasses import replace
        return replace(principal, token_version=version)


def current_user(request: Request, _token=Depends(oauth2_scheme)) -> Principal:
    principal = getattr(request.state, "principal", None)
    if principal is None:
        raise unauthorized()
    return principal


def require_permission(permission: Permission):
    def dependency(principal: Principal = Depends(current_user)):
        if not principal.allows(permission):
            raise HTTPException(403, "当前角色无此权限")
        return principal
    return dependency


def teaching_classes(principal: Principal):
    return select(TeacherClassSubject.class_id).where(
        TeacherClassSubject.teacher_id == principal.profile_id,
        TeacherClassSubject.school_id == principal.school_id,
    )


def visible_students(principal: Principal):
    query = select(Student)
    if principal.role == Role.TEACHER:
        return query.where(Student.school_id == principal.school_id, Student.class_id.in_(teaching_classes(principal)))
    if principal.role == Role.STUDENT:
        return query.where(Student.student_id == principal.profile_id)
    if principal.role == Role.PARENT:
        return query.where(Student.student_id.in_(select(StudentParentBinding.student_id).where(
            StudentParentBinding.parent_id == principal.profile_id, StudentParentBinding.status == BindingStatus.ACTIVE)))
    return query.where(False)


def owned_banks(principal: Principal):
    return select(ExamBank).where(ExamBank.teacher_id == principal.profile_id, ExamBank.school_id == principal.school_id)


def managed_exams(principal: Principal):
    return select(ExamPaper).where(ExamPaper.teacher_id == principal.profile_id, ExamPaper.school_id == principal.school_id,
                                  ExamPaper.class_id.in_(teaching_classes(principal)))


def own_attempt(session: Session, principal: Principal, record_id: int) -> ExamRecord:
    """Ownership guard for future answer-submission endpoints; no self-grading."""
    if not principal.allows(Permission.ANSWER_SUBMIT):
        raise HTTPException(403, "当前角色无此权限")
    attempt = session.scalar(select(ExamRecord).where(ExamRecord.record_id == record_id,
                                                     ExamRecord.student_id == principal.profile_id))
    if attempt is None:
        raise HTTPException(404, "资源不存在")
    return attempt


def db_session(request: Request):
    with request.app.state.session_factory() as session:
        try:
            yield session
        finally:
            session.rollback()


@router.post("/login")
def login(request: Request, username: Annotated[str, Form(min_length=1, max_length=100)],
          password: Annotated[str, Form(min_length=1, max_length=128)], session: Session = Depends(db_session)):
    account = session.scalar(select(Account).where(Account.username == username.strip().casefold()))
    valid = verify_password(password, account.password_hash if account else _dummy_hash)
    if not valid or account is None:
        raise unauthorized()
    load_principal(session, account.account_id)
    settings = request.app.state.auth_settings
    return {"access_token": create_access_token(account.account_id, settings, account.token_version), "token_type": "bearer",
            "expires_in": settings.expire_minutes * 60}


@router.get("/me")
def me(principal: Principal = Depends(current_user)):
    return {"account_id": principal.account_id, "username": principal.username, "role": principal.role,
            "profile_id": principal.profile_id}
