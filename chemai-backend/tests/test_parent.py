"""Parent consent, formal facts, durable inbox and model-boundary regression."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import json
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, func, text
from sqlalchemy.orm import Session
from alembic import command
from app.database import utcnow, make_session_factory
from app.models import Account, StudentParentBinding, ExamRecord, StudentAnswer
from app.parent_models import Notification, Delivery, NotificationEvent, ParentRun, ParentConversation, ActivityDay
from app.services import learning_notifications as notices, parent_reports, parent_assistant
from app.services.student_activity import heartbeat
from app.services.parent_evidence import week_window, snapshot, LOCAL
from main import create_app
from test_auth import seeded, settings, login, PASSWORD
from conftest import migration_config
from sqlalchemy import inspect


@pytest.fixture
def client(engine, seeded, settings):
    with TestClient(create_app(settings, engine, diagnosis_worker=False, practice_worker=False, parent_worker=False)) as c:
        yield c


def key():
    return uuid4().hex


def drain(engine):
    for _ in range(30):
        if not notices.process_one(make_session_factory(engine)):
            return
    pytest.fail('inbox did not drain')


def complete(engine, student_id, when=None, score=None):
    with Session(engine) as db:
        r = db.scalar(select(ExamRecord).where(ExamRecord.student_id == student_id))
        r.completed_at = when or utcnow()
        if score is not None:
            db.scalar(select(StudentAnswer).where(StudentAnswer.record_id == r.record_id)).score = score
        db.commit()
        return r.record_id


def test_parent_role_and_multichild(client, seeded):
    assert client.get('/api/parent/children').status_code == 401
    assert client.get('/api/parent/children', headers=login(client, 'student')).status_code == 403
    h = login(client, 'parent')
    children = client.get('/api/parent/children', headers=h).json()['items']
    assert {c['student_id'] for c in children} == {seeded['student'], seeded['student2']}
    assert client.get(f"/api/parent/children/{seeded['other']}/overview", headers=h).status_code == 404
    data = client.get(f"/api/parent/children/{seeded['student']}/overview", headers=h).json()
    assert data['active_minutes'] is None
    assert data['by_source']['exam']['sample_count'] == 0
    assert 'student_answer' not in json.dumps(data) and 'snapshot' not in json.dumps(data['mastery'])


def test_signup_invite_atomic_and_existing_login(client, engine, seeded):
    code = client.post('/api/student/family/invitations', headers=login(client, 'student')).json()['code']
    body = {'username': 'new-parent', 'password': PASSWORD, 'display_name': '新家长', 'code': code, 'relation': 'other'}
    assert client.post('/api/auth/parent/register', json={**body, 'role': 'teacher'}).status_code == 422
    with ThreadPoolExecutor(2) as pool:
        results = list(pool.map(lambda name: client.post('/api/auth/parent/register', json={**body, 'username': name}), ['new-parent', 'new-parent2']))
    assert sorted(r.status_code for r in results) == [201, 422]
    name = ['new-parent', 'new-parent2'][next(i for i, r in enumerate(results) if r.status_code == 201)]
    h = login(client, name)
    children = client.get('/api/parent/children', headers=h).json()['items']
    assert len(children) == 1 and children[0]['access_epoch'] == 1
    assert login(client, 'parent')
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(Account).where(Account.username.in_(['new-parent', 'new-parent2']))) == 1


def test_signup_invalid_and_rate_limit(client, engine):
    body = {'username': 'failed-parent', 'password': PASSWORD, 'display_name': '家长', 'code': 'ZZZZZZ'}
    for _ in range(5):
        assert client.post('/api/auth/parent/register', json=body).status_code == 422
    assert client.post('/api/auth/parent/register', json=body).status_code == 429
    with Session(engine) as db:
        assert not db.scalar(select(Account.account_id).where(Account.username == body['username']))
    assert client.get('/api/auth/parent/register').status_code == 401


def test_activity_overlap_gap_and_midnight(engine, seeded):
    account = seeded['accounts']['student']
    now = utcnow().astimezone(LOCAL).replace(hour=23, minute=59, second=45, microsecond=0)
    factory = make_session_factory(engine)
    from app.services.diagnosis import write_transaction
    for offset in (0, 15, 15, 30, 120):
        with factory() as db, write_transaction(db):
            heartbeat(db, account, now+timedelta(seconds=offset))
    with factory() as db:
        days = list(db.scalars(select(ActivityDay).where(ActivityDay.account_id == account).order_by(ActivityDay.day)))
        assert sum(d.seconds for d in days) == 30
        assert days[0].seconds == 15 and days[1].seconds == 15


def test_activity_api_is_self_scoped(client):
    h = login(client, 'student')
    assert client.post('/api/student/activity', headers=h, json={}).status_code == 200
    assert client.post('/api/student/activity', headers=h, json={'elapsed_seconds': 3600}).status_code == 422
    assert client.post('/api/student/activity', headers=login(client, 'parent'), json={}).status_code == 403


def test_exam_notification_revision_read_and_epoch(client, engine, seeded):
    h = login(client, 'parent')
    ident = complete(engine, seeded['student'])
    drain(engine)
    rows = client.get('/api/parent/notifications', headers=h).json()['items']
    assert len(rows) == 1 and rows[0]['kind'] == 'exam_graded'
    n = rows[0]['notification_id']
    assert not client.get(f'/api/parent/notifications/{n}', headers=h).json()['read']
    assert client.post(f'/api/parent/notifications/{n}/read', headers=h, json={'expected_revision': 1}).json()['read']
    complete(engine, seeded['student'], score=1)
    drain(engine)
    r = client.get(f'/api/parent/notifications/{n}', headers=h).json()
    assert r['revision'] == 2 and not r['read']
    assert not client.post(f'/api/parent/notifications/{n}/read', headers=h, json={'expected_revision': 1}).json()['read']
    assert client.get('/api/notifications/unread-count', headers=h).json()['global_unread'] == 1
    assert client.get(f'/api/notifications/{n}', headers=login(client, 'unbound')).status_code == 404
    client.delete(f"/api/family/bindings/{seeded['binding']}", headers=h)
    assert client.get(f'/api/parent/notifications/{n}', headers=h).status_code == 404
    code = client.post('/api/student/family/invitations', headers=login(client, 'student')).json()['code']
    assert client.post('/api/family/bindings/redeem', headers=h, json={'code': code, 'relation': 'other', 'request_key': key()}).status_code == 200
    assert client.get(f'/api/parent/notifications/{n}', headers=h).status_code == 404
    assert client.get(f"/api/parent/children/{seeded['student']}/overview", headers=h).status_code == 200


def test_transaction_rollback_and_revoked_delivery(client, engine, seeded):
    from app.services.diagnosis import write_transaction
    factory = make_session_factory(engine)
    with pytest.raises(RuntimeError), factory() as db, write_transaction(db):
        notices.emit(db, seeded['student'], 'test', 'rollback', {'title': '不该出现'})
        raise RuntimeError()
    with factory() as db:
        assert not db.scalar(select(NotificationEvent.event_id).where(NotificationEvent.logical_key == 'rollback'))
    complete(engine, seeded['student'])
    h = login(client, 'parent')
    client.delete(f"/api/family/bindings/{seeded['binding']}", headers=h)
    drain(engine)
    with factory() as db:
        assert db.scalar(select(Delivery.state)) == 'cancelled'
        assert not db.scalar(select(Notification.notification_id))


def test_announcement_scope_and_student_inbox(client, engine, seeded):
    h = login(client)
    body = {'request_key': key(), 'title': '复习安排', 'body': '请按自己的进度复习。', 'class_ids': [seeded['class']], 'audience': 'both'}
    assert client.post('/api/notification-announcements', headers=h, json={**body, 'class_ids': [seeded['school2class']]}).status_code == 404
    assert client.post('/api/notification-announcements', headers=login(client, 'parent'), json=body).status_code == 403
    first = client.post('/api/notification-announcements', headers=h, json=body)
    assert first.status_code == 201, first.text
    assert client.post('/api/notification-announcements', headers=h, json=body).json()['announcement_id'] == first.json()['announcement_id']
    drain(engine)
    student = login(client, 'student')
    rows = client.get('/api/notifications', headers=student).json()['items']
    assert len(rows) == 1 and rows[0]['content']['body'] == body['body']
    assert client.get('/api/parent/notifications', headers=student).status_code == 403
    assert client.get('/api/notifications', headers=login(client, 'student2')).json()['items'] == []


def test_weekly_no_data_and_get_without_side_effect(client, engine, seeded):
    h = login(client, 'parent')
    week = week_window()[0].date().isoformat()
    path = f"/api/parent/children/{seeded['student']}/weekly-reports/{week}"
    assert client.get(path, headers=h).json()['state'] == 'not_generated'
    body = {'request_key': key()}
    first = client.post(path+'/generate', headers=h, json=body)
    assert first.status_code == 202, first.text
    assert client.post(path+'/generate', headers=h, json=body).json()['version_id'] == first.json()['version_id']
    def forbidden(_):
        pytest.fail('no-data report called model')
    assert parent_reports.process_one(make_session_factory(engine), forbidden)
    r = client.get(path, headers=h).json()
    assert r['published']['interpretation']['no_data']
    assert r['published']['state'] == 'succeeded'
    drain(engine)
    assert client.get('/api/parent/notifications/unread-count', headers=h).json()['global_unread'] == 1
    assert client.post(path+'/generate', headers=h, json={'request_key': key(), 'parent_id': 1}).status_code == 422


def test_weekly_model_failure_and_stale_result(client, engine, seeded):
    h = login(client, 'parent')
    week = week_window()[0].date().isoformat()
    when = week_window()[0]+timedelta(days=2)
    complete(engine, seeded['student'], when=when)
    path = f"/api/parent/children/{seeded['student']}/weekly-reports/{week}"
    client.post(path+'/generate', headers=h, json={'request_key': key()})
    def failed(_):
        raise ValueError('private supplier message')
    parent_reports.process_one(make_session_factory(engine), failed)
    r = client.get(path, headers=h).json()
    assert r['published']['state'] == 'failed' and not r['published']['facts']['no_data']
    assert 'private supplier' not in json.dumps(r)
    client.post(path+'/retry', headers=h, json={'request_key': key()})
    def late(messages):
        assert 'student_answer' not in json.dumps(messages)
        complete(engine, seeded['student'], when=when, score=1)
        yield json.dumps({'summary': '本周有正式学习记录。', 'detail': '可以了解最近的学习内容。', 'advice': '和孩子一起选一个知识点聊聊。', 'no_data': False})
    parent_reports.process_one(make_session_factory(engine), late)
    r = client.get(path, headers=h).json()
    assert r['state'] == 'superseded' and r['stale']


def test_private_assistant_stream_replay_and_revocation(client, engine, seeded):
    h = login(client, 'parent')
    p = f"/api/parent/children/{seeded['student']}/conversations"
    conv = client.post(p, headers=h, json={}).json()['conversation_id']
    body = {'request_key': key(), 'text': '有什么需要我注意的吗'}
    path = f'/api/parent/conversations/{conv}/messages'
    r = client.post(path, headers=h, json=body)
    assert r.status_code == 202, r.text
    ident = r.json()['run_id']
    assert client.post(path, headers=h, json=body).json()['run_id'] == ident
    calls = []
    def model(messages):
        calls.append(messages)
        if messages[0]['content'].startswith('你是化学教学内容安全审核器'):
            yield '{"verdict":"allow","reason":"safe"}'
            return
        yield '平台记录仍需积累。'
        yield '可以和孩子聊聊最近的学习。'
    parent_assistant.process_one(make_session_factory(engine), model)
    response = client.get(f'/api/parent/runs/{ident}/events?after=1', headers=h)
    assert 'text_delta' in response.text and 'succeeded' in response.text
    assert '通俗' in calls[0][0]['content'] and '不制造焦虑' in calls[0][0]['content']
    assert calls[0][1]['role'] == 'user'  # 学情数据不提升为系统指令
    last = client.get(f'/api/parent/conversations/{conv}', headers=h).json()['last_sequence']
    assert 'text_delta' not in client.get(f'/api/parent/runs/{ident}/events', headers={**h, 'Last-Event-ID': str(last)}).text
    assert client.get(f'/api/parent/runs/{ident}/events', headers={**h, 'Last-Event-ID': 'invalid'}).status_code == 422
    assert len(calls) == 2
    assert client.get(f'/api/parent/conversations/{conv}', headers=login(client, 'unbound')).status_code == 404
    client.delete(f"/api/family/bindings/{seeded['binding']}", headers=h)
    assert client.get(f'/api/parent/runs/{ident}/events', headers=h).status_code == 404


def test_assistant_mid_run_revocation_stops_persistence(client, engine, seeded):
    h = login(client, 'parent')
    conv = client.post(f"/api/parent/children/{seeded['student']}/conversations", headers=h, json={}).json()['conversation_id']
    ident = client.post(f'/api/parent/conversations/{conv}/messages', headers=h,
        json={'request_key': key(), 'text': '最近学习怎么样'}).json()['run_id']
    def model(_):
        yield '允许的首片段'
        client.delete(f"/api/family/bindings/{seeded['binding']}", headers=h)
        yield '不该保存的片段'
    parent_assistant.process_one(make_session_factory(engine), model)
    with Session(engine) as db:
        assert db.get(ParentRun, ident).state == 'cancelled'
        from app.parent_models import ParentMessage
        assert '不该保存' not in ''.join(db.scalars(select(ParentMessage.text).where(ParentMessage.run_id == ident)))


def test_parent_unsafe_output_is_not_persisted(client, engine, seeded):
    h = login(client, 'parent')
    conv = client.post(f"/api/parent/children/{seeded['student']}/conversations", headers=h, json={}).json()['conversation_id']
    ident = client.post(f'/api/parent/conversations/{conv}/messages', headers=h,
        json={'request_key': key(), 'text': '如何辅导化学'}).json()['run_id']
    def model(messages):
        if messages[0]['content'].startswith('你是化学教学内容安全审核器'):
            yield '{"verdict":"block","reason":"dangerous"}'
        else:
            yield '尝尝'
            yield '这个化学品'
    parent_assistant.process_one(make_session_factory(engine), model)
    events = client.get(f'/api/parent/runs/{ident}/events', headers=h).text
    assert '安全检查' in events and '尝尝' not in events and '化学品' not in events
    with Session(engine) as db:
        from app.parent_models import ParentMessage
        assert all('尝尝' not in text for text in db.scalars(select(ParentMessage.text).where(ParentMessage.run_id == ident)))


@pytest.mark.parametrize('review', ['invalid-json', 'x' * 2001])
def test_parent_review_failure_never_publishes_candidate(client, engine, seeded, review):
    h = login(client, 'parent')
    conv = client.post(f"/api/parent/children/{seeded['student']}/conversations", headers=h, json={}).json()['conversation_id']
    ident = client.post(f'/api/parent/conversations/{conv}/messages', headers=h,
        json={'request_key': key(), 'text': '如何辅导化学'}).json()['run_id']
    def model(messages):
        if messages[0]['content'].startswith('你是化学教学内容安全审核器'):
            yield review
        else:
            yield '这是尚未审核的候选文字。'
    parent_assistant.process_one(make_session_factory(engine), model)
    events = client.get(f'/api/parent/runs/{ident}/events', headers=h).text
    assert '安全检查' in events
    assert '尚未审核的候选文字' not in events


def test_parent_changed_formal_evidence_cancels_late_reply(client, engine, seeded):
    complete(engine, seeded['student'])
    h = login(client, 'parent')
    cid = client.post(f"/api/parent/children/{seeded['student']}/conversations", headers=h, json={}).json()['conversation_id']
    rid = client.post(f'/api/parent/conversations/{cid}/messages', headers=h,
        json={'request_key': key(), 'text': '最近学习怎么样'}).json()['run_id']
    def model(messages):
        if messages[0]['content'].startswith('你是化学教学内容安全审核器'):
            yield '{"verdict":"allow","reason":"safe"}'
            return
        yield '原先的正式记录显示可以继续巩固。'
        with Session(engine) as db:
            answer = db.scalar(select(StudentAnswer).join(ExamRecord).where(ExamRecord.student_id == seeded['student']))
            answer.score = 0
            db.commit()
    parent_assistant.process_one(make_session_factory(engine), model)
    with Session(engine) as db:
        from app.parent_models import ParentMessage
        assert db.get(ParentRun, rid).state == 'cancelled'
        assert not db.scalar(select(ParentMessage.text).where(ParentMessage.run_id == rid, ParentMessage.role == 'assistant'))


def test_parent_replay_rechecks_formal_evidence(client, engine, seeded):
    complete(engine, seeded['student'])
    h = login(client, 'parent')
    cid = client.post(f"/api/parent/children/{seeded['student']}/conversations", headers=h, json={}).json()['conversation_id']
    rid = client.post(f'/api/parent/conversations/{cid}/messages', headers=h,
        json={'request_key': key(), 'text': '最近学习怎么样'}).json()['run_id']
    def model(messages):
        if messages[0]['content'].startswith('你是化学教学内容安全审核器'):
            yield '{"verdict":"allow","reason":"safe"}'
        else:
            yield '可以根据现有正式记录继续巩固。'
    parent_assistant.process_one(make_session_factory(engine), model)
    before = client.get(f'/api/parent/conversations/{cid}', headers=h).json()
    assert '可以根据现有正式记录' in before['messages'][-1]['text']
    with Session(engine) as db:
        answer = db.scalar(select(StudentAnswer).join(ExamRecord).where(ExamRecord.student_id == seeded['student']))
        answer.score = 0
        db.commit()
    after = client.get(f'/api/parent/conversations/{cid}', headers=h).json()
    assert '依据或授权已变化' in after['messages'][-1]['text']
    assert 'event: error' in client.get(f'/api/parent/runs/{rid}/events', headers=h).text


def test_parent_legacy_unsafe_reply_is_not_replayed(client, engine, seeded):
    from app.parent_models import ParentMessage, ParentStreamEvent
    h = login(client, 'parent')
    cid = client.post(f"/api/parent/children/{seeded['student']}/conversations", headers=h, json={}).json()['conversation_id']
    with Session(engine) as db:
        run = ParentRun(account_id=seeded['accounts']['parent'], conversation_id=cid,
                        request_key=key(), request_hash='0'*64, text='旧问题', auth_version=0, state='succeeded')
        db.add(run)
        db.flush()
        db.add(ParentMessage(conversation_id=cid, run_id=run.run_id, role='assistant', text='可以尝尝这个化学品。'))
        db.add(ParentStreamEvent(run_id=run.run_id, sequence=1, kind='text_delta', data={'text': '可以尝尝这个化学品。'}))
        rid = run.run_id
        db.commit()
    history = client.get(f'/api/parent/conversations/{cid}', headers=h).json()
    assert history['messages'][0]['legacy_unreviewed']
    assert '尝尝' not in history['messages'][0]['text']
    events = client.get(f'/api/parent/runs/{rid}/events', headers=h).text
    assert '尝尝' not in events and 'event: error' in events
    with Session(engine) as db:
        assert db.scalar(select(ParentMessage.text).where(ParentMessage.run_id == rid)) == '可以尝尝这个化学品。'


def test_parent_migration_roundtrip_preserves_learning(engine, seeded):
    from app.database import Base
    from app import parent_models
    new_tables = {t.name for t in Base.metadata.tables.values() if any(
        c.__module__ == parent_models.__name__ and getattr(c, '__table__', None) is t
        for c in vars(parent_models).values() if isinstance(c, type))}
    def legacy_snapshot():
        with engine.connect() as c:
            names = set(inspect(c).get_table_names())-new_tables-{'alembic_version'}
            result = {}
            for name in names:
                columns = [x['name'] for x in inspect(c).get_columns(name) if not (name == 'student_parent_bindings' and x['name'] == 'access_epoch')]
                quoted = ','.join('"'+v+'"' for v in columns)
                result[name] = c.execute(text(f'SELECT {quoted} FROM "{name}" ORDER BY 1')).all()
            return result
    legacy_before = legacy_snapshot()
    with engine.connect() as c:
        before = c.execute(text('SELECT account_id, username, token_version FROM accounts ORDER BY account_id')).all()
        bindings = c.execute(text('SELECT binding_id, student_id, parent_id, status FROM student_parent_bindings ORDER BY binding_id')).all()
    config = migration_config(str(engine.url))
    command.downgrade(config, '0009')
    command.upgrade(config, 'head')
    assert legacy_snapshot() == legacy_before
    with engine.connect() as c:
        assert c.execute(text('SELECT account_id, username, token_version FROM accounts ORDER BY account_id')).all() == before
        assert c.execute(text('SELECT binding_id, student_id, parent_id, status FROM student_parent_bindings ORDER BY binding_id')).all() == bindings
        assert not c.execute(text('PRAGMA foreign_key_check')).all()


def test_binding_epoch_only_changes_on_actual_authorization_transition(client, engine, seeded):
    h, sh = login(client, 'parent'), login(client, 'student')
    body = {'code': client.post('/api/student/family/invitations', headers=sh).json()['code'], 'relation': 'other', 'request_key': key()}
    assert client.post('/api/family/bindings/redeem', headers=h, json=body).status_code == 200
    with Session(engine) as db:
        assert db.get(StudentParentBinding, seeded['binding']).access_epoch == 0
    for _ in range(2):
        assert client.delete(f"/api/family/bindings/{seeded['binding']}", headers=h).status_code == 204
    assert client.post('/api/family/bindings/redeem', headers=h, json=body).status_code == 200
    with Session(engine) as db:
        b = db.get(StudentParentBinding, seeded['binding'])
        assert b.access_epoch == 1 and b.status == 'inactive'


def test_activity_pause_and_resume_never_count_background(engine, seeded):
    from app.services.diagnosis import write_transaction
    factory, now = make_session_factory(engine), utcnow()
    for offset, event in ((0, 'start'), (30, 'heartbeat'), (35, 'pause'), (40, 'start'), (70, 'heartbeat')):
        with factory() as db, write_transaction(db):
            heartbeat(db, seeded['accounts']['student'], now+timedelta(seconds=offset), event)
    with factory() as db:
        assert db.scalar(select(func.sum(ActivityDay.seconds))) == 60


def test_parent_formal_sources_pending_and_partial_scores(client, engine, seeded):
    from test_dashboard import add_practice
    with Session(engine) as db:
        for mode, score in (('adaptive', 10), ('review', 5), ('reinforcement', 0)):
            add_practice(db, seeded, score, mode=mode)
        add_practice(db, seeded, 10, mode='adaptive', answer_state='awaiting_review')
        db.commit()
    data = client.get(f"/api/parent/children/{seeded['student']}/overview", headers=login(client, 'parent')).json()
    assert data['by_source']['adaptive']['accuracy'] == 1
    assert data['by_source']['adaptive']['sample_count'] == 1 and data['by_source']['adaptive']['pending_count'] == 1
    assert data['by_source']['review']['accuracy'] == 0 and data['by_source']['review']['score_rate'] == .5
    assert data['by_source']['reinforcement']['accuracy'] == 0 and data['completed_sessions'] == 3


@pytest.mark.parametrize('hour,expected', [(7, '2026-10-26'), (8, '2026-11-02')])
def test_weekly_schedule_clock_boundary_and_idempotence(engine, seeded, hour, expected):
    from datetime import datetime
    now = datetime(2026, 11, 9, hour, tzinfo=LOCAL)
    for _ in range(2):
        parent_reports.schedule(make_session_factory(engine), now)
    from app.parent_models import WeeklyReport
    with Session(engine) as db:
        rows = list(db.scalars(select(WeeklyReport)))
        assert len(rows) == 2 and {r.week_start for r in rows} == {expected}


def test_delivery_worker_race_and_recovery_after_notice_written(engine, seeded):
    complete(engine, seeded['student'])
    factory = make_session_factory(engine)
    with ThreadPoolExecutor(2) as pool:
        list(pool.map(lambda _: notices.process_one(factory), range(4)))
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(Notification)) == 1
        delivery = db.scalar(select(Delivery))
        delivery.state, delivery.lease_until = 'running', utcnow()-timedelta(seconds=1)
        db.commit()
    assert notices.process_one(factory)
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(Notification)) == 1
        assert db.scalar(select(Notification.revision)) == 1 and db.scalar(select(Delivery.state)) == 'delivered'


def test_delivery_storage_failure_has_finite_retry(engine, seeded, monkeypatch):
    complete(engine, seeded['student'])
    def broken(*_):
        raise OSError('secret content must not be logged')
    monkeypatch.setattr(notices, 'authorized', broken)
    factory, now = make_session_factory(engine), utcnow()
    for n in range(5):
        assert notices.process_one(factory, now+timedelta(hours=n))
    with factory() as db:
        d = db.scalar(select(Delivery))
        assert d.state == 'failed' and d.attempts == 5 and d.error == 'OSError'
    assert not notices.process_one(factory, now+timedelta(days=1))


def test_warning_public_updates_dedup_and_clear(client, engine, seeded):
    from app.analytics_models import WarningLog
    from app.models import Student
    with Session(engine) as db:
        student = db.get(Student, seeded['student'])
        w = WarningLog(school_id=student.school_id, teacher_id=seeded['teacher_id'], class_id=student.class_id,
            student_id=student.student_id, type='high_error_rate', level='warning', original_evidence={},
            current_evidence={'error_count': 1, 'sample_count': 1, 'error_rate': 1}, condition_active=True)
        db.add(w);db.commit();ident=w.warning_id
    drain(engine)
    with Session(engine) as db:
        w = db.get(WarningLog, ident);w.last_checked_at=utcnow();w.revision+=1;w.note='PRIVATE-NOTE';db.commit()
    drain(engine)
    h=login(client, 'parent');rows=client.get('/api/notifications',headers=h).json()['items']
    assert len(rows)==1 and rows[0]['revision']==1 and 'PRIVATE-NOTE' not in json.dumps(rows)
    with Session(engine) as db:
        w=db.get(WarningLog,ident);w.condition_active=False;db.commit()
    drain(engine)
    rows=client.get('/api/notifications',headers=h).json()['items']
    assert len(rows)==1 and rows[0]['revision']==2 and not rows[0]['content']['active']


def test_announcement_revoked_by_class_transfer(client,engine,seeded):
    # Use a student without frozen exam references: this tests notification
    # revocation, not the separate historical exam/class transfer constraint.
    with Session(engine) as db:
        b=db.scalar(select(StudentParentBinding).where(StudentParentBinding.student_id==seeded['other']))
        b.status='active';db.commit()
    h=login(client)
    client.post('/api/notification-announcements',headers=h,json={'request_key':key(),'title':'公开消息','body':'内容',
        'class_ids':[seeded['class']],'audience':'both'})
    drain(engine)
    parent=login(client,'parent');n=next(n['notification_id'] for n in client.get('/api/notifications',headers=parent).json()['items'] if n['student_id']==seeded['other'])
    from app.models import Student
    with Session(engine) as db:
        db.get(Student,seeded['other']).class_id=seeded['class2'];db.commit()
    assert client.get(f'/api/notifications/{n}',headers=parent).status_code==404


def test_background_parent_run_honors_token_revocation(client,engine,seeded):
    h=login(client,'parent')
    conv=client.post(f"/api/parent/children/{seeded['student']}/conversations",headers=h,json={}).json()['conversation_id']
    ident=client.post(f'/api/parent/conversations/{conv}/messages',headers=h,json={'request_key':key(),'text':'学习怎么样'}).json()['run_id']
    with Session(engine) as db:
        db.get(Account,seeded['accounts']['parent']).token_version+=1;db.commit()
    def forbidden(_):
        pytest.fail('revoked run called model')
    parent_assistant.process_one(make_session_factory(engine),forbidden)
    with Session(engine) as db:
        assert db.get(ParentRun,ident).state=='cancelled'
    assert client.get('/api/parent/children',headers=h).status_code==401


def test_signup_preserves_password_whitespace(client):
    code=client.post('/api/student/family/invitations',headers=login(client,'student')).json()['code']
    password='  twelve characters with spaces  '
    r=client.post('/api/auth/parent/register',json={'username':'whitespace-parent','password':password,'display_name':'家长','code':code})
    assert r.status_code==201
    assert client.post('/api/auth/login',data={'username':'whitespace-parent','password':password}).status_code==200


def test_private_history_pagination_is_complete(client,engine,seeded):
    from app.parent_models import ParentMessage
    h=login(client,'parent')
    conv=client.post(f"/api/parent/children/{seeded['student']}/conversations",headers=h,json={}).json()['conversation_id']
    ident=client.post(f'/api/parent/conversations/{conv}/messages',headers=h,json={'request_key':key(),'text':'历史消息'}).json()['run_id']
    with Session(engine) as db:
        db.get(ParentRun,ident).state='cancelled'
        for n in range(6):db.add(ParentMessage(conversation_id=conv,run_id=ident,role='assistant',text=str(n)))
        db.commit()
    ids=[];before=None
    for _ in range(4):
        r=client.get(f'/api/parent/conversations/{conv}?limit=2'+(f'&before={before}' if before else ''),headers=h).json()
        ids.extend(m['message_id'] for m in r['messages']);before=r['next_before']
        if not before:break
    assert len(ids)==len(set(ids))==7


def test_weekly_basis_includes_comparison_week(engine,seeded):
    from test_dashboard import add_exam
    start,_=week_window();complete(engine,seeded['student'],when=start-timedelta(days=3))
    with Session(engine) as db:
        r=add_exam(db,seeded,80);r.completed_at=start+timedelta(days=2);db.commit()
        before=snapshot(db,seeded['student'],start.date().isoformat())
        original=db.scalar(select(ExamRecord).where(ExamRecord.student_id==seeded['student']).order_by(ExamRecord.record_id))
        db.scalar(select(StudentAnswer).where(StudentAnswer.record_id==original.record_id)).score=1;db.commit()
        after=snapshot(db,seeded['student'],start.date().isoformat())
    assert before['comparisons']['exam']['previous']['sample_count']==1
    assert before['basis_hash']!=after['basis_hash']


def test_daily_review_combines_and_refreshes_remaining(client,engine,seeded):
    from app.services.spaced_review import sync_exam
    from app.models import WrongBook,ReviewPlan
    ident=complete(engine,seeded['student'],score=0)
    with Session(engine) as db:
        sync_exam(db,db.get(ExamRecord,ident));db.commit()
    now=(utcnow()+timedelta(days=1)).astimezone(LOCAL).replace(hour=8,minute=0,second=0,microsecond=0)
    factory=make_session_factory(engine)
    assert notices.enqueue_reviews(factory,now)==1
    assert notices.enqueue_reviews(factory,now)==0
    drain(engine)
    h=login(client,'student');rows=client.get('/api/notifications',headers=h).json()['items']
    n=next(n for n in rows if n['kind']=='review_due');assert n['content']['remaining']>0
    with Session(engine) as db:
        for wrong in db.scalars(select(WrongBook).where(WrongBook.student_id==seeded['student'])):
            wrong.is_mastered=True
            p=wrong.review_plan;p.status='done';p.review_level=5;p.next_review_at=None
        db.commit()
    assert client.get(f"/api/notifications/{n['notification_id']}",headers=h).json()['content']['remaining']==0
    assert not any(n['kind']=='review_due' for n in client.get('/api/notifications',headers=login(client,'parent')).json()['items'])


def test_operator_retry_is_audited_and_cannot_revive_revoked_delivery(client,engine,seeded):
    import subprocess,sys
    from pathlib import Path
    complete(engine,seeded['student'])
    with Session(engine) as db:
        d=db.scalar(select(Delivery));d.state='failed';d.attempts=5;db.commit();ident=d.delivery_id
    script=Path(__file__).parents[1]/'scripts/parent_ops.py'
    cmd=[sys.executable,str(script),'--database',engine.url.database,'--retry-delivery',str(ident),'--reason','storage_recovered']
    result=subprocess.run(cmd,capture_output=True,text=True,check=True)
    assert json.loads(result.stdout)['state']=='queued'
    client.delete(f"/api/family/bindings/{seeded['binding']}",headers=login(client,'parent'))
    with Session(engine) as db:
        db.get(Delivery,ident).state='failed';db.commit()
    result=subprocess.run(cmd,capture_output=True,text=True,check=True)
    assert json.loads(result.stdout)['state']=='cancelled'
    lines=Path(engine.url.database).with_suffix('.parent-ops.jsonl').read_text().splitlines()
    assert [json.loads(line)['phase'] for line in lines]==['requested','committed','requested','committed']


@pytest.mark.parametrize('capacity',[1,2])
def test_parent_global_budget_and_single_account_limit(client,engine,seeded,monkeypatch,capacity):
    import threading
    monkeypatch.setenv('PARENT_MODEL_CONCURRENCY',str(capacity))
    with Session(engine) as db:
        account=db.get(Account,seeded['accounts']['unbound'])
        db.add(StudentParentBinding(student_id=seeded['student'],parent_id=account.parent_id,status='active'));db.commit()
    for name in ('parent','parent','unbound'):
        h=login(client,name)
        c=client.post(f"/api/parent/children/{seeded['student']}/conversations",headers=h,json={}).json()['conversation_id']
        assert client.post(f'/api/parent/conversations/{c}/messages',headers=h,json={'request_key':key(),'text':'家庭支持建议'}).status_code==202
    entered,release,lock=threading.Event(),threading.Event(),threading.Lock();calls=[]
    def provider(messages):
        if messages[0]['content'].startswith('你是化学教学内容安全审核器'):
            yield '{"verdict":"allow","reason":"safe"}'
            return
        with lock:
            calls.append(1)
            if len(calls)==capacity:entered.set()
        assert release.wait(5)
        yield '可以和孩子聊聊近期内容。'
    factory=make_session_factory(engine)
    with ThreadPoolExecutor(2) as pool:
        futures=[pool.submit(parent_assistant.process_one,factory,provider) for _ in range(2)]
        try:
            assert entered.wait(5)
            with Session(engine) as db:
                running=list(db.scalars(select(ParentRun).where(ParentRun.state=='running')))
                assert len(running)==capacity and len({r.account_id for r in running})==capacity
        finally:release.set()
        for f in futures:f.result()
    assert len(calls)==capacity


def test_weekly_rejects_unsupported_numeric_claims():
    facts={'no_data':False,'week_start':'2026-11-02','window_start':'2026-11-02','window_end':'2026-11-09',
        'by_source':{'adaptive':{'sample_count':8,'correct_count':6,'accuracy':.75,'score_rate':.75}},'comparisons':{},
        'mastery':[],'traits':[],'learning_days':2,'streak':1,'practice_count':8,'active_minutes':None,'comparison_notice':''}
    def model(_):
        yield json.dumps({'summary':'本周正确率为99%。','detail':'还有巩固空间。','advice':'和孩子聊聊一道题。','no_data':False})
    with pytest.raises(ValueError,match='invalid_interpretation'):
        parent_reports.interpret(facts,model)


def test_real_publish_and_plan_activation_notify_two_parents_only_after_commit(client,engine,seeded,monkeypatch):
    from app.services import student_tasks
    with Session(engine) as db:
        account=db.get(Account,seeded['accounts']['unbound'])
        db.add(StudentParentBinding(student_id=seeded['student'],parent_id=account.parent_id,status='active'));db.commit()
    teacher,student=login(client),login(client,'student')
    assignment={'knowledge_points':['化学式'],'question_types':['choice'],'target_count':1,
        'student_ids':[seeded['student']],'request_key':key()}
    assert client.post('/api/practice/assignments/preview',headers=teacher,json=assignment).status_code==200
    with Session(engine) as db:assert db.scalar(select(func.count()).select_from(NotificationEvent))==0
    result=client.post('/api/practice/assignments',headers=teacher,json=assignment)
    assert result.status_code==201,result.text
    aid=result.json()['assignment_id']
    assert client.post('/api/practice/assignments',headers=teacher,json=assignment).json()['assignment_id']==aid
    monkeypatch.setattr(student_tasks,'model_json',lambda *_:{'title':'合成七日建议','tasks':[
        {'day':n,'knowledge_point':'化学式','count':1,'mode':'adaptive','source_id':None} for n in range(1,8)]})
    plan=client.post('/api/student/plans',headers=student,json={'teacher_id':seeded['teacher_id'],
        'knowledge_points':['化学式'],'request_key':key()}).json()['plan_id']
    assert student_tasks.process_one(make_session_factory(engine))
    with Session(engine) as db:
        assert not db.scalar(select(NotificationEvent.event_id).where(NotificationEvent.kind=='learning_plan'))
    for _ in range(2):
        assert client.post(f'/api/student/plans/{plan}/activate',headers=student,json={'expected_revision':0}).status_code==200
    drain(engine)
    for name in ('parent','unbound'):
        h=login(client,name);rows=client.get('/api/notifications',headers=h).json()['items']
        assert sorted(n['kind'] for n in rows)==['learning_plan','practice_assigned']
        root=f"/api/parent/children/{seeded['student']}"
        assert client.get(f'{root}/assignments/{aid}',headers=h).json()['read_only']
        assert client.get(f'{root}/plans/{plan}',headers=h).json()['state']=='active'
    h=login(client,'parent')
    assert client.get(f"/api/parent/children/{seeded['student2']}/assignments/{aid}",headers=h).status_code==404
    assert client.get(f"/api/parent/children/{seeded['student2']}/plans/{plan}",headers=h).status_code==404
