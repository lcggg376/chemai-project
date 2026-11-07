from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select, update, delete, func, insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import (Question, ExamBank, ExamBankQuestion as Member, Teacher, TeacherClassSubject,
                        Account, ExamBankShare, Grade, Class)
from test_auth import client, seeded, settings, login
from test_workbench import draft, save_data


def new_bank(client, headers, name="有机化学", **extra):
    response = client.post('/api/banks', headers=headers, json={'name': name, **extra})
    assert response.status_code == 201, response.text
    return response.json()['bank_id']


def new_question(client, headers, bank, content="水的化学式？"):
    response = client.post('/api/workbench/questions', headers=headers,
        json={**draft(), 'content': content, 'bank_id': bank, 'confirm_review': True})
    assert response.status_code == 201, response.text
    return response.json()


def same_grade(engine, seeded):
    with Session(engine) as session:
        colleague = session.scalar(select(Teacher).join(Account).where(Account.username == 'colleague'))
        session.add(TeacherClassSubject(teacher_id=colleague.teacher_id, class_id=seeded['class'],
                                       school_id=colleague.school_id))
        session.commit()
        return colleague.teacher_id


def test_bank_crud_metadata_and_legacy(client):
    h = login(client)
    bank = new_bank(client, h, '  高一化学  ', region='湖南', year=2026)
    data = client.get(f'/api/banks/{bank}', headers=h).json()
    assert data['name'] == '高一化学' and data['question_count'] == 0 and data['created_at']
    assert data['can_manage'] and not data['is_system']
    response = client.put(f'/api/exam-banks/{bank}', headers=h, json={'name': '已改名'})
    assert response.status_code == 200 and response.json()['region'] == '湖南' and response.json()['year'] == 2026
    assert new_bank(client, h, '已改名') != bank
    for payload in ({'name': ' '}, {'name': 'x'*201}, {'name': 'x', 'year': 1899},
                    {'name': 'x', 'region': 'x'*101}, {'name': 'x', 'teacher_id': 1}, {'name': 'x', 'is_system': True}):
        assert client.post('/api/banks', headers=h, json=payload).status_code == 422


def test_bank_search_pages(client):
    h = login(client)
    for i in range(23):
        new_bank(client, h, f'中文_%_{i}', region='湖南', year=2026)
    first = client.get('/api/banks', headers=h, params={'q': '中文_%_', 'region': '湖南', 'year': 2026, 'limit': 20}).json()
    second = client.get('/api/banks', headers=h, params={'q': '中文_%_', 'offset': 20}).json()
    assert first['total'] == second['total'] == 23
    assert len({x['bank_id'] for x in first['items'] + second['items']}) == 23
    assert client.get('/api/banks?q=不存在', headers=h).json()['total'] == 0


def test_membership_counts_remove_and_delete_preserve(client, engine):
    h = login(client); a = new_bank(client, h, 'A'); b = new_bank(client, h, 'B')
    q = new_question(client, h, a)
    ids = {'question_ids': [q['question_id'], q['question_id']]}
    assert client.post(f'/api/banks/{b}/questions', headers=h, json=ids).json() == {'added_count': 1, 'existing_count': 0}
    assert client.post(f'/api/banks/{b}/questions', headers=h, json=ids).json() == {'added_count': 0, 'existing_count': 1}
    assert client.get(f'/api/banks/{a}', headers=h).json()['question_count'] == 1
    assert client.get(f'/api/banks/{b}', headers=h).json()['question_count'] == 1
    assert client.post(f'/api/banks/{a}/questions/remove', headers=h, json=ids).json()['removed_count'] == 1
    assert client.post(f'/api/banks/{a}/questions/remove', headers=h, json=ids).json()['not_linked_count'] == 1
    assert client.get('/api/workbench/questions?unclassified=true', headers=h).json()['total'] == 0
    assert client.delete(f'/api/banks/{b}', headers=h).status_code == 204
    unclassified = client.get('/api/workbench/questions?unclassified=true', headers=h).json()['items']
    assert len(unclassified) == 1 and unclassified[0]['question_id'] == q['question_id']
    assert unclassified[0]['bank_id'] is None
    for key in ('content', 'source', 'created_at', 'updated_at', 'audit_report'):
        assert unclassified[0][key] == q[key]
    with Session(engine) as session:
        assert session.scalar(select(func.count()).select_from(Member).where(Member.question_id == q['question_id'])) == 0


def test_member_search_pagination_and_all_uniqueness(client):
    h = login(client); a = new_bank(client, h); b = new_bank(client, h)
    ids = [new_question(client, h, a, f'题目 {i}')['question_id'] for i in range(23)]
    client.post(f'/api/banks/{b}/questions', headers=h, json={'question_ids': ids})
    before = client.get('/api/workbench/questions', headers=h).json()['total']
    assert before == 24  # fixture question plus the 23 new entities
    pages = [client.get(f'/api/banks/{b}/questions', headers=h, params={'offset': offset, 'limit': 20}).json() for offset in (0,20)]
    assert pages[0]['total'] == 23
    assert [q['question_id'] for page in pages for q in page['items']] == ids
    assert client.get(f'/api/banks/{b}/questions?q=不存在', headers=h).json()['total'] == 0
    assert client.get('/api/workbench/questions', headers=h, params={'bank_id': a, 'unclassified': True}).status_code == 422
    tag = draft()['knowledge_points'][0]
    response = client.get(f'/api/banks/{b}/questions', headers=h, params={'q': tag, 'question_type': 'choice', 'source': 'manual', 'difficulty': 'medium'})
    assert response.status_code == 200 and response.json()['total'] == 23


def test_bulk_invalid_and_rollback(client, engine, monkeypatch):
    h = login(client); a = new_bank(client, h); b = new_bank(client, h)
    q = new_question(client, h, a)['question_id']
    for ids in ([], [q]*101, [0], [True], ['1']):
        assert client.post(f'/api/banks/{b}/questions', headers=h, json={'question_ids': ids}).status_code == 422
    for action in ('', '/remove'):
        assert client.post(f'/api/banks/{b}/questions{action}', headers=h, json={'question_ids': [q, 999999]}).status_code == 404
    from app import banks
    real = banks.add_members
    def fail(session, bank, ids):
        real(session, bank, ids)
        raise IntegrityError('injected', {}, Exception('failure'))
    monkeypatch.setattr(banks, 'add_members', fail)
    assert client.post(f'/api/banks/{b}/questions', headers=h, json={'question_ids': [q]}).status_code == 409
    assert client.get(f'/api/banks/{b}', headers=h).json()['question_count'] == 0


def test_reorder_version_and_append(client):
    h = login(client); a = new_bank(client, h)
    ids = [new_question(client, h, a, f'顺序 {i}')['question_id'] for i in range(3)]
    before = client.get(f'/api/banks/{a}/questions', headers=h).json()
    moved = client.put(f'/api/banks/{a}/questions/{ids[2]}/position', headers=h,
                       json={'position': 0, 'expected_version': before['order_version']})
    assert moved.status_code == 200
    assert client.put(f'/api/banks/{a}/questions/{ids[0]}/position', headers=h,
                      json={'position': 1, 'expected_version': before['order_version']}).status_code == 409
    after = client.get(f'/api/banks/{a}/questions', headers=h).json()
    assert [q['question_id'] for q in after['items']] == [ids[2], ids[0], ids[1]]
    assert all(q['created_at'] == before['items'][ids.index(q['question_id'])]['created_at'] for q in after['items'])
    last = new_question(client, h, a, '追加')['question_id']
    assert client.get(f'/api/banks/{a}/questions', headers=h).json()['items'][-1]['question_id'] == last
    assert client.put(f'/api/banks/{a}/questions/{last}/position', headers=h,
                      json={'position': 100, 'expected_version': 0}).status_code == 422


def test_sharing_readonly_revoke_and_grade_change(client, engine, seeded):
    h = login(client); colleague = same_grade(engine, seeded); other = login(client, 'colleague')
    a = new_bank(client, h); q = new_question(client, h, a)
    assert client.get(f'/api/banks/{a}/share-candidates', headers=h).json()['items'][0]['teacher_id'] == colleague
    for _ in range(2):
        assert client.post(f'/api/banks/{a}/shares', headers=h, json={'teacher_id': colleague}).status_code == 200
    assert len(client.get(f'/api/banks/{a}/shares', headers=h).json()['items']) == 1
    shared = client.get('/api/banks?scope=shared', headers=other).json()
    assert shared['total'] == 1 and not shared['items'][0]['can_manage']
    detail = client.get(f'/api/banks/{a}', headers=other).json()
    assert detail['questions'][0]['answer'] == q['answer']
    writes = [('PUT', f'/api/banks/{a}', {'name': 'tamper'}), ('DELETE', f'/api/banks/{a}', None),
              ('POST', f'/api/banks/{a}/questions', {'question_ids': [q['question_id']]}),
              ('POST', f'/api/banks/{a}/questions/remove', {'question_ids': [q['question_id']]}),
              ('PUT', f"/api/banks/{a}/questions/{q['question_id']}/position", {'position': 0, 'expected_version': 1}),
              ('POST', f'/api/banks/{a}/shares', {'teacher_id': seeded['teacher_id']}),
              ('DELETE', f"/api/workbench/questions/{q['question_id']}", None)]
    for method, path, body in writes:
        assert client.request(method, path, headers=other, json=body).status_code == 404
    assert client.get('/api/workbench/questions', headers=other).json()['total'] == 0
    with Session(engine) as session:
        session.execute(delete(TeacherClassSubject).where(TeacherClassSubject.teacher_id == colleague)); session.commit()
    assert client.get(f'/api/banks/{a}/questions', headers=other).status_code == 404
    assert client.get('/api/banks?scope=shared', headers=other).json()['total'] == 0
    assert client.delete(f'/api/banks/{a}/shares/{colleague}', headers=h).status_code == 204
    assert client.get(f'/api/banks/{a}', headers=other).status_code == 404


def test_sharing_invalid_recipients_and_revoke(client, engine, seeded):
    h = login(client); a = new_bank(client, h)
    with Session(engine) as s:
        other_ids = list(s.scalars(select(Teacher.teacher_id)))
    for teacher_id in other_ids:
        assert client.post(f'/api/banks/{a}/shares', headers=h, json={'teacher_id': teacher_id}).status_code == 404
    colleague = same_grade(engine, seeded)
    assert client.post(f'/api/banks/{a}/shares', headers=h, json={'teacher_id': colleague}).status_code == 200
    recipient = login(client, 'colleague')
    assert client.delete(f'/api/banks/{a}/shares/{colleague}', headers=h).status_code == 204
    assert client.get(f'/api/banks/{a}', headers=recipient).status_code == 404


@pytest.mark.parametrize('name,status', [('student',403),('parent',403),('teacher2',404),('colleague',404)])
def test_all_bank_routes_permissions(client, name, status, seeded):
    h = login(client, name); bank = seeded['bank']
    for method, suffix, body in [('GET','',None),('PUT','',{'name':'x'}),('DELETE','',None),
        ('GET','/questions',None), ('POST','/questions',{'question_ids':[1]}),
        ('POST','/questions/remove',{'question_ids':[1]}),('DELETE','/questions/1',None),
        ('PUT','/questions/1/position',{'position':0,'expected_version':0}),
        ('GET','/share-candidates',None),('GET','/shares',None),('POST','/shares',{'teacher_id':1}),('DELETE','/shares/1',None)]:
        path=f'/api/banks/{bank}{suffix}'
        assert client.request(method,path,headers=h,json=body).status_code == status
        assert client.request(method,path,json=body).status_code == 401


def test_entity_update_delete_and_preset(client, engine, seeded):
    h = login(client); a = new_bank(client,h); b = new_bank(client,h)
    q = new_question(client,h,a); qid = q['question_id']
    client.post(f'/api/banks/{b}/questions',headers=h,json={'question_ids':[qid]})
    response=client.put(f'/api/workbench/questions/{qid}',headers=h,json={**draft(),'content':'修改后题干','bank_id':b,'confirm_review':True})
    assert response.status_code == 200
    assert client.get(f'/api/banks/{a}',headers=h).json()['questions'][0]['content']=='修改后题干'
    assert client.delete(f'/api/workbench/questions/{qid}',headers=h).status_code==204
    assert client.get(f'/api/banks/{a}',headers=h).json()['question_count']==0
    fixture=client.get(f"/api/banks/{seeded['bank']}",headers=h).json()['questions'][0]
    assert client.delete(f"/api/workbench/questions/{fixture['question_id']}",headers=h).status_code==409
    assert client.get(f"/api/banks/{seeded['bank']}",headers=h).json()['question_count']==1
    with Session(engine) as s:
        s.get(ExamBank,a).is_system=True;s.commit()
    assert client.delete(f'/api/banks/{a}',headers=h).status_code==409
    assert client.delete(f"/api/banks/{seeded['bank']}",headers=h).status_code==204
    assert any(row['question_id']==fixture['question_id'] for row in client.get('/api/workbench/questions?unclassified=true',headers=h).json()['items'])


def test_database_ownership_constraints(client, engine, seeded):
    h = login(client); a = new_bank(client,h); q = new_question(client,h,a)
    with Session(engine) as s:
        colleague=s.scalar(select(Teacher).join(Account).where(Account.username=='colleague'))
        other=ExamBank(name='同校其他教师',teacher_id=colleague.teacher_id,school_id=colleague.school_id)
        s.add(other);s.commit(); other_id=other.bank_id
    for bank_id, teacher_id, school_id in [(a,seeded['teacher_id'],1),(other_id,seeded['teacher_id'],1)]:
        with engine.connect() as c:
            transaction=c.begin()
            with pytest.raises(IntegrityError):
                c.execute(insert(Member).values(bank_id=bank_id,question_id=q['question_id'],teacher_id=teacher_id,
                                                school_id=school_id,position=0))
            transaction.rollback()
    with engine.connect() as c:
        transaction=c.begin()
        with pytest.raises(IntegrityError):
            c.execute(insert(Member).values(bank_id=seeded['bank']+1,question_id=q['question_id'],
                         teacher_id=seeded['teacher_id'],school_id=99999,position=0))
        transaction.rollback()


def test_concurrent_add_and_delete_version(client, engine):
    h=login(client); a=new_bank(client,h); b=new_bank(client,h); q=new_question(client,h,a)
    def add(_):
        return client.post(f'/api/banks/{b}/questions',headers=h,json={'question_ids':[q['question_id']]})
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(add,range(2)))
    assert all(r.status_code in (200,409) for r in results)
    assert any(r.status_code==200 for r in results)
    assert sum(r.json()['added_count'] for r in results if r.status_code==200)==1
    assert client.get(f'/api/banks/{b}',headers=h).json()['question_count']==1
    before=client.get(f'/api/banks/{b}',headers=h).json()['order_version']
    assert client.delete(f"/api/workbench/questions/{q['question_id']}",headers=h).status_code==204
    assert client.get(f'/api/banks/{b}',headers=h).json()['order_version']>before


@pytest.mark.parametrize('action',['remove','delete'])
def test_relationship_failure_is_atomic(client, monkeypatch, action):
    from app import banks
    h=login(client); a=new_bank(client,h); q=new_question(client,h,a)
    original=banks.clear_legacy_pointer
    def fail(*args,**kwargs):
        original(*args,**kwargs)
        raise IntegrityError('injected',{},Exception('failure'))
    monkeypatch.setattr(banks,'clear_legacy_pointer',fail)
    if action=='delete':
        result=client.delete(f'/api/banks/{a}',headers=h)
    else:
        result=client.post(f'/api/banks/{a}/questions/remove',headers=h,json={'question_ids':[q['question_id']]})
    assert result.status_code==409
    actual=client.get(f'/api/banks/{a}',headers=h).json()
    assert actual['question_count']==1 and actual['questions'][0]['bank_id']==a


def test_save_deleted_target_and_readonly_workbench(client,engine,seeded):
    h=login(client); a=new_bank(client,h); q=new_question(client,h,a)
    b=new_bank(client,h); colleague=same_grade(engine,seeded); other=login(client,'colleague')
    client.post(f'/api/banks/{a}/shares',headers=h,json={'teacher_id':colleague})
    owned=new_bank(client,other)
    assert client.post(f'/api/banks/{owned}/questions',headers=other,json={'question_ids':[q['question_id']]}).status_code==404
    assert client.put(f"/api/workbench/questions/{q['question_id']}",headers=other,
        json={**draft(),'bank_id':owned,'confirm_review':True}).status_code==404
    client.delete(f'/api/banks/{b}',headers=h)
    before=client.get('/api/workbench/questions',headers=h).json()['total']
    assert client.post('/api/workbench/questions',headers=h,json={**draft(),'bank_id':b,'confirm_review':True}).status_code==404
    assert client.get('/api/workbench/questions',headers=h).json()['total']==before


@pytest.mark.parametrize('change',['disabled','pending','different_grade'])
def test_shared_eligibility_is_rechecked(client,engine,seeded,change):
    h=login(client); a=new_bank(client,h); colleague=same_grade(engine,seeded); other=login(client,'colleague')
    client.post(f'/api/banks/{a}/shares',headers=h,json={'teacher_id':colleague})
    with Session(engine) as s:
        if change=='disabled':
            account=s.scalar(select(Account).where(Account.teacher_id==colleague));account.status='disabled'
        elif change=='pending':
            s.get(Teacher,colleague).status='pending'
        else:
            s.execute(delete(TeacherClassSubject).where(TeacherClassSubject.teacher_id==colleague))
            person=s.get(Teacher,colleague)
            grade=Grade(school_id=person.school_id,name='高二',year=2026);s.add(grade);s.flush()
            classroom=Class(school_id=person.school_id,grade=grade,name='二班');s.add(classroom);s.flush()
            s.add(TeacherClassSubject(teacher_id=colleague,school_id=person.school_id,class_id=classroom.class_id))
        s.commit()
    assert client.get(f'/api/banks/{a}',headers=other).status_code==(404 if change=='different_grade' else 401)
    assert client.post(f'/api/banks/{a}/shares',headers=h,json={'teacher_id':colleague}).status_code==404


def test_expired_disabled_new_routes(client,settings,engine,seeded):
    from jose import jwt
    import time
    token=jwt.encode({'sub':str(seeded['accounts']['teacher']),'iat':int(time.time())-120,'exp':int(time.time())-1},settings.secret_key,algorithm='HS256')
    paths=['/api/banks',f"/api/banks/{seeded['bank']}",f"/api/banks/{seeded['bank']}/questions",
           f"/api/banks/{seeded['bank']}/shares",f"/api/banks/{seeded['bank']}/share-candidates"]
    for path in paths:
        assert client.get(path,headers={'Authorization':'Bearer '+token}).status_code==401
    h=login(client)
    with Session(engine) as s:
        s.get(Account,seeded['accounts']['teacher']).status='disabled';s.commit()
    for path in paths:
        assert client.get(path,headers=h).status_code==401


def test_reorder_across_pages(client):
    h=login(client);bank=new_bank(client,h)
    ids=[new_question(client,h,bank,f'跨页顺序{i}')['question_id'] for i in range(23)]
    before=client.get(f'/api/banks/{bank}/questions',headers=h).json()
    assert client.put(f'/api/banks/{bank}/questions/{ids[0]}/position',headers=h,
        json={'position':21,'expected_version':before['order_version']}).status_code==200
    second=client.get(f'/api/banks/{bank}/questions?offset=20',headers=h).json()
    assert [row['question_id'] for row in second['items']]==[ids[21],ids[0],ids[22]]


def test_concurrent_target_loss_rolls_back(client,monkeypatch):
    from app import banks
    h=login(client);a=new_bank(client,h);b=new_bank(client,h);q=new_question(client,h,a)
    real=banks.add_members
    def lose_target(session,bank,ids):
        session.execute(delete(ExamBank).where(ExamBank.bank_id==bank.bank_id))
        return real(session,bank,ids)
    monkeypatch.setattr(banks,'add_members',lose_target)
    result=client.post(f'/api/banks/{b}/questions',headers=h,json={'question_ids':[q['question_id']]})
    assert result.status_code==409
    assert client.get(f'/api/banks/{b}',headers=h).json()['question_count']==0
