"""Real response replay with explicit test model output; no paid providers."""
import io
import json
from pathlib import Path
from copy import deepcopy
import pytest

from PIL import Image, ImageDraw
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from app.models import Question, ExamPaperQuestion, ExamRecord, DiagnosisJob
from app.services import ocr_providers as providers
from test_ocr import client, drain, get_batch
from test_auth import seeded, settings, login

FIXTURES = Path(__file__).parent / 'fixtures' / 'ocr_fidelity'


@pytest.mark.parametrize('problem,expected', [
    ('options', 'invalid_extracted_options'), ('fake_asset', 'model_cannot_create_asset_references'),
    ('duplicate_label', 'ambiguous_extracted_question_labels'), ('formula', 'extracted_formula_missing')])
def test_bad_model_output_is_visible_failure_without_partial_drafts(client, engine, seeded, monkeypatch, problem, expected):
    from test_ocr import upload
    response = json.loads((FIXTURES / 'baidu_chemistry.json').read_text(encoding='utf-8'))
    output = json.loads((FIXTURES / 'extracted_questions.json').read_text(encoding='utf-8'))
    if problem == 'options':
        output['questions'][0]['data']['options'] = 'A.one\nB.two\nC.three\nD.four\nunknown extra'
    elif problem == 'fake_asset':
        output['questions'][0]['data']['visual_content'] = {'blocks': [{'asset_id': 'a' * 32}]}
    elif problem == 'duplicate_label':
        output['questions'][1]['label'] = output['questions'][0]['label']
    else:
        output['questions'][2]['data']['options'][0] = '模型遗漏下标'
    monkeypatch.setattr(providers.BAIDU, 'recognize', lambda path: providers.BaiduOCR.normalize(response['raw'], response['size']))
    monkeypatch.setattr(providers, 'model_json', lambda *args: output)
    headers = login(client)
    identity = upload(client, headers, seeded, purpose='question_paper').json()['batch_id']
    drain(engine)
    batch = get_batch(client, headers, identity)
    assert client.post(f'/api/ocr/batches/{identity}/recognize', headers=headers,
        json={'revision': batch['revision'], 'request_key': 'bad-model'}).status_code == 200
    drain(engine)
    result = get_batch(client, headers, identity)
    assert result['drafts'] == []
    assert client.post(f'/api/ocr/batches/{identity}/extract', headers=headers,
        json={'revision': result['revision'], 'request_key': 'extract-bad-model'}).status_code == 200
    drain(engine)
    result = get_batch(client, headers, identity)
    if problem == 'duplicate_label':
        assert not result['drafts']
        assert any(j['state'] == 'failed' and j['error'] == expected for j in result['jobs']), result['jobs']
    else:
        failed_label = '3' if problem == 'formula' else '1'
        assert [draft['label'] for draft in result['drafts']] == [label for label in '1234' if label != failed_label]
        assert any(item['label'] == failed_label and item['reason'] == expected
                   for item in result['progress']['pending_questions']), result['progress']


def test_four_question_import_sharing_and_frozen_readers(client, engine, seeded, settings, monkeypatch):
    response = json.loads((FIXTURES / 'baidu_chemistry.json').read_text(encoding='utf-8'))
    extraction = json.loads((FIXTURES / 'extracted_questions.json').read_text(encoding='utf-8'))
    calls = []
    def model(prompt, payload):
        calls.append(payload)
        assert 'H_{2}O' in payload['text'] and 'SO_{4}^{2-}' in payload['text']
        assert '\nA A\n' not in payload['text'] and '\nD.D' not in payload['text']
        return deepcopy(extraction)
    def forbidden(*args, **kwargs):
        raise AssertionError('离线验收不得调用外部供应商')
    monkeypatch.setattr(providers.httpx, 'post', forbidden)
    monkeypatch.setattr(providers.BAIDU, 'recognize', lambda path: providers.BaiduOCR.normalize(response['raw'], response['size']))
    monkeypatch.setattr(providers, 'model_json', model)
    image = Image.new('RGB', tuple(response['size']), 'white')
    drawing = ImageDraw.Draw(image)
    drawing.polygon([(220, 540), (280, 540), (300, 585), (280, 625), (220, 625), (210, 585)], outline='black', width=3)
    output = io.BytesIO(); image.save(output, 'PNG')
    headers = login(client)
    uploaded = client.post('/api/ocr/batches', headers=headers,
        data={'class_id': seeded['class'], 'purpose': 'question_paper', 'request_key': 'fidelity-four'},
        files=[('files', ('geometry.png', output.getvalue(), 'image/png'))])
    assert uploaded.status_code == 201
    identity = uploaded.json()['batch_id']; drain(engine)
    batch = get_batch(client, headers, identity)
    started = client.post(f'/api/ocr/batches/{identity}/recognize', headers=headers,
        json={'revision': batch['revision'], 'request_key': 'recognize'})
    assert started.status_code == 200; drain(engine)
    batch = get_batch(client, headers, identity)
    assert not calls and not batch['drafts']
    started_extract = client.post(f'/api/ocr/batches/{identity}/extract', headers=headers,
                json={'revision': batch['revision'], 'request_key': 'extract-fidelity-four'})
    assert started_extract.status_code == 200, started_extract.text
    drain(engine)
    batch = get_batch(client, headers, identity)
    assert len(batch['drafts']) == 4
    draft_ids = [d['draft_id'] for d in batch['drafts']]
    page = batch['pages'][0]
    regions = [{'id': 'option_' + letter, 'question_label': '1', 'slot': letter, 'kind': 'image',
                'confirmed': True, 'rect': {'left': 190 + n * 115, 'top': 184, 'width': 115, 'height': 195}}
               for n, letter in enumerate('ABCD')]
    regions += [{'id': 'structure', 'question_label': '2', 'slot': 'content', 'kind': 'image', 'confirmed': True,
                 'rect': {'left': 205, 'top': 530, 'width': 110, 'height': 105}},
                {'id': 'table', 'question_label': '4', 'slot': 'content', 'kind': 'table', 'confirmed': True,
                 'rect': {'left': 190, 'top': 920, 'width': 500, 'height': 230},
                 'table': {'rows': [['选项', '劳动项目', '化学知识']] +
                    [[letter, option.split('；')[0], option.split('；')[1]]
                     for letter, option in zip('ABCD', extraction['questions'][3]['data']['options'])]}}]
    saved = client.put(f"/api/ocr/pages/{page['page_id']}/regions", headers=headers,
        json={'revision': page['revision'], 'regions': regions})
    assert saved.status_code == 200
    page = saved.json()['pages'][0]
    assert client.post(f"/api/ocr/pages/{page['page_id']}/extract", headers=headers,
                       json={'revision': page['revision']}).status_code == 200
    drain(engine)
    batch = get_batch(client, headers, identity)
    assert [d['draft_id'] for d in batch['drafts']] == draft_ids
    assert len(batch['drafts'][0]['data']['visual_content']['blocks']) == 4
    assert calls[-1]['content_document']['regions'][4]['question_label'] == '2'
    assert all(d['data']['answer'] == '' and d['data']['knowledge_points'] == [] for d in batch['drafts'])
    selected = []
    for draft in batch['drafts']:
        # Explicit teacher-supplied test values, not inferred reference answers.
        data = {**draft['data'], 'answer': 'A', 'knowledge_points': ['化学式']}
        edited = client.patch(f"/api/ocr/drafts/{draft['draft_id']}", headers=headers,
            json={'revision': draft['revision'], 'label': draft['label'], 'data': data,
                  'source_page_ids': [page['page_id']]})
        assert edited.status_code == 200, edited.text
        current = edited.json()
        audit = client.post(f"/api/ocr/drafts/{draft['draft_id']}/audit", headers=headers,
                            json={'revision': current['revision']})
        assert audit.status_code == 200, audit.text
        selected.append({'draft_id': draft['draft_id'], 'revision': current['revision'],
                         'bank_id': seeded['bank'], 'confirm_review': True})
    latest = get_batch(client, headers, identity)
    with Session(engine) as db:
        grades_before = db.scalar(select(func.count()).select_from(ExamRecord))
        diagnosis_before = db.scalar(select(func.count()).select_from(DiagnosisJob))
    imported = client.post(f'/api/ocr/batches/{identity}/import', headers=headers,
                          json={'revision': latest['revision'], 'request_key': 'import-four', 'drafts': selected})
    assert imported.status_code == 200, imported.text
    assert imported.json()['saved'] == 4, imported.text
    repeated = client.post(f'/api/ocr/batches/{identity}/import', headers=headers,
                          json={'revision': get_batch(client, headers, identity)['revision'], 'request_key': 'again', 'drafts': selected})
    assert [r['question_id'] for r in repeated.json()['items']] == [r['question_id'] for r in imported.json()['items']]
    qid = imported.json()['items'][1]['question_id']
    with Session(engine) as db:
        q = db.get(Question, qid)
        asset_id = q.visual_content['blocks'][0]['asset_id']
        editable = {k: getattr(q, k) for k in ('content', 'question_type', 'answer', 'analysis', 'difficulty', 'knowledge_points')}
        editable['options'] = [o['text'] for o in q.options]
        editable.update(bank_id=seeded['bank'], confirm_review=True)
        assert db.scalar(select(func.count()).select_from(ExamRecord)) == grades_before
        assert db.scalar(select(func.count()).select_from(DiagnosisJob)) == diagnosis_before
    legacy_edit = client.put(f'/api/workbench/questions/{qid}', headers=headers, json=editable)
    assert legacy_edit.status_code == 200, legacy_edit.text
    assert legacy_edit.json()['visual_content']['blocks'][0]['asset_id'] == asset_id
    library = client.get('/api/workbench/questions', headers=headers)
    assert asset_id in json.dumps(library.json())
    with Session(engine) as db:
        from app.agent.tools.common import question_data
        assert question_data(db.get(Question, qid))['visual_content']['blocks'][0]['asset_id'] == asset_id
    with Session(engine) as db:
        from app.models import ExamBank
        from app.auth import load_principal
        teacher2 = load_principal(db, seeded['accounts']['teacher2'])
        foreign_bank = db.scalar(select(ExamBank.bank_id).where(ExamBank.teacher_id == teacher2.profile_id))
    graft = client.post('/api/workbench/questions', headers=login(client, 'teacher2'), json={
        **editable, 'bank_id': foreign_bank, 'visual_content': legacy_edit.json()['visual_content']})
    assert graft.status_code == 404
    resource = '/api/question-assets/' + asset_id
    crop = client.get(resource, headers=headers)
    assert crop.status_code == 200
    with Image.open(io.BytesIO(crop.content)) as cropped:
        assert cropped.size == (110, 105)
        assert cropped.convert('L').getextrema()[0] < 100
    from test_banks import same_grade
    colleague = same_grade(engine, seeded)
    other = login(client, 'colleague')
    assert client.post(f"/api/banks/{seeded['bank']}/shares", headers=headers,
                       json={'teacher_id': colleague}).status_code == 200
    assert client.get(resource, headers=other).status_code == 200
    assert client.get(f"/api/ocr/pages/{page['page_id']}/preview", headers=other).status_code == 404
    client.delete(f"/api/banks/{seeded['bank']}/shares/{colleague}", headers=headers)
    assert client.get(resource, headers=other).status_code == 404
    paper = client.post('/api/ocr/papers', headers=headers, json={
        'class_id': seeded['class'], 'name': '图文冻结验收', 'items': [
            {'label': '2', 'max_score': '5', 'question_id': qid, 'confirm_review': True}]})
    assert paper.status_code == 200, paper.text
    before = paper.json()['items'][0]['snapshot']
    assert before['visual_content']['blocks'][0]['asset_id'] == asset_id
    student = login(client, 'student')
    assert client.get(resource, headers=student).status_code == 404  # no published student record yet
    from app.models import WrongBook
    with Session(engine) as db:
        db.add(WrongBook(student_id=seeded['student'], school_id=db.get(Question, qid).school_id, question_id=qid))
        db.commit()
    # Legacy notebook entries can expose the source question without an exam/practice record.
    assert client.get(resource, headers=student).status_code == 200
    notebook = client.get('/api/wrong-questions', headers=student)
    assert notebook.status_code == 200
    assert any(asset_id in json.dumps(r['question']) for r in notebook.json()['items'])
    from app.practice_models import PracticeSession
    from app.services.adaptive_practice import add_item
    from app.services.ocr_grading import paper_hash, configuration
    from app.ocr_models import OCRPaperConfiguration
    from app.models import ExamPaper
    from app.auth import load_principal
    with Session(engine) as db:
        question = db.get(Question, qid)
        practice = PracticeSession(school_id=question.school_id, teacher_id=question.teacher_id,
            student_id=seeded['student'], request_key='fidelity-practice', request_hash='f' * 64,
            target_count=1, config={'knowledge_points': ['化学式'], 'question_types': ['choice']})
        db.add(practice); db.flush()
        practice_item = add_item(db, practice, question, {'knowledge_point': '化学式', 'difficulty': 'medium'}, 'bank')
        practice_id = practice.session_id
        frozen_paper = db.get(ExamPaper, paper.json()['paper_id'])
        config = db.get(OCRPaperConfiguration, frozen_paper.paper_id)
        config.frozen_hash = paper_hash(frozen_paper, config)
        db.commit()
    assert client.get(resource, headers=student).status_code == 200
    practice_view = client.get(f'/api/practice/sessions/{practice_id}', headers=student)
    assert practice_view.status_code == 200
    assert asset_id in json.dumps(practice_view.json())
    with Session(engine) as db:
        question = db.get(Question, qid)
        question.content = '后续修改的题干'
        question.visual_content = {'blocks': []}
        db.commit()
        configuration(db, load_principal(db, seeded['accounts']['teacher']), paper.json()['paper_id'])
    assert client.get(f"/api/ocr/papers/{paper.json()['paper_id']}", headers=headers).json()['items'][0]['snapshot'] == before
    assert client.get(resource, headers=headers).content == crop.content
    assert client.get(resource, headers=student).content == crop.content  # frozen practice survives editing
    from fastapi.testclient import TestClient
    from main import create_app
    with TestClient(create_app(settings, engine, diagnosis_worker=False, practice_worker=False,
            warning_worker=False, ocr_worker=False, student_worker=False, parent_worker=False,
            teacher_chat_worker=False)) as restarted:
        assert restarted.get(resource, headers=student).content == crop.content
        assert restarted.get(resource, headers=other).status_code == 404
    with Session(engine) as db:
        assert db.scalar(select(func.count()).select_from(ExamRecord)) == grades_before
        assert db.scalar(select(func.count()).select_from(DiagnosisJob)) == diagnosis_before
