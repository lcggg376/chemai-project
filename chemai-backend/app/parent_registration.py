"""Invitation-gated signup; never trusts client supplied profile or role IDs."""
from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from .auth import db_session, hash_password
from .database import utcnow
from .models import Account, Parent, StudentParentBinding
from .student_models import StudentInvite, StudentAudit
from .student_api import allowed, code_hash
from .parent_schemas import Register
from .services.diagnosis import write_transaction, digest

router = APIRouter(prefix='/api/auth/parent', tags=['家长注册'])


@router.post('/register', status_code=201)
def register(data: Register, request: Request, db=Depends(db_session)):
    key = 'parent-register:'+digest(request.client.host if request.client else 'unknown')
    with write_transaction(db):
        permitted = allowed(db, key, 5, True)
    if not permitted:
        raise HTTPException(429, '注册尝试过多，请一分钟后重试', headers={'Retry-After': '60'})
    password_hash = hash_password(data.password)
    with write_transaction(db):
        invitation = db.scalar(select(StudentInvite).where(StudentInvite.code_hash == code_hash(request, data.code),
            StudentInvite.revoked == 0, StudentInvite.expires_at > utcnow(), StudentInvite.consumed_by.is_(None)))
        active = invitation and db.scalar(select(Account.account_id).where(
            Account.student_id == invitation.student_id, Account.role == 'student', Account.status == 'active'))
        existing = db.scalar(select(Account.account_id).where(Account.username == data.username.casefold()))
        if not active or existing:
            raise HTTPException(422, '注册未完成，账号或邀请码不可用；已有账号请登录后绑定')
        parent = Parent(display_name=data.display_name)
        db.add(parent)
        db.flush()
        account = Account(username=data.username, password_hash=password_hash, role='parent',
                          status='active', parent_id=parent.parent_id)
        db.add(account)
        db.flush()
        obj = StudentParentBinding(parent_id=parent.parent_id, student_id=invitation.student_id,
                                  relation=data.relation, status='active', access_epoch=1)
        db.add(obj)
        db.flush()
        invitation.consumed_by, invitation.binding_id = account.account_id, obj.binding_id
        db.add(StudentAudit(account_id=account.account_id, kind='parent_registered', detail={'binding_id': obj.binding_id}))
    return {'created': True, 'message': '账号和绑定已创建，请登录'}
