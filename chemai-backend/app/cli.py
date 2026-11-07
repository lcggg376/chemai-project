"""Local-only provisioning. No public registration or default credentials."""

import argparse
from getpass import getpass

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from .auth import hash_password
from .database import make_engine, make_session_factory
from .models import (
    Account, Class, Grade, Parent, Role, School, Student, StudentParentBinding,
    Teacher, TeacherClassSubject,
)


def must_get(session, model, identity):
    if not isinstance(identity, int) or identity <= 0:
        raise ValueError("需要有效的记录标识")
    obj = session.get(model, identity)
    if obj is None:
        raise ValueError("引用的记录不存在")
    return obj


def create_account(session, *, username, password, role, display_name, school_id=None, class_id=None, student_number=None):
    username = username.strip().casefold()
    if not username or len(username) > 100 or session.scalar(select(Account).where(Account.username == username)):
        raise ValueError("登录名无效或已经存在")
    if role == Role.TEACHER:
        school = must_get(session, School, school_id)
        profile = Teacher(school=school, display_name=display_name, status="approved")
        key = "teacher"
    elif role == Role.STUDENT:
        classroom = must_get(session, Class, class_id)
        if not student_number or (school_id is not None and school_id != classroom.school_id):
            raise ValueError("学生需要校内学号且学校必须与班级一致")
        profile = Student(classroom=classroom, student_number=student_number, display_name=display_name)
        key = "student"
    elif role == Role.PARENT:
        profile, key = Parent(display_name=display_name), "parent"
    else:
        raise ValueError("未知角色")
    account = Account(username=username, password_hash=hash_password(password), role=role, **{key: profile})
    session.add(account)
    session.flush()
    return account


def parser():
    result = argparse.ArgumentParser(description="ChemAI 本地初始化，密码通过隐藏输入读取")
    commands = result.add_subparsers(dest="command", required=True)
    school = commands.add_parser("school")
    school.add_argument("--name", required=True)
    grade = commands.add_parser("grade")
    grade.add_argument("--school-id", required=True, type=int)
    grade.add_argument("--name", required=True)
    grade.add_argument("--year", required=True, type=int)
    classroom = commands.add_parser("class")
    classroom.add_argument("--grade-id", required=True, type=int)
    classroom.add_argument("--name", required=True)
    account = commands.add_parser("account")
    account.add_argument("--role", choices=list(Role), required=True)
    account.add_argument("--username", required=True)
    account.add_argument("--display-name", required=True)
    account.add_argument("--school-id", type=int)
    account.add_argument("--class-id", type=int)
    account.add_argument("--student-number")
    for name in ("teach", "unteach"):
        p = commands.add_parser(name)
        p.add_argument("--teacher-id", required=True, type=int)
        p.add_argument("--class-id", required=True, type=int)
        p.add_argument("--subject", default="化学")
    p = commands.add_parser("bind")
    p.add_argument("--parent-id", required=True, type=int)
    p.add_argument("--student-id", required=True, type=int)
    p.add_argument("--relation", choices=["father", "mother", "other"], default="other")
    for name in ("unbind", "activate-binding"):
        commands.add_parser(name).add_argument("--binding-id", required=True, type=int)
    for name in ("enable", "disable"):
        commands.add_parser(name).add_argument("--account-id", required=True, type=int)
    return result


def execute(session, args, password=None):
    command = args.command
    if command == "school":
        if session.scalar(select(School).where(School.name == args.name)):
            raise ValueError("学校已经存在，请使用其标识")
        obj = School(name=args.name)
    elif command == "grade":
        obj = Grade(school=must_get(session, School, args.school_id), name=args.name, year=args.year)
    elif command == "class":
        obj = Class(grade=must_get(session, Grade, args.grade_id), name=args.name)
    elif command == "account":
        obj = create_account(session, username=args.username, password=password, role=args.role,
                             display_name=args.display_name, school_id=args.school_id,
                             class_id=args.class_id, student_number=args.student_number)
    elif command in ("teach", "unteach"):
        teacher = must_get(session, Teacher, args.teacher_id)
        classroom = must_get(session, Class, args.class_id)
        if teacher.school_id != classroom.school_id:
            raise ValueError("教师和班级必须同校")
        obj = session.scalar(select(TeacherClassSubject).where(
            TeacherClassSubject.teacher_id == args.teacher_id, TeacherClassSubject.class_id == args.class_id,
            TeacherClassSubject.subject == args.subject))
        if command == "unteach":
            if obj is None:
                raise ValueError("任课关系不存在")
            session.delete(obj)
            return "任课关系已移除"
        if obj is not None:
            raise ValueError("任课关系已经存在")
        obj = TeacherClassSubject(teacher=teacher, classroom=classroom, subject=args.subject)
    elif command == "bind":
        obj = StudentParentBinding(parent=must_get(session, Parent, args.parent_id),
                                   student=must_get(session, Student, args.student_id), relation=args.relation, status="active")
    elif command in ("unbind", "activate-binding"):
        obj = must_get(session, StudentParentBinding, args.binding_id)
        obj.status = "inactive" if command == "unbind" else "active"
    elif command in ("enable", "disable"):
        obj = must_get(session, Account, args.account_id)
        obj.status = "active" if command == "enable" else "disabled"
    session.add(obj)
    session.flush()
    identity = obj.__mapper__.primary_key_from_instance(obj)[0]
    return f"{type(obj).__name__} id={identity}"


def main(argv=None):
    args = parser().parse_args(argv)
    engine = make_engine()
    try:
        password = None
        if args.command == "account":
            password = getpass("密码（12–128 个字符）: ")
            if password != getpass("再次输入密码: "):
                raise ValueError("两次密码不一致")
        with make_session_factory(engine).begin() as session:
            message = execute(session, args, password)
        print(message)
        return 0
    except (ValueError, IntegrityError):
        # No SQL parameters/hashes/passwords may reach CLI diagnostics.
        print("操作失败：输入、归属或唯一性冲突；未覆盖已有数据")
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
