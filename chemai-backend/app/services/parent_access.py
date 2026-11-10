"""Every parent read is tied to a live account and the current consent epoch."""
from fastapi import HTTPException
from sqlalchemy import select
from ..models import Account, Student, StudentParentBinding
from .student_evidence import identity


def binding(db, user, student_id, epoch=None, binding_id=None):
    identity(db, user, 'parent')
    obj = db.scalar(select(StudentParentBinding).where(
        StudentParentBinding.parent_id == user.profile_id,
        StudentParentBinding.student_id == student_id, StudentParentBinding.status == 'active'))
    active_student = db.scalar(select(Account.account_id).where(
        Account.student_id == student_id, Account.role == 'student', Account.status == 'active'))
    if (obj is None or not active_student or epoch is not None and obj.access_epoch != epoch
            or binding_id is not None and obj.binding_id != binding_id):
        raise HTTPException(404, '内容不存在或授权已撤销')
    return obj


def conversation(db, user, ident):
    from ..parent_models import ParentConversation
    identity(db, user, 'parent')
    obj = db.get(ParentConversation, ident)
    if obj is None or obj.account_id != user.account_id or obj.deleted:
        raise HTTPException(404, '会话不存在')
    binding(db, user, obj.student_id, obj.access_epoch, obj.binding_id)
    return obj


def children(db, user):
    identity(db, user, 'parent')
    rows = db.execute(select(StudentParentBinding, Student).join(Student,
        Student.student_id == StudentParentBinding.student_id).join(Account, Account.student_id == Student.student_id)
        .where(StudentParentBinding.parent_id == user.profile_id, StudentParentBinding.status == 'active',
               Account.role == 'student', Account.status == 'active').order_by(Student.student_id)).all()
    return {'items': [{'student_id': s.student_id, 'name': s.display_name,
        'class_name': s.classroom.name, 'binding_id': b.binding_id, 'access_epoch': b.access_epoch,
        'relation': b.relation} for b, s in rows]}
