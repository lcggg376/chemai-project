"""Role guards and name resolution never search outside the current actor's scope."""
import re
from fastapi import HTTPException
from sqlalchemy import select
from ...auth import load_principal, teaching_classes
from ...models import Account, Student, Class, TeacherClassSubject, StudentParentBinding
from ...database import utcnow
from ...services import parent_access
from ...services.diagnosis import write_transaction
from ...services.adaptive_practice import relationship_valid
from ..tool_models import ToolRun
from .common import Context


def actor(db, user):
    if not db.dirty and not db.new:
        db.expire_all()
    now = load_principal(db, user.account_id)
    account = db.get(Account, user.account_id)
    if account.token_version != user.token_version or (now.role, now.profile_id, now.school_id) != (user.role, user.profile_id, user.school_id):
        raise HTTPException(401, '登录身份已失效')
    if user.role not in ('teacher', 'parent'):
        raise HTTPException(403, '当前角色不能使用此工具入口')


class ManagementContext(Context):
    def current(self, allow_expired=False):
        actor(self.db, self.user)
        run = self.db.get(ToolRun, self.run_id)
        if run is None or run.account_id != self.user.account_id:
            raise HTTPException(404, '工具运行不存在')
        if run.auth_version != self.user.token_version or not allow_expired and run.expires_at <= utcnow():
            raise HTTPException(409, '工具运行已失效')
        if self.user.role == 'parent':
            if run.persona != 'Parent':
                raise HTTPException(403, '家长不能使用教师工具角色')
            if run.scope:
                parent_access.binding(self.db, self.user, run.scope['student_id'], run.scope['access_epoch'], run.scope['binding_id'])
        elif run.persona not in ('Teacher', 'Tutor'):
            raise HTTPException(403, '工具运行角色不匹配')
        return run

    def guard(self):
        return self.current()


def classes(db, user):
    if user.role != 'teacher':
        raise HTTPException(403, '家长无班级范围权限')
    ids = select(TeacherClassSubject.class_id).where(TeacherClassSubject.teacher_id == user.profile_id,
        TeacherClassSubject.school_id == user.school_id, TeacherClassSubject.subject == '化学')
    return db.scalars(select(Class).where(Class.class_id.in_(ids), Class.school_id == user.school_id).order_by(Class.class_id)).all()


def people(db, user):
    if user.role == 'teacher':
        ids = [c.class_id for c in classes(db, user)]
        return db.scalars(select(Student).where(Student.class_id.in_(ids), Student.school_id == user.school_id).order_by(Student.student_id)).all()
    children = parent_access.children(db, user)['items']
    return db.scalars(select(Student).where(Student.student_id.in_([r['student_id'] for r in children])).order_by(Student.student_id)).all()


def teacher_student(db, user, ident):
    if user.role != 'teacher' or not relationship_valid(db, ident, user.profile_id, user.school_id):
        raise HTTPException(404, '学生不在当前任教范围')
    return db.get(Student, ident)


def student_view(s):
    return {'student_id': s.student_id, 'name': s.display_name, 'class_id': s.class_id, 'class_name': s.classroom.name}


def class_view(c):
    return {'class_id': c.class_id, 'name': c.name, 'grade_name': c.grade.name}


def normalized(text):
    digits = dict(zip('零〇一二三四五六七八九两', '001234567892'))
    def number(m):
        word = m[0]
        if '十' in word:
            left, right = word.split('十', 1)
            return str(int(digits.get(left, left) or 1)*10+int(digits.get(right, right) or 0))
        return ''.join(digits.get(c, c) for c in word)
    text = re.sub('[零〇一二三四五六七八九两十]+', number, text)
    return re.sub(r'[\s()（）第]', '', text).casefold()


def select_name(rows, ident, name, id_field, name_of):
    if ident:
        selected = next((r for r in rows if getattr(r, id_field) == ident), None)
        if selected is None:
            raise HTTPException(404, '对象不存在')
        if name and normalized(name) != normalized(name_of(selected)):
            raise HTTPException(409, 'ID与名称不一致，请重新选择')
        return [selected]
    if not name:
        return rows
    if name.isdecimal():
        return select_name(rows, int(name), '', id_field, name_of)
    exact = [r for r in rows if normalized(name_of(r)) == normalized(name)]
    return exact or [r for r in rows if normalized(name) in normalized(name_of(r))]


def candidates(rows, view, args, code='ambiguous_target'):
    values = [view(r) for r in rows]
    return {'state': 'needs_selection' if values else 'not_found', 'code': code if values else 'not_found',
            'candidates': values[args.offset:args.offset+args.limit], 'total': len(values),
            'offset': args.offset, 'limit': args.limit,
            'next_offset': args.offset+args.limit if args.offset+args.limit < len(values) else None}


def resolve(ctx, args, allow_class=False):
    ctx.guard()
    classroom = None
    if args.class_id or args.class_name:
        if ctx.user.role == 'parent':
            raise HTTPException(403, '家长只可查询当前孩子，不可按班级检索')
        allowed = classes(ctx.db, ctx.user)
        def aliases(c):
            return {normalized(c.name), normalized(c.grade.name+c.name)}
        if args.class_id:
            rows = [c for c in allowed if c.class_id == args.class_id]
            if not rows:
                raise HTTPException(404, '班级不存在')
            if args.class_name and normalized(args.class_name) not in aliases(rows[0]):
                raise HTTPException(409, '班级ID与名称不一致')
        else:
            exact = [c for c in allowed if normalized(args.class_name) in aliases(c)]
            rows = exact or [c for c in allowed if any(normalized(args.class_name) in n for n in aliases(c))]
        if len(rows) != 1:
            return None, None, candidates(rows, class_view, args)
        classroom = rows[0]
    if allow_class and classroom and not args.student_id and not args.student_name:
        return None, classroom, None
    rows = people(ctx.db, ctx.user)
    if classroom:
        rows = [s for s in rows if s.class_id == classroom.class_id]
    if ctx.user.role == 'parent':
        run = ctx.db.get(ToolRun, ctx.run_id)
        if run.scope:
            rows = [s for s in rows if s.student_id == run.scope['student_id']]
    rows = select_name(rows, args.student_id, args.student_name, 'student_id', lambda s: s.display_name)
    if not args.student_id and not args.student_name and ctx.user.role == 'teacher' and classroom is None:
        return None, None, {'state': 'not_found', 'code': 'missing_prerequisites'}
    if len(rows) != 1:
        return None, classroom, candidates(rows, student_view, args)
    student = rows[0]
    if ctx.user.role == 'parent':
        ident = student.student_id
        with write_transaction(ctx.db):
            run = ctx.guard()
            b = parent_access.binding(ctx.db, ctx.user, ident)
            if run.scope and run.scope['student_id'] != ident:
                raise HTTPException(409, '请为另一位孩子创建独立运行')
            run.scope = {'student_id': ident, 'binding_id': b.binding_id, 'access_epoch': b.access_epoch}
        student = ctx.db.get(Student, ident)
    return student, classroom, None
