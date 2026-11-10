"""Operational metadata only; never return endpoints, keys or student memories."""
from fastapi import APIRouter, HTTPException
from ..api import DB
from ..student_api import User
from ..services.diagnosis import write_transaction
from ..student_api import allowed
from .provider import health
from .audit import logger

router = APIRouter(prefix='/api/agent', tags=['Agent运行状态'])


def teacher(user):
    if user.role != 'teacher':
        raise HTTPException(403, '仅教师可查看运行状态')


@router.get('/providers/health')
def snapshot(user: User):
    teacher(user)
    return {'providers': health(), 'audit_dropped': logger().dropped}


@router.post('/providers/probe')
def probe(db: DB, user: User):
    teacher(user)
    with write_transaction(db):
        if not allowed(db, f'agent:probe:{user.account_id}', 2, consume=True):
            raise HTTPException(429, '健康探测过于频繁', headers={'Retry-After': '60'})
    return {'providers': health(probe=True), 'audit_dropped': logger().dropped}
