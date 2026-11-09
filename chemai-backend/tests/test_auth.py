import secrets
import time
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from jose import jwt
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import cli
from app.auth import (
    AuthSettings, Permission, Principal, create_access_token,
    hash_password, own_attempt, require_permission, verify_password,
)
from app.models import (
    Account, Class, Diagnosis, ExamBank, ExamPaper, Parent, Role, Student,
    StudentParentBinding, Teacher, TeacherClassSubject,
)
from main import create_app
from test_models import teaching_data

PASSWORD = "Test password with spaces 123"
TEST_HASH = hash_password(PASSWORD)


@pytest.fixture
def seeded(engine):
    with Session(engine) as session:
        school, student, question, paper, _, record, _ = teaching_data(session)
        school2, student2, _, paper2, _, _, _ = teaching_data(session)
        teacher = session.get(Teacher, paper.teacher_id)
        teacher2 = session.get(Teacher, paper2.teacher_id)
        teacher.status = teacher2.status = "approved"
        colleague = Teacher(school=school, display_name="同校其他教师", status="approved")
        classroom2 = Class(grade=student.classroom.grade, name="非任教班级")
        other_student = Student(classroom=student.classroom, student_number="other", display_name="同班学生")
        parent = Parent(display_name="家长甲")
        unbound = Parent(display_name="未绑定家长")
        session.add_all([colleague, classroom2, other_student, parent, unbound])
        session.flush()
        outside = Student(classroom=classroom2, student_number="outside", display_name="非任教学生")
        session.add(outside)
        session.flush()
        people = {"teacher": ("teacher", teacher), "student": ("student", student), "parent": ("parent", parent),
                  "teacher2": ("teacher", teacher2), "student2": ("student", student2),
                  "colleague": ("teacher", colleague), "other": ("student", other_student), "unbound": ("parent", unbound)}
        accounts = {}
        for name, (role, profile) in people.items():
            account = Account(username=name, password_hash=TEST_HASH, role=role, **{role: profile})
            session.add(account)
            accounts[name] = account
        binding = StudentParentBinding(parent=parent, student=student, status="active")
        session.add_all([binding, StudentParentBinding(parent=parent, student=student2, status="active"),
                         StudentParentBinding(parent=parent, student=other_student, status="inactive"),
                         StudentParentBinding(parent=parent, student=outside, status="pending"),
                         Diagnosis(student=student, record=record, weak_knowledge_points=[{"name": "化学式", "error_rate": 0.8}],
                                   suggestions=["复习化学式"], barrier_profile={"concept": 0.5, "reading": 0.3, "expression": 0.2})])
        session.commit()
        return {"student": student.student_id, "student2": student2.student_id, "other": other_student.student_id,
                "outside": outside.student_id, "class": student.class_id, "class2": classroom2.class_id,
                "school2class": student2.class_id, "paper": paper.paper_id, "paper2": paper2.paper_id,
                "bank": question.bank_id, "binding": binding.binding_id,
                "teacher_id": teacher.teacher_id, "accounts": {name: a.account_id for name, a in accounts.items()}}


@pytest.fixture
def settings():
    return AuthSettings(secrets.token_hex(32))


@pytest.fixture
def client(engine, seeded, settings):
    with TestClient(create_app(settings, engine, warning_worker=False)) as client:
        yield client


def login(client, name="teacher"):
    response = client.post("/api/auth/login", data={"username": name, "password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["access_token"]}


@pytest.mark.parametrize("name", ["teacher", "student", "parent"])
def test_three_role_login(client, name):
    response = client.post("/api/auth/login", data={"username": " " + name.upper() + " ", "password": PASSWORD})
    assert response.status_code == 200
    token = response.json()
    assert token["expires_in"] == 1800 and token["token_type"] == "bearer"
    identity = client.get("/api/auth/me", headers={"Authorization": "Bearer " + token["access_token"]}).json()
    assert identity["role"] == name
    assert set(identity) == {"account_id", "username", "role", "profile_id"}


def test_login_failures_indistinguishable(client, engine, seeded):
    with Session(engine) as session:
        session.get(Account, seeded["accounts"]["student"]).status = "disabled"
        session.commit()
    responses = [client.post("/api/auth/login", data={"username": user, "password": password})
                 for user, password in [("teacher", "wrong"), ("not-existing", PASSWORD), ("student", PASSWORD)]]
    assert all(r.status_code == 401 and r.headers["www-authenticate"] == "Bearer" for r in responses)
    assert len({r.text for r in responses}) == 1


@pytest.mark.parametrize("path", ["/api/auth/me", "/api/auth/me/", "/api/auth/new", "/api/unknown", "/api/exam-banks", "/api/exams"])
def test_middleware_protects_paths_by_default(client, path):
    assert client.get(path).status_code == 401


def test_exact_public_paths(client):
    assert client.get("/").json() == {"message": "ChemAI API is running"}
    assert client.get("/docs").status_code == 200
    assert client.get("/openapi.json").status_code == 200
    assert client.post("/api/auth/login/", data={}).status_code == 401


@pytest.mark.parametrize("case", ["expired", "future", "signature", "algorithm", "missing-exp", "missing-iat", "missing-sub",
                                  "sub-format", "sub-overflow", "null-exp", "float-exp", "boolean-iat", "reversed-time", "garbage"])
def test_invalid_tokens(client, settings, seeded, case):
    now = int(time.time())
    claims = {"sub": str(seeded["accounts"]["teacher"]), "iat": now, "exp": now + 100}
    key, algorithm = settings.secret_key, "HS256"
    if case == "expired":
        claims.update(iat=now - 200, exp=now - 100)
    elif case == "future":
        claims.update(iat=now + 100)
    elif case == "signature":
        key = "different-key" * 4
    elif case == "algorithm":
        algorithm = "HS512"
    elif case.startswith("missing-"):
        del claims[case.removeprefix("missing-")]
    elif case == "sub-format":
        claims["sub"] = "1e3"
    elif case == "sub-overflow":
        claims["sub"] = str(2**64)
    elif case == "null-exp":
        claims["exp"] = None
    elif case == "float-exp":
        claims["exp"] = float(now + 100)
    elif case == "boolean-iat":
        claims["iat"] = True
    elif case == "reversed-time":
        claims.update(iat=now, exp=now)
    token = jwt.encode(claims, key, algorithm=algorithm) if case != "garbage" else "not.a.valid.jwt"
    response = client.get("/api/auth/me", headers={"Authorization": "Bearer " + token})
    assert response.status_code == 401
    assert token not in response.text


@pytest.mark.parametrize("header", ["Basic abc", "Bearer", "Bearer a b"])
def test_malformed_authorization(client, header):
    assert client.get("/api/auth/me", headers={"Authorization": header}).status_code == 401


def test_duplicate_authorization_rejected(client):
    header = login(client)["Authorization"]
    assert client.get("/api/auth/me", headers=[("Authorization", header), ("Authorization", header)]).status_code == 401


def test_role_claim_does_not_override_database(client, settings, seeded):
    now = int(time.time())
    token = jwt.encode({"sub": str(seeded["accounts"]["student"]), "role": "teacher", "iat": now, "exp": now + 300},
                       settings.secret_key, algorithm="HS256")
    assert client.get("/api/exam-banks", headers={"Authorization": "Bearer " + token}).status_code == 403


@pytest.mark.parametrize("name", ["student", "parent"])
def test_role_denials_for_management(client, seeded, name):
    headers = login(client, name)
    for method, path, data in [("GET", "/api/exam-banks", None), ("POST", "/api/exam-banks", {"name": "forbidden"}),
                               ("GET", "/api/exams", None), ("POST", "/api/exams", {"name": "bad", "class_id": seeded["class"]}),
                               ("GET", f"/api/classes/{seeded['class']}/students", None)]:
        assert client.request(method, path, headers=headers, json=data).status_code == 403


def test_class_and_bank_isolation(client, seeded):
    headers = login(client)
    assert client.get(f"/api/classes/{seeded['class']}/students", headers=headers).json()["total"] == 2
    for class_id in [seeded["class2"], seeded["school2class"], 99999]:
        assert client.get(f"/api/classes/{class_id}/students", headers=headers).status_code == 404
    assert client.get("/api/exam-banks", headers=headers).json()["total"] == 1
    for name in ["teacher2", "colleague"]:
        assert client.get(f"/api/exam-banks/{seeded['bank']}", headers=login(client, name)).status_code == 404
    assert client.get("/api/exam-banks?limit=0", headers=headers).status_code == 422
    assert client.get("/api/exam-banks?offset=-1", headers=headers).status_code == 422
    assert client.get("/api/exam-banks?limit=101", headers=headers).status_code == 422
    assert client.get(f"/api/exam-banks/{2**64}", headers=headers).status_code == 422
    assert client.get(f"/api/exam-banks?offset={2**64}", headers=headers).status_code == 422


def test_teacher_management(client, seeded):
    headers = login(client)
    bank = client.post("/api/exam-banks", headers=headers, json={"name": "新题库"})
    assert bank.status_code == 201
    path = f"/api/exam-banks/{bank.json()['bank_id']}"
    assert client.put(path, headers=headers, json={"name": "重命名"}).json()["name"] == "重命名"
    assert client.put(path, headers=login(client, "colleague"), json={"name": "越权"}).status_code == 404
    assert client.delete(path, headers=headers).status_code == 204
    assert client.delete(f"/api/exam-banks/{seeded['bank']}", headers=headers).status_code == 204
    exam = client.post("/api/exams", headers=headers, json={"name": "新考试", "class_id": seeded["class"]})
    assert exam.status_code == 201
    exam_path = f"/api/exams/{exam.json()['paper_id']}"
    assert client.put(exam_path, headers=headers, json={"name": "新名字", "class_id": seeded["class"]}).status_code == 200
    assert client.get(exam_path, headers=login(client, "colleague")).status_code == 404
    assert client.delete(exam_path, headers=headers).status_code == 204
    assert client.post("/api/exams", headers=headers, json={"name": "跨班", "class_id": seeded["class2"]}).status_code == 404
    assert client.get(f"/api/exams/{seeded['paper2']}", headers=headers).status_code == 404
    assert client.post("/api/exam-banks", headers=headers, json={"name": "伪造", "teacher_id": 999}).status_code == 422


@pytest.mark.parametrize("name,student_key,expected", [
    ("student", "student", 200), ("student", "other", 404), ("student", "student2", 404),
    ("teacher", "student", 200), ("teacher", "outside", 404), ("teacher", "student2", 404),
    ("parent", "student", 200), ("parent", "student2", 200), ("parent", "other", 404),
    ("parent", "outside", 404), ("unbound", "student", 404),
])
def test_report_object_permissions(client, seeded, name, student_key, expected):
    response = client.get(f"/api/students/{seeded[student_key]}/learning-summary", headers=login(client, name))
    assert response.status_code == expected
    if expected == 200:
        assert set(response.json()) == {"student_id", "display_name", "scores", "diagnoses", "reviews"}
        assert not any(key in response.text for key in ["password", "student_number", "student_answer", '"answer"', "rank", "average_score"])


@pytest.mark.parametrize("kind,expected", [("binding", 404), ("teaching", 404), ("account", 401), ("teacher-status", 401)])
def test_immediate_revocation(client, engine, seeded, kind, expected):
    headers = login(client, "parent" if kind == "binding" else "teacher")
    with Session(engine) as session:
        if kind == "binding":
            session.get(StudentParentBinding, seeded["binding"]).status = "inactive"
        elif kind == "account":
            session.get(Account, seeded["accounts"]["teacher"]).status = "disabled"
        elif kind == "teacher-status":
            session.get(Teacher, seeded["teacher_id"]).status = "rejected"
        else:
            session.delete(session.scalar(select(TeacherClassSubject).where(TeacherClassSubject.teacher_id == seeded["teacher_id"])))
        session.commit()
    assert client.get(f"/api/students/{seeded['student']}/learning-summary", headers=headers).status_code == expected


@pytest.mark.parametrize("role", list(Role))
def test_answer_permission_is_student_only(role):
    principal = Principal(1, "test", role, 1)
    dependency = require_permission(Permission.ANSWER_SUBMIT)
    if role == Role.STUDENT:
        assert dependency(principal) is principal
    else:
        with pytest.raises(HTTPException) as exc:
            dependency(principal)
        assert exc.value.status_code == 403


@pytest.mark.parametrize("secret", ["", "short"])
def test_missing_or_short_secret_fails_startup(monkeypatch, secret):
    monkeypatch.setenv("JWT_SECRET_KEY", secret)
    with pytest.raises(ValueError, match="JWT_SECRET_KEY"):
        with TestClient(create_app()):
            pass


@pytest.mark.parametrize("value", ["0", "-1", "bad", "1.5", "10081"])
def test_invalid_expiry_fails_startup(monkeypatch, value):
    monkeypatch.setenv("JWT_SECRET_KEY", secrets.token_hex(32))
    monkeypatch.setenv("ACCESS_TOKEN_EXPIRE_MINUTES", value)
    with pytest.raises(ValueError, match="ACCESS_TOKEN_EXPIRE_MINUTES"):
        with TestClient(create_app()):
            pass


def test_password_validation_and_error_redaction(client):
    for data in [{"username": "teacher"}, {"username": "teacher", "password": "super-sensitive" * 20}]:
        response = client.post("/api/auth/login", data=data)
        assert response.status_code == 422 and "super-sensitive" not in response.text
    assert not verify_password("anything", "invalid-hash")
    with pytest.raises(ValueError):
        hash_password("short")


def test_cli_provisioning_and_conflicts(engine, monkeypatch, capsys):
    monkeypatch.setenv("DATABASE_URL", str(engine.url))
    assert cli.main(["school", "--name", "CLI学校"]) == 0
    assert cli.main(["grade", "--school-id", "1", "--name", "高一", "--year", "2026"]) == 0
    assert cli.main(["class", "--grade-id", "1", "--name", "一班"]) == 0
    for role, extra in [("teacher", ["--school-id", "1"]), ("student", ["--class-id", "1", "--student-number", "01"]), ("parent", [])]:
        monkeypatch.setattr(cli, "getpass", lambda _: PASSWORD)
        assert cli.main(["account", "--role", role, "--username", role, "--display-name", role, *extra]) == 0
    assert cli.main(["teach", "--teacher-id", "1", "--class-id", "1"]) == 0
    assert cli.main(["bind", "--parent-id", "1", "--student-id", "1"]) == 0
    assert cli.main(["bind", "--parent-id", "1", "--student-id", "1"]) == 1
    assert cli.main(["unbind", "--binding-id", "1"]) == 0
    assert cli.main(["activate-binding", "--binding-id", "1"]) == 0
    assert cli.main(["disable", "--account-id", "1"]) == 0
    assert cli.main(["enable", "--account-id", "1"]) == 0
    assert cli.main(["unteach", "--teacher-id", "1", "--class-id", "1"]) == 0
    assert cli.main(["account", "--role", "parent", "--username", " PARENT ", "--display-name", "duplicate"]) == 1
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Parent)) == 1
        assert verify_password(PASSWORD, session.get(Account, 1).password_hash)
    assert cli.main(["school", "--name", "另一学校"]) == 0
    assert cli.main(["grade", "--school-id", "2", "--name", "高一", "--year", "2026"]) == 0
    assert cli.main(["class", "--grade-id", "2", "--name", "一班"]) == 0
    assert cli.main(["teach", "--teacher-id", "1", "--class-id", "2"]) == 1
    assert cli.main(["teach", "--teacher-id", "1", "--class-id", "1"]) == 0
    with TestClient(create_app(AuthSettings(secrets.token_hex(32)), engine, warning_worker=False)) as client:
        for role in ("teacher", "student", "parent"):
            headers = login(client, role)
            assert client.get("/api/auth/me", headers=headers).json()["role"] == role
            assert client.get("/api/students/1/learning-summary", headers=headers).status_code == 200
    output = capsys.readouterr().out
    assert PASSWORD not in output and "$argon2" not in output


def test_cli_password_mismatch_and_invalid_class_rollback(engine, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", str(engine.url))
    replies = iter([PASSWORD, "different password"])
    monkeypatch.setattr(cli, "getpass", lambda _: next(replies))
    assert cli.main(["account", "--role", "parent", "--username", "parent", "--display-name", "parent"]) == 1
    monkeypatch.setattr(cli, "getpass", lambda _: PASSWORD)
    assert cli.main(["account", "--role", "student", "--username", "student", "--display-name", "alias", "--class-id", "999", "--student-number", "01"]) == 1
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Account)) == 0


def test_student_answer_ownership_guard(engine, seeded):
    with Session(engine) as session:
        from app.models import ExamRecord
        record = session.scalar(select(ExamRecord).where(ExamRecord.student_id == seeded["student"]))
        principal = Principal(1, "student", Role.STUDENT, seeded["student"])
        assert own_attempt(session, principal, record.record_id) is record
        with pytest.raises(HTTPException) as exc:
            own_attempt(session, Principal(2, "other", Role.STUDENT, seeded["other"]), record.record_id)
        assert exc.value.status_code == 404


def test_no_account_and_deleted_account_tokens(client, settings, seeded, engine):
    token = create_access_token(999999, settings)
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer " + token}).status_code == 401
    headers = login(client, "other")
    with Session(engine) as session:
        session.delete(session.get(Account, seeded["accounts"]["other"]))
        session.commit()
    assert client.get("/api/auth/me", headers=headers).status_code == 401


def test_empty_report_and_no_cross_role_payloads(client, seeded):
    report = client.get(f"/api/students/{seeded['other']}/learning-summary", headers=login(client, "other"))
    assert report.status_code == 200
    assert report.json()["scores"] == report.json()["diagnoses"] == report.json()["reviews"] == []
    assert client.get("/api/exam-banks?role=teacher&school_id=1", headers=login(client, "student")).status_code == 403


def test_cli_failures_are_atomic_and_password_spaces_preserved(engine, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", str(engine.url))
    monkeypatch.setattr(cli, "getpass", lambda _: "tiny")
    assert cli.main(["account", "--role", "parent", "--username", "parent", "--display-name", "parent"]) == 1
    spaced = "  Password with spaces 123  "
    monkeypatch.setattr(cli, "getpass", lambda _: spaced)
    assert cli.main(["account", "--role", "parent", "--username", "parent", "--display-name", "parent"]) == 0
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Parent)) == 1
        assert verify_password(spaced, session.get(Account, 1).password_hash)
        assert not verify_password(spaced.strip(), session.get(Account, 1).password_hash)


@pytest.mark.parametrize("role", ["student", "parent"])
@pytest.mark.parametrize("method,resource", [("PUT", "bank"), ("DELETE", "bank"), ("PUT", "exam"), ("DELETE", "exam")])
def test_non_teachers_cannot_update_or_delete_resources(client, seeded, role, method, resource):
    if resource == "bank":
        path, payload = f"/api/exam-banks/{seeded['bank']}", {"name": "越权改名"}
    else:
        path, payload = f"/api/exams/{seeded['paper']}", {"name": "越权改名", "class_id": seeded["class"]}
    assert client.request(method, path, headers=login(client, role), json=payload).status_code == 403


@pytest.mark.parametrize("role", ["colleague", "teacher2"])
@pytest.mark.parametrize("method,resource", [("PUT", "bank"), ("DELETE", "bank"), ("PUT", "exam"), ("DELETE", "exam")])
def test_other_teachers_cannot_mutate_same_school_or_cross_school_resources(client, seeded, role, method, resource):
    if resource == "bank":
        path, payload = f"/api/exam-banks/{seeded['bank']}", {"name": "越权改名"}
    else:
        path, payload = f"/api/exams/{seeded['paper']}", {"name": "越权改名", "class_id": seeded["class"]}
    assert client.request(method, path, headers=login(client, role), json=payload).status_code == 404


def test_concurrent_requests_do_not_share_identity(client):
    users = ["teacher", "student", "parent"]
    headers = {user: login(client, user) for user in users}
    with ThreadPoolExecutor(max_workers=3) as pool:
        futures = {user: pool.submit(client.get, "/api/auth/me", headers=headers[user]) for user in users}
        for user, future in futures.items():
            response = future.result()
            assert response.status_code == 200
            assert response.json()["username"] == user
            assert response.json()["role"] == user
    assert client.get("/api/auth/me").status_code == 401


def test_current_database_role_replaces_previous_role_without_new_token(client, engine, seeded):
    headers = login(client, "teacher")
    with Session(engine) as session:
        account = session.get(Account, seeded["accounts"]["teacher"])
        account.teacher_id = None
        account.parent = Parent(display_name="切换后的家长档案")
        account.role = "parent"
        session.commit()
    assert client.get("/api/auth/me", headers=headers).json()["role"] == "parent"
    assert client.get("/api/exam-banks", headers=headers).status_code == 403
    assert client.get(f"/api/students/{seeded['student']}/learning-summary", headers=headers).status_code == 404


def test_bearer_scheme_case_insensitive_and_oversized_tokens_rejected(client):
    headers = login(client)
    token = headers["Authorization"].split()[1]
    assert client.get("/api/auth/me", headers={"Authorization": "bEaReR " + token}).status_code == 200
    assert client.get("/api/auth/me", headers={"Authorization": "Bearer " + "x" * 8193}).status_code == 401
