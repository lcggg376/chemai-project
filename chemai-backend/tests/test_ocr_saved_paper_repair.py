"""Saved recognition must reach the draft review exactly as a new derivation would."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ocr_document import ContentDocument, Rectangle, Region, TextBlock
from app.ocr_models import OCRBatch, OCREvidence, OCRPage, OCRQuestionDraft
from app.services import ocr_providers as providers
from app.services.ocr_paper_context import paper_source, section_fingerprint
from test_auth import login, seeded, settings
from test_ocr import client, drain, get_batch
from test_ocr_content_refresh import historic, historical_projection
from test_ocr_import_reliability import CHOICES, request_extraction, upload_parts


def test_draft_places_nonchoice_graphics_between_original_lines(client, engine, seeded, monkeypatch):
    headers = login(client)
    lines = ['17. 实验问题。', '(1) 请观察第一张图。', '(2) 请观察第二张图。', '(3) 写出结论 ______。', '【答案】原卷答案。']
    batch = upload_parts(client, headers, seeded, engine, ['二、非选择题\n' + '\n'.join(lines)])
    with Session(engine) as db:
        page = db.get(OCRPage, batch['pages'][0]['page_id'])
        page.content_document = ContentDocument(size=(200, 300), blocks=[
            TextBlock(id=f'line_{i}', source=line, text=line,
                      location=Rectangle(left=4, top=top, width=92, height=5))
            for i, (line, top) in enumerate(zip(lines, [8, 20, 48, 80, 100]))
        ], regions=[Region(id=f'graphic_{i}', rect=Rectangle(left=4, top=top, width=72, height=16),
                           question_label='17', confirmed=True)
                    for i, top in enumerate([28, 56])]).model_dump(mode='json')
        db.commit()
    monkeypatch.setattr(providers, 'model_json', lambda *_: {'questions': [{'label': '17',
        'data': {'content': '模型漏掉部分小问', 'question_type': 'experiment'}}]})
    result = request_extraction(client, headers, engine, batch)
    assert result['drafts'], result['progress']['pending_questions']
    draft, = result['drafts']
    assert draft['data']['content'].splitlines() == lines[:-1]
    assert [block['after_line'] for block in draft['data']['visual_content']['blocks']] == [1, 2]
    revised = '\n'.join(['补充说明', *lines[:2], '(2) 核对反应结果。', lines[3]])
    response = client.patch(f"/api/ocr/drafts/{draft['draft_id']}", headers=headers, json={
        'revision': draft['revision'], 'label': '17', 'source_page_ids': [batch['pages'][0]['page_id']],
        'data': {'content': revised, 'question_type': 'experiment'},
    })
    assert response.status_code == 200, response.text
    edited, = get_batch(client, headers, batch['batch_id'])['drafts']
    figures = edited['data']['visual_content']['blocks']
    assert [block.get('after_line') for block in figures] == [2, None]
    assert [block['asset_id'] for block in figures] == [block['asset_id'] for block in draft['data']['visual_content']['blocks']]
    assert edited['field_origins']['visual_content'] == 'extracted'


def test_verified_cross_file_subquestions_keep_source_text_and_do_not_count_as_drafts(client, engine, seeded, monkeypatch):
    headers = login(client)
    batch = upload_parts(client, headers, seeded, engine, [
        '一、选择题\n4. 原来的选择题' + CHOICES + '\n二、非选择题\n17. 实验问题\n(1) 保留本小问。',
        '② 续上一小问。\n(4) 保留跨页的小问。\n(5) 写出原式。\n【答案】(1) 标准答案。\n18. 下一道题' + CHOICES,
    ])
    first, continuation = [p['page_id'] for p in batch['pages']]
    with Session(engine) as db:
        old_page = db.get(OCRPage, continuation)
        db.add(OCRQuestionDraft(batch_id=batch['batch_id'], label='4', data={'content':'旧的误拆小问'},
            sources=[{'page_id': continuation, 'revision': old_page.revision, 'origin': 'extracted'}],
            field_origins={'content': 'extracted'}, paper_scope=f'{old_page.file_id}:0', source_fingerprint='old'))
        existing = OCRQuestionDraft(batch_id=batch['batch_id'], label='18',
            data={'content': '原草稿', 'knowledge_points': ['教师添加的知识点']},
            sources=[{'page_id': continuation, 'revision': old_page.revision, 'origin': 'extracted'}],
            field_origins={'content': 'extracted', 'knowledge_points': 'teacher'},
            paper_scope=f'{old_page.file_id}:0', source_fingerprint='old-18')
        db.add(existing)
        db.commit()
        existing_id = existing.draft_id
    files = [f['file_id'] for f in batch['files']]
    path = f"/api/ocr/batches/{batch['batch_id']}"
    grouped = client.post(path + '/paper-groups', headers=headers, json={'revision': batch['revision'], 'groups': [files]})
    assert grouped.status_code == 200, grouped.text

    def incomplete_model(_prompt, payload):
        return {'questions': [{'label': label, 'data': {
            'content': '只摘出一部分', 'question_type': 'experiment' if label=='17' else 'choice',
            'options': None if label=='17' else ['甲','乙','丙','丁']}}
            for label in payload['owned_labels']]}

    monkeypatch.setattr(providers, 'model_json', incomplete_model)
    result = request_extraction(client, headers, engine, grouped.json())
    assert [draft['label'] for draft in result['drafts']] == ['4','17','18']
    assert result['drafts'][2]['draft_id'] == existing_id
    assert result['drafts'][2]['data']['knowledge_points'] == ['教师添加的知识点']
    seventeenth = result['drafts'][1]
    assert '(4) 保留跨页的小问。' in seventeenth['data']['content']
    assert '(5) 写出原式。' in seventeenth['data']['content']
    assert '标准答案' not in seventeenth['data']['content'] and '标准答案' in seventeenth['data']['answer']
    assert {s['page_id'] for s in seventeenth['sources']} == {first, continuation}
    with Session(engine) as db:
        assert db.scalar(select(OCRQuestionDraft).where(OCRQuestionDraft.data['content'].as_string() == '旧的误拆小问'))


def test_extract_refreshes_completed_old_projection_before_model_and_keeps_teacher_fields(client, engine, seeded, monkeypatch):
    headers, batch_id, page_id, draft_id = historic(client, engine, seeded, monkeypatch)
    with Session(engine) as db:
        page = historical_projection(db, page_id)
        batch = db.get(OCRBatch, batch_id)
        _, sections, _ = paper_source(db, batch, text_only=True)
        draft = db.get(OCRQuestionDraft, draft_id)
        section, = sections.values()
        draft.source_fingerprint = section_fingerprint(section)
        draft.paper_scope = section['scope']
        db.commit()
    original = get_batch(client, headers, batch_id)
    assert original['progress']['question_counts']['ready'] == 0
    assert original['progress']['can_extract'] and original['progress']['stale_evidence_pages'] == 1
    calls = []

    def extract(_prompt, payload):
        calls.append(payload)
        assert any(region['kind']=='image' for region in payload['content_document']['regions'])
        return {'questions': [{'label':'7','data':{'content':'能满足转化关系的是','options':['甲','乙','丙','丁']}}]}

    monkeypatch.setattr(providers, 'model_json', extract)
    result = request_extraction(client, headers, engine, original)
    assert len(calls) == 1 and result['progress']['stale_evidence_pages'] == 0
    draft, = result['drafts']
    assert draft['draft_id'] == draft_id and draft['data']['answer'] == 'B'
    assert draft['data']['knowledge_points'] == ['已有知识点']
    assert [asset['kind'] for asset in draft['data']['visual_content']['blocks']] == ['image']
    with Session(engine) as db:
        assert len(list(db.scalars(select(OCREvidence).where(OCREvidence.page_id == page_id)))) == 1
