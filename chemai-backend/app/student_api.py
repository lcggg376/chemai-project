"""Self-service student API; no client supplied student/parent identity."""
from datetime import timedelta
import hashlib
import hmac
import re
import secrets
import string
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from .api import DB, PositiveID, Offset, Limit
from .auth import Principal, current_user, hash_password, verify_password
from .database import utcnow
from .models import Account, Parent, Student, StudentParentBinding
from .student_models import StudentAudit, StudentInvite, StudentRateLimit, FamilyReceipt
from .student_schemas import Password, Redeem
from .parent_schemas import Activity
from .services.diagnosis import write_transaction, digest
from .services.student_evidence import identity, exam_data, report as evidence_report
from .services.ocr_providers import capabilities as provider_capabilities

router = APIRouter(prefix='/api/student', tags=['学生端'])
family_router = APIRouter(prefix='/api/family', tags=['家庭授权'])
User = Annotated[Principal, Depends(current_user)]


def own(db, model, ident, user):
    identity(db, user)
    obj = db.get(model, ident)
    if obj is None or obj.account_id != user.account_id:
        raise HTTPException(404, '内容不存在')
    return obj


def audit(db, user, kind, **detail):
    db.add(StudentAudit(account_id=user.account_id, kind=kind, detail=detail))


def allowed(db, key, limit, consume=False):
    obj = db.get(StudentRateLimit, key)
    now = utcnow()
    if obj is None:
        obj = StudentRateLimit(key=key, count=0, expires_at=now+timedelta(minutes=1))
        db.add(obj)
    elif obj.expires_at <= now:
        obj.count = 0
        obj.expires_at = now+timedelta(minutes=1)
    if obj.count >= limit:
        return False
    if consume:
        obj.count += 1
    return True


@router.get('/me')
def me(db: DB, user: User):
    student = identity(db, user)
    return {'account_id': user.account_id, 'student_id': student.student_id, 'display_name': student.display_name,
            'username': user.username, 'class_name': student.classroom.name, 'legacy_plan': student.current_plan,
            'legacy_plan_source': '历史来源未注明' if student.current_plan else None}


@router.get('/capabilities')
def capabilities(db: DB, user: User):
    identity(db, user)
    import os
    caps = provider_capabilities()
    return {'llm': caps['llm']['configured'], 'ocr': caps['baidu']['configured'],
            'demo_mode': caps.get('demo_mode'),
            'search': bool(os.getenv('STUDENT_SEARCH_BASE_URL') and os.getenv('STUDENT_SEARCH_API_KEY')),
            'photo_limit_bytes': 5*1024*1024, 'photo_formats': ['jpg', 'png']}


@router.post('/me/password', status_code=204)
def password(data: Password, request: Request, db: DB, user: User):
    identity(db, user)
    obj = db.get(Account, user.account_id)
    previous = obj.password_hash
    if not verify_password(data.current_password, previous):
        raise HTTPException(422, '当前密码不正确')
    if data.confirmation != data.new_password or data.new_password == data.current_password:
        raise HTTPException(422, '新密码需与确认一致且不同于当前密码')
    hashed = hash_password(data.new_password)
    with write_transaction(db):
        identity(db, user)
        obj = db.get(Account, user.account_id)
        if obj.password_hash != previous:
            raise HTTPException(409, '密码已在其他窗口修改，请重新登录')
        obj.password_hash = hashed
        obj.token_version += 1
        audit(db, user, 'password_changed')


@router.get('/exams')
def exams(db: DB, user: User, offset: Offset = 0, limit: Limit = 20):
    identity(db, user)
    rows = [r for r in exam_data(db, user.profile_id) if r['source'] == 'exam']
    return {'items': [{k: v for k, v in r.items() if k != 'items'} for r in rows[offset:offset+limit]], 'total': len(rows)}


@router.get('/exams/{record_id}')
def exam(record_id: PositiveID, db: DB, user: User):
    identity(db, user)
    obj = next((r for r in exam_data(db, user.profile_id) if r['record_id'] == record_id), None)
    if obj is None:
        raise HTTPException(404, '考试记录不存在')
    return obj


@router.get('/report')
def report(db: DB, user: User, range: str = '7d', source: str | None = None):
    identity(db, user)
    return evidence_report(db, user.profile_id, range, source)


@router.get('/mastery')
def mastery(db: DB, user: User):
    identity(db, user)
    return {'items': evidence_report(db, user.profile_id, 'all')['mastery']}


@router.get('/trend')
def trend(db: DB, user: User):
    identity(db, user)
    return {'items': evidence_report(db, user.profile_id, 'all')['trend']}


@router.get('/home')
def home(db: DB, user: User):
    identity(db, user)
    data = evidence_report(db, user.profile_id, 'all')
    from .review_api import summary
    return {'latest_exam': data['trend'][-1] if data['trend'] else None,
            'review': summary(db, user), 'learning_days': data['learning_days'], 'streak': data['streak'],
            'completed_sessions': data['completed_sessions'], 'pending_count': data['pending_count']}


def code_hash(request, code):
    return hmac.new(request.app.state.auth_settings.secret_key.encode(),
        ('family-invite:v1:'+code.upper()).encode(), hashlib.sha256).hexdigest()


@router.post('/family/invitations', status_code=201)
def invite(request: Request, db: DB, user: User):
    identity(db, user)
    alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
    with write_transaction(db):
        identity(db, user)
        if not allowed(db, f'invite:{user.account_id}', 3, True):
            raise HTTPException(429, '请求过于频繁，请一分钟后重试', headers={'Retry-After': '60'})
        for old in db.scalars(select(StudentInvite).where(StudentInvite.student_id == user.profile_id, StudentInvite.revoked == 0)):
            old.revoked = 1
        while True:
            code = ''.join(secrets.choice(alphabet) for _ in range(6))
            if any(c.isalpha() for c in code) and not db.scalar(select(StudentInvite.invite_id).where(StudentInvite.code_hash == code_hash(request, code))):
                break
        obj = StudentInvite(account_id=user.account_id, student_id=user.profile_id, code_hash=code_hash(request, code),
                            expires_at=utcnow()+timedelta(minutes=10))
        db.add(obj)
        audit(db, user, 'invite_created')
    return {'code': code, 'expires_at': obj.expires_at, 'message': '仅分享给你信任的家长账号，10分钟内一次有效'}


def bindings(db, user):
    identity(db, user, user.role)
    if user.role not in ('student', 'parent'):
        raise HTTPException(403, '当前角色不可管理家庭授权')
    field = StudentParentBinding.student_id if user.role == 'student' else StudentParentBinding.parent_id
    rows = db.scalars(select(StudentParentBinding).where(field == user.profile_id)).all()
    return {'items': [{'binding_id': b.binding_id, 'student_id': b.student_id, 'relation': b.relation,
        'status': b.status, 'name': b.parent.display_name if user.role == 'student' else b.student.display_name,
        'contact': ('***'+b.parent.phone[-4:]) if user.role == 'student' and b.parent.phone else None} for b in rows]}


@router.get('/family/bindings')
def student_bindings(db: DB, user: User):
    identity(db, user)
    return bindings(db, user)


@family_router.get('/bindings')
def parent_bindings(db: DB, user: User):
    identity(db, user, 'parent')
    return bindings(db, user)


@router.delete('/family/bindings/{binding_id}', status_code=204)
@family_router.delete('/bindings/{binding_id}', status_code=204)
def unbind(binding_id: PositiveID, db: DB, user: User):
    if user.role not in ('parent', 'student'):
        raise HTTPException(403, '当前角色不可解除绑定')
    with write_transaction(db):
        identity(db, user, user.role)
        obj = db.get(StudentParentBinding, binding_id)
        if obj is None or (obj.student_id if user.role == 'student' else obj.parent_id) != user.profile_id:
            raise HTTPException(404, '绑定不存在')
        if obj.status == 'active':
            obj.access_epoch += 1
        obj.status = 'inactive'
        audit(db, user, 'binding_revoked', binding_id=binding_id)


@family_router.post('/bindings/redeem')
def redeem(data: Redeem, request: Request, db: DB, user: User):
    identity(db, user, 'parent')
    fingerprint = digest(data.model_dump())
    error = None
    binding_id = None
    with write_transaction(db):
        identity(db, user, 'parent')
        receipt = db.scalar(select(FamilyReceipt).where(FamilyReceipt.account_id == user.account_id, FamilyReceipt.request_key == data.request_key))
        if receipt:
            if receipt.request_hash != fingerprint:
                raise HTTPException(409, '兑换标识内容不同')
            return {'binding_id': receipt.binding_id, 'saved': True}
        keys = [(f'redeem:account:{user.account_id}', 5), ('redeem:ip:'+digest(request.client.host if request.client else 'unknown'), 20)]
        if not all(allowed(db, k, n) for k, n in keys):
            raise HTTPException(429, '尝试过多，请一分钟后重试', headers={'Retry-After': '60'})
        invitation = db.scalar(select(StudentInvite).where(StudentInvite.code_hash == code_hash(request, data.code),
            StudentInvite.expires_at > utcnow(), StudentInvite.revoked == 0, StudentInvite.consumed_by.is_(None)))
        if invitation is None:
            for k, n in keys:
                allowed(db, k, n, True)
            error = '邀请码无效或已过期，请向学生重新获取'
        else:
            student_account = db.scalar(select(Account).where(Account.student_id == invitation.student_id, Account.status == 'active'))
            if student_account is None:
                for k, n in keys:
                    allowed(db, k, n, True)
                error = '邀请码无效或已过期，请向学生重新获取'
            else:
                obj = db.scalar(select(StudentParentBinding).where(StudentParentBinding.student_id == invitation.student_id,
                    StudentParentBinding.parent_id == user.profile_id))
                if obj is None:
                    obj = StudentParentBinding(student_id=invitation.student_id, parent_id=user.profile_id, relation=data.relation, status='active', access_epoch=1)
                    db.add(obj)
                    db.flush()
                else:
                    if obj.status != 'active':
                        obj.access_epoch += 1
                    obj.status = 'active'
                    obj.relation = data.relation
                invitation.consumed_by = user.account_id
                invitation.binding_id = obj.binding_id
                binding_id = obj.binding_id
                db.add(FamilyReceipt(account_id=user.account_id, request_key=data.request_key, request_hash=fingerprint, binding_id=binding_id))
                audit(db, user, 'binding_activated', binding_id=binding_id)
    if error:
        raise HTTPException(422, error)
    return {'binding_id': binding_id, 'saved': True}


@family_router.get('/children/{student_id}/summary')
def child_summary(student_id: PositiveID, db: DB, user: User):
    identity(db, user, 'parent')
    if not db.scalar(select(StudentParentBinding.binding_id).where(StudentParentBinding.parent_id == user.profile_id,
            StudentParentBinding.student_id == student_id, StudentParentBinding.status == 'active')):
        raise HTTPException(404, '未授权的学生')
    data = evidence_report(db, student_id)
    return {k: data[k] for k in ('by_source', 'completed_sessions', 'learning_days', 'pending_count', 'updated_at')}


@router.post('/activity')
def activity(data: Activity, db: DB, user: User):
    from .services.student_activity import heartbeat
    with write_transaction(db):
        identity(db, user)
        return heartbeat(db, user.account_id, event=data.event)
