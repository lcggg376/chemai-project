"""Paper metadata respects original references, page boundaries and teacher work."""
from copy import deepcopy
from types import SimpleNamespace

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Question
from app.ocr_models import OCRBatch, OCRPage, OCRFile, OCRJob, OCRQuestionDraft, OCRImportReceipt
from app.services import ocr_pipeline as pipeline, ocr_providers as providers
from app.services.ocr_metadata import source_sections, source_metadata, sync_question_metadata, tags, apply_metadata, suggest_paper_groups
from test_auth import seeded, settings, login
from test_ocr import client, upload, drain, get_batch, ready_sheet, publish_body


def paper_batch(client, engine, seeded):
    headers = login(client)
    identity = upload(client, headers, seeded, purpose='question_paper').json()['batch_id']
    drain(engine)
    return headers, identity, get_batch(client, headers, identity)['pages'][0]['page_id']


def question(label, **fields):
    return {'label': label, 'data': {'content': '第'+label+'题的原题干', 'question_type': 'choice',
            'options': ['甲', '乙', '丙', '丁'], 'answer': 'A', 'analysis': '模型解题，不可采用',
            'knowledge_points': ['自动标签'], **fields}}


def save(db, identity, page_id, questions):
    pipeline.save_result(db, SimpleNamespace(kind='extract', page_id=page_id), db.get(OCRBatch, identity),
                         {'questions': questions, 'answers': []})
    db.flush()


def test_original_references_win_and_only_missing_knowledge_is_inferred(client, engine, seeded):
    headers, identity, page_id = paper_batch(client, engine, seeded)
    with Session(engine) as db:
        db.get(OCRPage, page_id).text = ('1.原题干\n【答案】 B\n【解析】原文第一行 $H_{2}O$\n'
            '第二行保留图1引用\n【知识点】化学式、物质分类\n2.另一题干\n学生答案：D')
        save(db, identity, page_id, [question('1'), question('2')]); db.commit()
    drafts = get_batch(client, headers, identity)['drafts']
    first, second = drafts
    assert first['data']['answer'] == 'B'
    assert first['data']['analysis'] == '原文第一行 $H_{2}O$\n第二行保留图1引用'
    assert first['data']['knowledge_points'] == ['化学式', '物质分类']
    assert first['field_origins']['knowledge_points'] == 'extracted'
    assert second['data']['answer'] == second['data']['analysis'] == ''
    assert second['data']['knowledge_points'] == ['自动标签']
    assert second['field_origins']['knowledge_points'] == 'inferred'


def test_late_next_page_reference_updates_previous_question_without_creating_a_duplicate(client, engine, seeded):
    headers, identity, page_id = paper_batch(client, engine, seeded)
    with Session(engine) as db:
        page = db.get(OCRPage, page_id)
        page.text = '7.第七题\n【答案】 A\n【解析】第七题解析\n8.第八题'
        second = OCRPage(batch_id=identity, file_id=page.file_id, number=1, preview_key=page.preview_key)
        db.add(second); db.flush(); second_id = second.page_id
        db.get(OCRFile, page.file_id).page_count = 2
        save(db, identity, page_id, [question('7'), question('8')])
        assert db.scalar(select(OCRQuestionDraft).where(OCRQuestionDraft.label == '8')).data['answer'] == ''
        pipeline.accept_ocr(db, db.get(OCRBatch, identity), second,
            {'text': '【答案】 B\n【解析】第八题解析\n续行与$SO_{2}$\n【知识点】因果关系\n9.第九题\n【答案】 C',
             'provider': 'test', 'needs_review': True})
        # The teacher starts extraction again after the continuation is present.
        save(db, identity, page_id, [question('8')])
        save(db, identity, second_id, [question('9')]); db.commit()
    drafts = {d['label']: d for d in get_batch(client, headers, identity)['drafts']}
    assert set(drafts) == {'7', '8', '9'}
    assert drafts['7']['data']['answer'] == 'A' and drafts['7']['data']['analysis'] == '第七题解析'
    assert drafts['8']['data']['answer'] == 'B' and drafts['8']['data']['analysis'] == '第八题解析\n续行与$SO_{2}$'
    assert drafts['8']['data']['knowledge_points'] == ['因果关系']
    assert drafts['9']['data']['answer'] == 'C' and drafts['9']['data']['analysis'] == ''
    assert any(s['page_id'] == second_id and s['origin'] == 'extracted_metadata' for s in drafts['8']['sources'])


@pytest.mark.parametrize('prefix', ['【答案】 B\n【解析】第八题解析', '8.【答案】 B\n【解析】第八题解析'])
def test_reference_page_finishing_first_never_creates_a_ghost_question(client, engine, seeded, prefix):
    headers, identity, page_id = paper_batch(client, engine, seeded)
    with Session(engine) as db:
        first = db.get(OCRPage, page_id)
        second = OCRPage(batch_id=identity, file_id=first.file_id, number=1, preview_key=first.preview_key,
                         text=prefix+'\n9.第九题\n【答案】 C')
        db.add(second); db.flush()
        save(db, identity, second.page_id, [question('8'), question('9')])
        assert [d.label for d in db.scalars(select(OCRQuestionDraft))] == ['9']
        pipeline.accept_ocr(db, db.get(OCRBatch, identity), first,
                           {'text': '8.第八题', 'provider': 'test', 'needs_review': True})
        save(db, identity, page_id, [question('8')]); db.commit()
    drafts = get_batch(client, headers, identity)['drafts']
    assert len(drafts) == 2
    eighth = next(d for d in drafts if d['label'] == '8')
    assert eighth['data']['answer'] == 'B' and eighth['data']['analysis'] == '第八题解析'
    assert eighth['sources'][0]['page_id'] == page_id


@pytest.mark.parametrize('second_file,number,text', [
    (2, 0, '【答案】 D'), (1, 2, '【答案】 D'), (1, 1, '7.另一个第七题\n【答案】 D'),
    (1, 1, '8.新题\n【答案】 D')], ids=['another_file', 'missing_page', 'ambiguous_label', 'next_question'])
def test_reference_does_not_cross_unproven_boundaries(second_file, number, text):
    pages = [SimpleNamespace(page_id=1, file_id=1, number=0, text='7.题干', revision=0),
             SimpleNamespace(page_id=2, file_id=second_file, number=number, text=text, revision=0)]
    assert source_metadata(source_sections(pages)[('1:0', '7')])['answer'] == ''


def test_later_explicit_numbered_answer_section_is_associated_without_guessing():
    pages = [SimpleNamespace(page_id=1, file_id=1, number=0, text='7.第七题\n8.第八题', revision=0),
             SimpleNamespace(page_id=2, file_id=1, number=1, text='7.【答案】 A\n【解析】第七题\n8.【答案】 B', revision=0)]
    sections = source_sections(pages)
    assert source_metadata(sections[('1:0', '7')])['answer'] == 'A'
    assert source_metadata(sections[('1:0', '8')])['answer'] == 'B'
    assert tags(['重复', '重复', '', 'x'*101] + [str(i) for i in range(25)]) == ['重复'] + [str(i) for i in range(19)]


def test_inline_original_headers_and_student_text_do_not_leak_into_reference_answers():
    page = SimpleNamespace(page_id=1, file_id=1, number=0, revision=0,
        text='1.题干\n【答案】选b项\n①\n【解析】第一行 $H_{2}O$\n第二行\n【知识点】化学式\n学生答案：D')
    source = source_metadata(source_sections([page])[('1:0', '1')])
    data, origins = apply_metadata(question('1')['data'], source)
    assert data['answer'] == 'B' and data['analysis'] == '第一行 $H_{2}O$\n第二行'
    assert data['knowledge_points'] == ['化学式'] and origins['knowledge_points'] == 'extracted'


def test_parenthesized_question_boundaries_and_explicit_analysis_steps_remain_separate():
    page = SimpleNamespace(page_id=1, file_id=1, number=0, revision=0,
        text='7.题干\n【答案】A\n【解析】原文解析\n1.推理步骤一\n2.推理步骤二\n8) 新题\n【答案】B\n【解析】新题解析\n（9）另一题\n【答案】C')
    sections = source_sections([page])
    seventh = source_metadata(sections[('1:0', '7')])
    assert seventh['answer'] == 'A'
    assert seventh['analysis'] == '原文解析\n1.推理步骤一\n2.推理步骤二'
    assert source_metadata(sections[('1:0', '8')])['answer'] == 'B'
    assert source_metadata(sections[('1:0', '9')])['answer'] == 'C'


@pytest.mark.parametrize('answer_heading', ['【答案】B\n【解析】', '【答案】B【解析】'], ids=['separate', 'inline'])
def test_cross_page_numbered_reasoning_does_not_shadow_the_next_formal_question(answer_heading):
    first = SimpleNamespace(page_id=1, file_id=1, number=0, revision=0,
        text='一、选择题\n1. 第一题\nA.甲\nB.乙\n' + answer_heading)
    second = SimpleNamespace(page_id=2, file_id=1, number=1, revision=0,
        text='1. 根据元素守恒判断。\n2. 根据电荷守恒计算。\n2. 实际第二题\nA.甲\nB.乙\nC.丙\nD.丁\n【答案】A')
    sections = list(source_sections([first, second]).values())
    assert [section['label'] for section in sections] == ['1', '2']
    assert not any(section['ambiguous'] for section in sections)
    assert source_metadata(sections[0])['analysis'] == '1. 根据元素守恒判断。\n2. 根据电荷守恒计算。'
    assert source_metadata(sections[1])['answer'] == 'A'
    assert sections[0]['end'] == (2, 2, '2. 实际第二题')


@pytest.mark.parametrize('label', ['1', '2'], ids=['duplicate_formal_question', 'next_formal_question'])
def test_analysis_cues_do_not_hide_formal_questions_with_explicit_answer_context(label):
    first = SimpleNamespace(page_id=1, file_id=1, number=0, revision=0,
        text='一、计算题\n1. 第一题\n【答案】2 g\n【解析】\n1. 根据质量守恒列式。')
    second = SimpleNamespace(page_id=2, file_id=1, number=1, revision=0,
        text=f'{label}. 根据题中数据计算未知物的质量。')
    third = SimpleNamespace(page_id=3, file_id=1, number=2, revision=0,
        text='【答案】3 g\n【解析】计算正确。')
    sections = list(source_sections([first, second, third]).values())
    if label == '1':
        assert len(sections) == 1 and sections[0]['ambiguous']
        assert sections[0]['conflict_pages'] == [2]
    else:
        assert [section['label'] for section in sections] == ['1', '2']
        assert source_metadata(sections[0])['analysis'] == '1. 根据质量守恒列式。'
        assert source_metadata(sections[1])['answer'] == '3 g'


def test_unconfirmed_split_does_not_mint_a_question_from_a_nested_subpart():
    first = SimpleNamespace(page_id=1, file_id=3, number=0, revision=0,
                            text='二、非选择题\n17.正式综合题\n(3)测量\n①记录实验。\n第1页/共3页')
    middle = SimpleNamespace(page_id=2, file_id=4, number=0, revision=0,
                             text='②补充实验式。\n(4)继续探究。\n①填写实验结果。\n(5)计算。\n'
                                  '【答案】(3)参照数据\n(4)见实验\n(5)见计算\n第2页/共3页')
    last = SimpleNamespace(page_id=3, file_id=4, number=1, revision=0,
                           text='【解析】补充说明。\n18.下一道正式题\n(1)实验步骤。\n第3页/共3页')
    pages = [first, middle, last]
    independent = {s['label']: s for s in source_sections(pages).values()}
    grouped = {s['label']: s for s in source_sections(pages, [[3, 4]]).values()}
    assert list(independent) == list(grouped) == ['17', '18']
    assert source_metadata(independent['17'])['answer'] == ''
    assert '(4)继续探究。' in [line for line, _ in grouped['17']['lines']]
    assert source_metadata(grouped['17'])['answer'].splitlines()[1] == '(4)见实验'


def test_parenthesized_formal_question_at_document_start_is_eligible():
    page = SimpleNamespace(page_id=2, file_id=4, number=0, revision=0,
                           text='（4）下列正确的是？\nA.甲\nB.乙\n【答案】 A\n第2页/共3页')
    section, = source_sections([page]).values()
    assert section['label'] == '4'
    assert source_metadata(section)['answer'] == 'A'


def test_paper_group_suggestion_checks_both_filename_ranges_and_original_footers():
    files = [SimpleNamespace(file_id=7, page_count=2, name='实验卷 -3-4.pdf'),
             SimpleNamespace(file_id=9, page_count=2, name='实验卷 -1-2.pdf')]
    pages = [SimpleNamespace(file_id=file_id, number=index, text=f'题目内容\n第{printed}页/共4页')
             for file_id, index, printed in [(7, 1, 4), (9, 0, 1), (7, 0, 3), (9, 1, 2)]]
    assert suggest_paper_groups(pages, files, None) == [[9, 7]]
    assert suggest_paper_groups(pages, files, [[7, 9]]) == []
    files[0].name = '另一份试卷 -3-4.pdf'
    assert suggest_paper_groups(pages, files, None) == []
    files[0].name = '实验卷 -3-4.pdf'
    pages[0].text = '本页中的引用第4页/共4页\n正文延续'
    assert suggest_paper_groups(pages, files, None) == []
    pages[0].text = '题目内容\n第3页/共4页'
    assert suggest_paper_groups(pages, files, None) == []


def test_unnumbered_single_question_preserves_explicit_source_metadata(client, engine, seeded):
    headers, identity, page_id = paper_batch(client, engine, seeded)
    with Session(engine) as db:
        page = db.get(OCRPage, page_id)
        page.text = '水的化学式是什么\nA.H2\nB.H2O\nC.O2\nD.CO2\n【答案】B\n【解析】原文解析'
        save(db, identity, page_id, [question('1')]); db.commit()
    draft, = get_batch(client, headers, identity)['drafts']
    assert draft['data']['answer'] == 'B' and draft['data']['analysis'] == '原文解析'


def test_metadata_only_sync_preserves_teacher_fields_stems_and_imported_drafts(client, engine, seeded):
    headers, identity, page_id = paper_batch(client, engine, seeded)
    with Session(engine) as db:
        page = db.get(OCRPage, page_id); page.text = '1.第一题\n2.第二题\n3.第三题'
        save(db, identity, page_id, [question('1'), question('2'), question('3')])
        drafts = db.scalars(select(OCRQuestionDraft).where(OCRQuestionDraft.batch_id == identity).order_by(OCRQuestionDraft.label)).all()
        first, second, third = drafts
        first.data = {**first.data, 'answer': 'D', 'analysis': '教师解析', 'knowledge_points': ['教师知识点']}
        first.field_origins = {**first.field_origins, 'answer': 'teacher', 'analysis': 'teacher', 'knowledge_points': 'teacher'}
        qid = db.scalar(select(Question.question_id).where(Question.bank_id == seeded['bank']))
        db.add(OCRImportReceipt(draft_id=third.draft_id, revision=third.revision, bank_id=seeded['bank'], question_id=qid))
        db.flush()
        snapshot = [deepcopy(d.data) for d in drafts]
        published_revision = third.revision
        page.text = '1.第一题\n【答案】 A\n2.第二题\n【答案】 B\n【解析】原文解析\n3.第三题\n【答案】 C'
        sync_question_metadata(db, db.get(OCRBatch, identity), {d.draft_id: ['推断知识点'] for d in drafts})
        assert first.data == snapshot[0] and third.data == snapshot[2] and third.revision == published_revision
        assert second.data['content'] == snapshot[1]['content'] and second.data['options'] == snapshot[1]['options']
        assert second.data['answer'] == 'B' and second.data['analysis'] == '原文解析'
        assert second.field_origins['knowledge_points'] == 'inferred'
        # A full re-extract also leaves an imported draft untouched.
        save(db, identity, page_id, [question('1'), question('2'), question('3', content='模型改写不得覆盖已入库题')])
        assert third.data == snapshot[2] and third.revision == published_revision
        batch = db.get(OCRBatch, identity); batch.purpose = 'answer_sheet'
        assert sync_question_metadata(db, batch, {second.draft_id: ['不得用于答题卡']}) == []
        db.rollback()


def test_explicit_reextract_runs_after_success_and_fences_repeat_or_unauthorized_requests(client, engine, seeded, monkeypatch):
    headers, identity, page_id = paper_batch(client, engine, seeded)
    with Session(engine) as db:
        page = db.get(OCRPage, page_id); page.text = '1.第一题\n【答案】 B'
        old = pipeline.enqueue(db, db.get(OCRBatch, identity), 'extract', f'page:{page_id}', {'revision': page.revision}, page_id=page_id)
        old.state = 'succeeded'; db.commit()
    before = get_batch(client, headers, identity)['pages'][0]
    path = f'/api/ocr/pages/{page_id}/extract'
    assert client.post(path, headers=login(client, 'teacher2'), json={'revision': before['revision']}).status_code == 404
    result = client.post(path, headers=headers, json={'revision': before['revision']})
    assert result.status_code == 200
    assert result.json()['pages'][0]['text'] == before['text']
    repeated = client.post(path, headers=headers, json={'revision': before['revision']})
    assert repeated.status_code == 200
    assert repeated.json()['pages'][0]['revision'] == before['revision']
    assert len(repeated.json()['jobs']) == len(result.json()['jobs'])
    calls = []
    def model(prompt, payload):
        calls.append(payload)
        assert '推断1至5个具体化学知识点' in prompt
        return {'questions': [question('1')], 'answers': []}
    monkeypatch.setattr(providers, 'model_json', model); drain(engine)
    assert len(calls) == 1
    batch = get_batch(client, headers, identity)
    assert len([j for j in batch['jobs'] if j['kind'] == 'extract' and j['state'] == 'succeeded']) == 2
    assert batch['drafts'][0]['data']['answer'] == 'B'
    assert batch['drafts'][0]['field_origins']['knowledge_points'] == 'inferred'


@pytest.mark.parametrize('published', [False, True], ids=['unpublished_allowed', 'published_protected'])
def test_reextract_keeps_published_student_source_immutable(client, engine, seeded, published):
    headers = login(client)
    batch = ready_sheet(client, headers, engine, seeded)
    page_id = batch['pages'][0]['page_id']
    with Session(engine) as db:
        db.get(OCRPage, page_id).text = '1.学生作答 B'
        db.commit()
    if published:
        response = client.post(f"/api/ocr/batches/{batch['batch_id']}/publish", headers=headers, json=publish_body(batch))
        assert response.status_code == 200
    before = get_batch(client, headers, batch['batch_id'])
    revision = before['pages'][0]['revision']
    response = client.post(f'/api/ocr/pages/{page_id}/extract', headers=headers, json={'revision': revision})
    if published:
        assert response.status_code == 409 and '已发布作答' in response.json()['detail']
        assert get_batch(client, headers, batch['batch_id']) == before
    else:
        assert response.status_code == 200
        after = response.json()
        assert after['pages'][0]['revision'] == revision + 1
        assert after['pages'][0]['text'] == before['pages'][0]['text']
        assert len(after['jobs']) == len(before['jobs']) + 1
