"""Diagnosis/student tools: isolated DB, real transactions, scripted model transport."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from uuid import uuid4
import json
import httpx
import pytest
from sqlalchemy import select, func, text
from sqlalchemy.orm import Session
from app.auth import load_principal
from app.database import make_session_factory, utcnow
from app.models import (Account, Student, TeacherClassSubject, StudentParentBinding, ExamRecord,
                        ExamBank, Class, StudentAnswer, DiagnosisJob)
from app.student_models import StudentPlan, StudentRun, StudentPlanLink
from app.practice_models import PracticeAssignment, PracticeRecipient, PracticeSession, PracticeAnswer
from app.parent_models import Notification, Delivery, NotificationEvent
from app.agent.tool_models import ToolRun, ToolAction
from app.agent.management_models import PlanDraft, PlanDelivery, PracticePreview, PreviewStudent
from app.agent.tools import teacher, practice_tools
from app.agent.tools.management_access import ManagementContext
from app.services import learning_notifications
from test_auth import seeded, settings, login
from test_student import client
from test_question_bank_tools import call, confirm, model_http
REAL_HTTP_CLIENT = httpx.Client


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    monkeypatch.setenv('AGENT_STORAGE_DIR', str(tmp_path/'agent'))
    for name in ('LLM_API_KEY', 'LLM_MODEL', 'LLM_BASE_URL', 'AGENT_PROVIDERS_JSON'):
        monkeypatch.delenv(name, raising=False)


def run(client, h, persona=None):
    result = client.post('/api/agent/tool-runs', headers=h, json={'persona': persona} if persona else {})
    assert result.status_code == 201, result.text
    return result.json()['run_id']


def plan_data(topic='化学式', **change):
    return {'title': '七日化学巩固', 'tasks': [{'day': i, 'knowledge_point': topic, 'count': 1,
           'mode': 'adaptive', 'source_id': None, **change} for i in range(1, 8)]}


def draft_plan(client, monkeypatch, seeded, h=None, content=None):
    h = h or login(client)
    rid = run(client, h)
    model_http(monkeypatch, [content or plan_data()])
    out = call(client, rid, 'generate_learning_plan', {'student_id': seeded['student'], 'knowledge_points': ['化学式']}, h)
    assert out['status'] == 'ok', out
    return rid, out['data']


def send(client, rid, draft, sid, h=None, expected=200):
    return call(client, rid, 'send_learning_plan', {'student_id': sid, 'plan_draft_id': draft['plan_draft_id'],
                'expected_revision': draft['revision']}, h, expected=expected)


def test_registry_contracts_and_roles(client):
    h, p = login(client), login(client, 'parent')
    catalog = client.get('/api/agent/tools', headers=h).json()['tools']
    from app.agent.tools.content_registry import TOOLS
    assert len([r for r in catalog if r['name'] not in TOOLS]) == 14
    assert {r['name'] for r in client.get('/api/agent/tools', headers=p).json()['tools'] if r['name'] not in TOOLS} == {'diagnose_barrier', 'weekly_report'}
    assert len([r for r in teacher.schemas('Tutor') if r['function']['name'] not in TOOLS]) == 7
    assert len([r for r in teacher.schemas('Parent') if r['function']['name'] not in TOOLS]) == 2
    rid = run(client, p)
    assert client.post('/api/agent/tool-runs', headers=p, json={'persona': 'Teacher'}).status_code == 403
    call(client, rid, 'show_students', {}, p, expected=403)
    assert call(client, run(client, h), 'diagnose_barrier', {'teacher_id': 999}, h)['status'] == 'invalid_arguments'
    assert call(client, run(client, h), 'assign_adaptive_practice', {'knowledge_points': ['化学式'], 'approve': True}, h)['status'] == 'invalid_arguments'
    assert client.get('/api/agent/tools', headers=login(client, 'student')).status_code == 403


def test_diagnosis_two_modes_unknown_legacy_and_no_mutations(client, engine, seeded):
    h = login(client); rid = run(client, h)
    before = client.get('/api/workbench/questions', headers=h).json()['total']
    out = call(client, rid, 'diagnose_barrier', {'student_id': seeded['student']}, h)
    assert out['status'] == 'not_found', out
    assert out['data']['report']['state'] == 'unknown'
    out = call(client, rid, 'diagnose_barrier', {'class_id': seeded['class']}, h)
    assert out['data']['mode'] == 'class' and out['data']['coverage']['class_total'] == 2
    assert out['data']['coverage']['covered'] == 0
    assert set(out['data']['distributions']) == {'legacy-three-v1', 'diagnosis-four-v1'}
    out = call(client, rid, 'show_diagnosis', {'student_id': seeded['student']}, h)
    assert out['data']['component'] == 'diagnosis_panel' and out['data']['path'] == '/diagnosis'
    assert client.get('/api/workbench/questions', headers=h).json()['total'] == before
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(DiagnosisJob)) == 0


def test_name_normalization_candidates_id_conflict_and_students_modes(client, engine, seeded):
    h = login(client)
    with Session(engine) as db:
        c = db.get(Class, seeded['class']); c.name = '1班'; c.grade.name = '高一'
        for i in range(2):
            db.add(Student(class_id=c.class_id, school_id=c.school_id, display_name='同名学生', student_number='new-'+str(i)))
        db.commit()
    rid = run(client, h)
    out = call(client, rid, 'show_students', {}, h)
    assert out['data']['mode'] == 'classes'
    out = client.post('/api/agent/student-query', headers=h, json={'class_name': '高一（一）班', 'limit': 2}).json()
    assert out['mode'] == 'students' and out['total'] == 4 and out['next_offset'] == 2, out
    out = call(client, rid, 'diagnose_barrier', {'class_name': '高一一班', 'student_name': '同名学生'}, h)
    assert out['status'] == 'needs_selection' and len(out['data']['candidates']) == 2
    call(client, rid, 'diagnose_barrier', {'student_id': seeded['student'], 'student_name': '不同姓名'}, h, expected=409)
    call(client, run(client, h), 'show_students', {'class_id': seeded['school2class']}, h, expected=404)
    out = client.post('/api/agent/student-query', headers=h, json={'barrier_filter': 'unknown'}).json()
    assert out['mode'] == 'filtered' and out['filtered_total'] == 4


def test_parent_child_binding_replay_revoke_and_hidden_fields(client, engine, seeded):
    p = login(client, 'parent'); rid = run(client, p)
    out = call(client, rid, 'diagnose_barrier', {}, p)
    assert out['status'] == 'needs_selection' and len(out['data']['candidates']) == 2
    out = call(client, rid, 'diagnose_barrier', {'student_id': seeded['student']}, p, 'child-one')
    assert out['data']['report']['student']['student_id'] == seeded['student']
    assert not any(k in str(out) for k in ('student_answer', 'answers', 'password_hash', 'events', 'PRIVATE'))
    call(client, rid, 'weekly_report', {'student_id': seeded['student2']}, p, expected=404)
    with Session(engine) as db:
        b = db.get(StudentParentBinding, seeded['binding']); b.status = 'inactive'; b.access_epoch += 1; db.commit()
    call(client, rid, 'diagnose_barrier', {'student_id': seeded['student']}, p, 'child-one', expected=404)
    assert client.get(f'/api/agent/tool-runs/{rid}', headers=p).status_code == 404


def test_parent_configuration_revocation_hides_result_and_arguments(client, seeded, monkeypatch):
    from dataclasses import replace
    from app.agent import persona
    p = login(client, 'parent')
    rid = run(client, p)
    original = call(client, rid, 'diagnose_barrier', {'student_id': seeded['student']}, p, 'child')
    assert original['status'] in ('ok', 'not_found') and original['data']['report']['student']['student_id'] == seeded['student']
    original = persona.snapshot
    def restricted(role, *args, **kwargs):
        selected = original(role, *args, **kwargs)
        if role != 'Parent':
            return selected
        access = selected.profile.data_access.model_copy(update={'can_see': ('own_child_scores',)})
        return replace(selected, profile=selected.profile.model_copy(update={'data_access': access}))
    monkeypatch.setattr(persona, 'snapshot', restricted)
    history = client.get(f'/api/agent/tool-runs/{rid}', headers=p).json()['calls']['child']
    assert history['result']['status'] == 'not_found' and history['arguments'] == {}
    assert client.get('/api/agent/tools?persona=Parent', headers=p).json()['tools'] == []


def test_weekly_empty_period_no_model_and_teacher_parent_sources(client, seeded):
    h = login(client)
    out = call(client, run(client, h), 'weekly_report', {'student_id': seeded['student']}, h)
    assert out['data']['summary_status'] == 'insufficient_evidence' and out['data']['text'] == ''
    assert out['data']['period']['timezone'] == 'Asia/Shanghai'
    call(client, run(client, h), 'weekly_report', {'student_id': seeded['student'], 'week_start': '2026-11-10'}, h, expected=422)
    p = login(client, 'parent')
    out = call(client, run(client, p), 'weekly_report', {'student_id': seeded['student']}, p)
    assert not any(k in str(out) for k in ('student_answer', 'answers', 'events'))


def test_whole_class_preview_approval_cancel_and_one_assignment(client, engine, seeded):
    h = login(client)
    with Session(engine) as db:
        c = db.get(Class, seeded['class'])
        db.add_all([Student(class_id=c.class_id, school_id=c.school_id, display_name='学生'+str(i), student_number='bulk-'+str(i)) for i in range(7)])
        db.commit()
    rid = run(client, h)
    out = call(client, rid, 'assign_adaptive_practice', {'class_id': seeded['class'], 'knowledge_points': ['化学式'], 'question_count': 3}, h)
    assert out['status'] == 'pending_approval', out
    preview = out['data']
    assert preview['recipient_count'] == preview['completed_count'] == 9
    assert all(r['parameters']['parameters']['base_zpd'] == 'medium' for r in preview['students'])
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(PracticeAssignment)) == 0
        assert db.scalar(select(func.count()).select_from(PracticeSession)) == 0
    aid = preview['action_id']
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: confirm(client, aid, h=h), range(2)))
    assert results[0]['receipt']['assignment_id'] == results[1]['receipt']['assignment_id']
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(PracticeAssignment)) == 1
        assert db.scalar(select(func.count()).select_from(PracticeRecipient)) == 9
    assert results[0]['receipt']['questions_generated'] is False
    other = call(client, run(client, h), 'assign_adaptive_practice', {'student_ids': [seeded['student']], 'knowledge_points': ['化学式']}, h)
    confirm(client, other['data']['action_id'], approve=False, h=h)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(PracticeAssignment)) == 1


def test_approval_detects_roster_changes_and_large_preview_resumes(client, engine, seeded):
    h = login(client)
    args = {'class_id': seeded['class'], 'knowledge_points': ['化学式']}
    out = call(client, run(client, h), 'assign_adaptive_practice', args, h)
    with Session(engine) as db:
        c = db.get(Class, seeded['class'])
        db.add_all([Student(class_id=c.class_id, school_id=c.school_id, display_name='大班'+str(i), student_number='large-'+str(i)) for i in range(51)])
        db.commit()
    confirm(client, out['data']['action_id'], h=h, expected=409)
    out = call(client, run(client, h), 'assign_adaptive_practice', args, h)
    assert out['status'] == 'in_progress' and out['data']['recipient_count'] == 53, out
    ident = out['data']['preview_id']; factory = make_session_factory(engine)
    assert practice_tools.process_one(factory, ident)
    partial = client.get('/api/agent/practice-previews/'+ident, headers=h).json()
    assert partial['completed_count'] == 50 and partial['action_id'] is None
    # Recreate the worker context to represent a restart between batches.
    assert practice_tools.process_one(make_session_factory(engine), ident)
    ready = client.get('/api/agent/practice-previews/'+ident+'?offset=50', headers=h).json()
    assert ready['completed_count'] == 53 and len(ready['students']) == 3 and ready['action_id']
    confirm(client, ready['action_id'], h=h)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(PracticeRecipient)) == 53


def test_empty_class_exam_scope_and_revoked_assignment_history(client, engine, seeded):
    h = login(client)
    teacher_id = client.get('/api/auth/me', headers=h).json()['profile_id']
    with Session(engine) as db:
        c = db.get(Class, seeded['class'])
        empty = Class(grade_id=c.grade_id, school_id=c.school_id, name='空班')
        db.add(empty); db.flush()
        db.add(TeacherClassSubject(teacher_id=teacher_id, class_id=empty.class_id, school_id=c.school_id))
        db.commit(); empty_id = empty.class_id
    call(client, run(client, h), 'diagnose_barrier', {'class_id': empty_id, 'paper_id': 99999}, h, expected=404)
    rid = run(client, h)
    result = call(client, rid, 'assign_adaptive_practice', {'class_id': seeded['class'], 'knowledge_points': ['化学式']}, h)
    assert result['data']['action_id']
    with Session(engine) as db:
        for relation in db.scalars(select(TeacherClassSubject).where(TeacherClassSubject.teacher_id == teacher_id, TeacherClassSubject.class_id == seeded['class'])):
            db.delete(relation)
        db.commit()
    history = client.get('/api/agent/tool-runs/'+rid, headers=h)
    assert history.status_code == 200, history.text
    assert history.json()['actions'] == []
    assert all(c['result']['data'] == {} for c in history.json()['calls'].values())


def test_plan_generate_edit_send_receipt_and_student_pending_activation(client, monkeypatch, engine, seeded):
    h, s = login(client), login(client, 'student')
    rid, d = draft_plan(client, monkeypatch, seeded, h)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(StudentPlan)) == 0
        assert db.scalar(select(func.count()).select_from(NotificationEvent)) == 0
    edit = client.put('/api/agent/plan-drafts/'+d['plan_draft_id'], headers=h,
                      json={'expected_revision': 1, 'plan_data': {**plan_data(), 'title': '教师核对的七日计划'}})
    assert edit.status_code == 200, edit.text
    send(client, rid, d, seeded['student'], h, expected=409)
    d = edit.json()
    out = send(client, rid, d, seeded['student'], h)
    assert out['status'] == 'ok', out
    result = out['data']; pid = result['plan_id']
    assert result['state'] == 'draft' and result['activation_required'] and result['notification_state'] == 'queued'
    # A new logical run cannot duplicate delivery of the same source version.
    again = send(client, run(client, h), d, seeded['student'], h)
    assert again['data']['plan_id'] == pid
    plans = client.get('/api/student/plans', headers=s).json()
    assert plans['items'][0]['origin_kind'] == 'teacher' and plans['items'][0]['state'] == 'draft'
    assert client.post(f'/api/student/plans/{pid}/retry', headers=s).status_code == 409
    a = client.post(f'/api/student/plans/{pid}/activate', headers=s, json={'expected_revision': 0, 'replace_current': False})
    assert a.status_code == 200, a.text
    assert a.json()['state'] == 'active'
    assert client.post(f'/api/student/plans/{pid}/activate', headers=s, json={'expected_revision': 0, 'replace_current': False}).status_code == 200
    after = send(client, run(client, h), d, seeded['student'], h)['data']
    assert after['state'] == 'active' and not after['activation_required']
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(StudentPlan)) == 1
        assert db.scalar(select(func.count()).select_from(PlanDelivery)) == 1
        assert db.get(StudentPlan, pid).run_id is None


def test_plan_notification_recovers_and_only_student_receives(client, monkeypatch, engine, seeded):
    h, s = login(client), login(client, 'student')
    rid, d = draft_plan(client, monkeypatch, seeded, h)
    out = send(client, rid, d, seeded['student'], h)['data']
    pid = out['plan_id']
    factory = make_session_factory(engine)
    assert learning_notifications.process_one(factory)
    with Session(engine) as db:
        messages = db.scalars(select(Notification).where(Notification.kind == 'teacher_plan')).all()
        assert len(messages) == 1 and messages[0].account_id == seeded['accounts']['student']
    notices = client.get('/api/notifications', headers=s).json()
    assert any(r['kind'] == 'teacher_plan' for r in notices['items'])
    send(client, run(client, h), d, seeded['student'], h)
    while learning_notifications.process_one(factory):
        pass
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Notification).where(Notification.kind == 'teacher_plan')) == 1
    assert client.get(f'/api/student/plans/{pid}', headers=login(client, 'other')).status_code == 404


def test_plan_scope_version_sources_and_no_evidence_are_honest(client, monkeypatch, engine, seeded):
    h = login(client)
    out = call(client, run(client, h), 'generate_learning_plan', {'student_id': seeded['student']}, h)
    assert out['status'] == 'not_found' and out['data']['code'] == 'missing_knowledge_points'
    rid, d = draft_plan(client, monkeypatch, seeded, h)
    send(client, rid, d, seeded['other'], h, expected=409)
    with Session(engine) as db:
        db.get(Account, seeded['accounts']['student']).status = 'disabled'; db.commit()
    send(client, run(client, h), d, seeded['student'], h, expected=409)
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(StudentPlan)) == 0
    bad = plan_data(mode='review', source_id=99999)
    monkeypatch.setattr(httpx, 'Client', REAL_HTTP_CLIENT)
    model_http(monkeypatch, [bad])
    out = call(client, run(client, h), 'generate_learning_plan', {'student_id': seeded['other'], 'knowledge_points': ['化学式']}, h)
    assert out['status'] == 'error'


def test_formal_diagnosis_preserves_schemas_and_parent_whitelist(client, engine, seeded, monkeypatch):
    from app.services import diagnosis as service
    with Session(engine) as db:
        rid = db.scalar(select(ExamRecord.record_id).where(ExamRecord.student_id == seeded['student']))
        db.get(Student, seeded['student']).barrier_profile = {'concept': .2, 'reading': .3, 'expression': .5}
        db.scalar(select(StudentAnswer).where(StudentAnswer.record_id == rid)).student_answer = '3*4=11'
        db.commit()
    monkeypatch.setattr(service, 'call_model', lambda snapshot: ({'reason_type': 'calculation', 'confidence': .99,
        'reasoning': '计算步骤需要核对', 'suggestion': '先列已知量再计算'}, None))
    h = login(client)
    response = client.post(f'/api/diagnosis/records/{rid}/complete', headers=h, json={})
    assert response.status_code == 202, response.text
    assert service.process_job(make_session_factory(engine), response.json()['job_id'])
    out = call(client, run(client, h), 'diagnose_barrier', {'student_id': seeded['student']}, h)
    report = out['data']['report']
    assert report['profile_schema'] == 'diagnosis-four-v1' and report['profile']['calculation'] == 1
    assert report['legacy_profile']['expression'] == .5 and report['legacy_schema'] == 'legacy-three-v1'
    p = login(client, 'parent')
    out = call(client, run(client, p), 'diagnose_barrier', {'student_id': seeded['student']}, p)
    assert out['data']['report']['dominant_reason'] == 'calculation'
    assert 'student_answer' not in str(out) and 'answers' not in str(out) and 'events' not in str(out)
    with Session(engine) as db:
        answer = db.scalar(select(StudentAnswer).where(StudentAnswer.record_id == rid))
        answer.student_answer = '修改后的过程'; db.commit()
    out = call(client, run(client, h), 'diagnose_barrier', {'student_id': seeded['student']}, h)
    assert out['data']['report']['state'] == 'stale'


def test_weekly_real_formal_facts_and_200_char_model_boundary(client, monkeypatch, engine, seeded):
    from app.services.parent_evidence import week_window
    start, _ = week_window()
    with Session(engine) as db:
        record = db.scalar(select(ExamRecord).where(ExamRecord.student_id == seeded['student']))
        record.completed_at = start+timedelta(days=1)
        db.commit()
    requests = model_http(monkeypatch, ['建议核对元素计数并做巩固练习。'*30])
    h = login(client)
    out = call(client, run(client, h), 'weekly_report', {'student_id': seeded['student']}, h)
    assert out['status'] == 'ok' and len(out['data']['text']) == 200, out
    assert out['data']['facts']['sample_count'] == 1
    assert 'student_answer' not in requests[0]['messages'][1]['content']
    monkeypatch.setattr(httpx, 'Client', REAL_HTTP_CLIENT)
    monkeypatch.delenv('LLM_API_KEY')
    out = call(client, run(client, h), 'weekly_report', {'student_id': seeded['student']}, h)
    assert out['status'] == 'unavailable' and out['data']['facts']['sample_count'] == 1 and out['data']['text'] == ''


def test_concurrent_plan_send_replace_cancel_stale_basis_and_permissions(client, monkeypatch, engine, seeded):
    h, s = login(client), login(client, 'student')
    rid, d = draft_plan(client, monkeypatch, seeded, h)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: send(client, run(client, h), d, seeded['student'], h), range(2)))
    pid = results[0]['data']['plan_id']
    assert results[1]['data']['plan_id'] == pid
    first = client.post(f'/api/student/plans/{pid}/activate', headers=s, json={'expected_revision': 0, 'replace_current': False})
    assert first.status_code == 200, first.text
    edit = client.put('/api/agent/plan-drafts/'+d['plan_draft_id'], headers=h,
        json={'expected_revision': 1, 'plan_data': {**plan_data(), 'title': '第二版计划'}})
    assert edit.status_code == 200
    new_id = send(client, run(client, h), edit.json(), seeded['student'], h)['data']['plan_id']
    result = client.post(f'/api/student/plans/{new_id}/activate', headers=s,
                         json={'expected_revision': 0, 'replace_current': False})
    assert result.status_code == 409
    assert client.get(f'/api/student/plans/{pid}', headers=s).json()['state'] == 'active'
    with Session(engine) as db:
        record = db.scalar(select(ExamRecord).where(ExamRecord.student_id == seeded['student']))
        record.completed_at = utcnow()-timedelta(seconds=1); db.commit()
    assert client.post(f'/api/student/plans/{new_id}/activate', headers=s,
        json={'expected_revision': 0, 'replace_current': True}).status_code == 409
    with Session(engine) as db:
        relation = db.scalar(select(TeacherClassSubject).where(TeacherClassSubject.teacher_id == seeded['teacher_id']))
        db.delete(relation); db.commit()
    assert client.post(f'/api/student/plans/{pid}/tasks/d1/start', headers=s).status_code == 409
    cached = call(client, rid, 'generate_learning_plan', {'student_id': seeded['student'], 'knowledge_points': ['化学式']}, h)
    assert cached['status'] == 'not_found' and cached['data'] == {}


def test_teacher_plan_task_starts_once_and_tracks_real_confirmation(client, monkeypatch, engine, seeded):
    from test_practice import seed_choices, run_jobs
    seed_choices(engine, seeded)
    h, s = login(client), login(client, 'student')
    rid, d = draft_plan(client, monkeypatch, seeded, h)
    pid = send(client, rid, d, seeded['student'], h)['data']['plan_id']
    assert client.post(f'/api/student/plans/{pid}/activate', headers=s,
        json={'expected_revision': 0, 'replace_current': False}).status_code == 200
    first = client.post(f'/api/student/plans/{pid}/tasks/d1/start', headers=s)
    assert first.status_code == 200, first.text
    second = client.post(f'/api/student/plans/{pid}/tasks/d1/start', headers=s)
    assert second.json() == first.json()
    sid = first.json()['session_id']
    monkeypatch.delenv('LLM_API_KEY', raising=False)  # exercise the existing audited bank fallback
    run_jobs(engine)
    session = client.get('/api/practice/sessions/'+str(sid), headers=s).json()
    assert session['items']
    item = session['items'][0]
    result = client.post('/api/practice/items/'+str(item['item_id'])+'/submit', headers=s,
        json={'answer': 'A', 'process': '', 'draft_revision': 0, 'expected_revision': session['revision'], 'request_key': uuid4().hex})
    # Use the original submit route contract, then inspect the plan's derived progress.
    assert result.status_code == 200, result.text
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(StudentPlanLink).where(StudentPlanLink.plan_id == pid)) == 1
    progress = client.get(f'/api/student/plans/{pid}', headers=s).json()['tasks']['d1']
    assert progress['confirmed_count'] == 0  # The bank fallback is a subjective fill-blank task.
    with Session(engine) as db:
        answer = db.scalar(select(PracticeAnswer).where(PracticeAnswer.item_id == item['item_id']))
        aid, revision = answer.answer_id, answer.revision
    reviewed = client.put(f'/api/practice/answers/{aid}/review', headers=h,
        json={'score': 10, 'reason': '合成验收：核对作答并正式确认', 'feedback': '已核对', 'expected_revision': revision})
    assert reviewed.status_code == 200, reviewed.text
    assert client.get(f'/api/student/plans/{pid}', headers=s).json()['tasks']['d1']['confirmed_count'] == 1


@pytest.mark.parametrize('ident', [None, 'missing-preview'])
def test_idle_preview_poll_does_not_compete_with_existing_writer(engine, ident):
    from app.agent.tools.practice_tools import process_one
    from app.database import make_session_factory

    # An idle scheduler must remain a reader while a request owns SQLite's writer.
    with engine.connect().execution_options(sqlite_immediate=True) as writer:
        writer.begin()
        try:
            assert process_one(make_session_factory(engine), ident) is False
        finally:
            writer.rollback()
