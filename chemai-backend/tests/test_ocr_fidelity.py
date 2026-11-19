"""Actual provider regression; no credentials, network or operator database."""
import json
from pathlib import Path

import pytest
from PIL import Image

from app.services.ocr_providers import BaiduOCR

FIXTURES = Path(__file__).parent / 'fixtures' / 'ocr_fidelity'


@pytest.fixture
def response():
    return json.loads((FIXTURES / 'baidu_chemistry.json').read_text(encoding='utf-8'))


def test_fixture_is_portable_and_deidentified(response):
    assert len(response['raw']['formula_result']) == 13
    assert not set(response['raw']) & {'log_id', 'access_token', 'storage_key'}
    with Image.open(FIXTURES / 'grid.png') as image:
        assert image.size == (800, 600)


def test_actual_response_restores_formula_without_changing_claims(response):
    result = BaiduOCR.normalize(response['raw'], response['size'])
    assert '1molH_{2}O' in result['text'].replace(' ', '')
    assert '是否含$SO_{4}^{2-}$' in result['text']
    assert '质量为10g' in result['text'].replace('$', '')
    assert '化合价为+6' in result['text']
    assert result['raw'] == response['raw']


def test_complete_formula_is_not_duplicated(response):
    result = BaiduOCR.normalize(response['raw'], response['size'])
    assert result['text'].count('rightleftharpoons') == 1
    assert result['text'].count('downarrow') == 1


@pytest.mark.parametrize('value', [float('nan'), float('inf'), -1])
def test_invalid_region_coordinates(value):
    from app.ocr_document import Rectangle
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        Rectangle(left=value, top=0, width=10, height=10)


def test_document_bounds_duplicates_and_limits():
    from app.ocr_document import ContentDocument, Region
    from pydantic import ValidationError
    assert ContentDocument(size=(100, 100)).regions == []
    region = Region(id='r1', rect={'left': 90, 'top': 0, 'width': 20, 'height': 10})
    with pytest.raises(ValidationError):
        ContentDocument(size=(100, 100), regions=[region])
    region.rect.left = 0
    with pytest.raises(ValidationError):
        ContentDocument(size=(100, 100), regions=[region, region])
    with pytest.raises(ValidationError):
        ContentDocument(size=(100, 100), regions=[region] * 101)
    with pytest.raises(ValidationError):
        Region(id='../../private', rect=region.rect)


def test_competing_formulas_and_missing_geometry_do_not_replace():
    from app.services.ocr_fidelity import derive
    location = {'left': 0, 'top': 0, 'width': 100, 'height': 20}
    raw = {'formula_result': [
        {'form_words': 'H_{2}O', 'form_location': location},
        {'form_words': 'H_{3}O', 'form_location': location},
        {'form_words': 'H_{4}O'},
    ]}
    doc = derive(raw, [{'text': '水是HO', 'location': location}], [200, 200])
    assert doc.blocks[0].text == '水是HO'
    assert all(f.status == 'needs_review' for f in doc.formulas)


def test_original_and_recovery_provenance(response):
    result = BaiduOCR.normalize(response['raw'], response['size'])
    document = result['content_document']
    assert any(f['status'] == 'recovered' and f['latex'] == 'SO_{4}^{2-}' for f in document['formulas'])
    assert any('lmolHO' in b['source'] and 'H_{2}O' in b['text'] for b in document['blocks'])
    assert any(b['kind'] == 'answer_control' for b in document['blocks'])
    assert all(line['confidence'] is None for line in result['lines'])


def test_formal_visual_content_accepts_only_bounded_resource_references():
    from app.ocr_document import VisualContent
    from pydantic import ValidationError
    assert VisualContent().blocks == []
    assert VisualContent(blocks=[{'asset_id': 'a' * 32}]).blocks[0].slot == 'content'
    for block in [{'asset_id': '../../page.jpg'}, {'asset_id': 'a' * 32, 'slot': 'E'},
                  {'asset_id': 'a' * 32, 'page_id': 5}]:
        with pytest.raises(ValidationError):
            VisualContent(blocks=[block])
    with pytest.raises(ValidationError):
        VisualContent(blocks=[{'asset_id': 'a' * 32}] * 21)


def test_legacy_evidence_rebuild_is_explicit_and_revision_safe(client, engine, seeded, response, monkeypatch):
    from sqlalchemy.orm import Session
    from app.ocr_models import OCRPage, OCREvidence
    from app.services import ocr_providers
    from test_ocr import upload, drain, get_batch
    from test_auth import login
    headers = login(client)
    identity = upload(client, headers, seeded).json()['batch_id']
    drain(engine)
    page_id = get_batch(client, headers, identity)['pages'][0]['page_id']
    original = '\n'.join(x['words'] for x in response['raw']['words_result'])
    with Session(engine) as db:
        page = db.get(OCRPage, page_id)
        page.text = '教师已有修正'
        db.add(OCREvidence(page_id=page_id, provider='baidu:doc_analysis', result={
            'raw': response['raw'], 'size': response['size'], 'text': original}))
        db.commit()
    def forbidden(*args, **kwargs):
        raise AssertionError('不允许付费重识别或模型调用')
    monkeypatch.setattr(ocr_providers.BAIDU, 'recognize', forbidden)
    monkeypatch.setattr(ocr_providers, 'model_json', forbidden)
    candidate = client.get(f'/api/ocr/pages/{page_id}/content-rebuild', headers=headers)
    assert candidate.status_code == 200
    assert 'H_{2}O' in candidate.json()['text']
    assert get_batch(client, headers, identity)['pages'][0]['text'] == '教师已有修正'
    revision = candidate.json()['revision']
    assert client.post(f'/api/ocr/pages/{page_id}/content-adopt', headers=headers,
                       json={'revision': revision + 1}).status_code == 409
    accepted = client.post(f'/api/ocr/pages/{page_id}/content-adopt', headers=headers,
                           json={'revision': revision})
    assert accepted.status_code == 200
    page = accepted.json()['pages'][0]
    assert page['content_document']['evidence_id']
    assert 'H_{2}O' in page['text']
    edited = client.patch(f'/api/ocr/pages/{page_id}', headers=headers,
                          json={'revision': page['revision'], 'text': '再次手工修正'})
    assert edited.status_code == 200
    doc = edited.json()['pages'][0]['content_document']
    assert doc['text_override'] == '再次手工修正'
    assert all(f['status'] == 'needs_review' for f in doc['formulas'])
    with Session(engine) as db:
        evidence = db.query(OCREvidence).filter_by(page_id=page_id).one()
        assert evidence.result['text'] == original


def test_regions_are_revision_bound_and_cropped_privately(client, engine, seeded):
    from sqlalchemy.orm import Session
    from app.ocr_models import OCRPage
    from app.ocr_document import ContentDocument
    from test_ocr import upload, drain, get_batch
    from test_auth import login
    headers = login(client)
    identity = upload(client, headers, seeded).json()['batch_id']
    drain(engine)
    page_id = get_batch(client, headers, identity)['pages'][0]['page_id']
    with Session(engine) as db:
        page = db.get(OCRPage, page_id)
        page.content_document = ContentDocument(size=(200, 300)).model_dump(mode='json')
        db.commit()
    revision = get_batch(client, headers, identity)['pages'][0]['revision']
    region = {'id': 'structure', 'question_label': '2', 'slot': 'content', 'confirmed': True,
              'rect': {'left': 10, 'top': 20, 'width': 60, 'height': 70}}
    url = f'/api/ocr/pages/{page_id}/regions'
    saved = client.put(url, headers=headers, json={'revision': revision, 'regions': [region]})
    assert saved.status_code == 200
    assert client.put(url, headers=headers, json={'revision': revision, 'regions': []}).status_code == 409
    preview = client.get(url + '/structure/preview', headers=headers)
    assert preview.status_code == 200 and preview.headers['cache-control'] == 'no-store'
    import io
    with Image.open(io.BytesIO(preview.content)) as image:
        assert image.size == (60, 70)
    assert client.get(url + '/other/preview', headers=headers).status_code == 404
    assert client.get(url + '/structure/preview').status_code == 401
    region['rect']['left'] = 199
    newer = saved.json()['pages'][0]['revision']
    # Model-level coordinates are finite; page bounds are checked against saved geometry.
    rejected = client.put(url, headers=headers, json={'revision': newer, 'regions': [region]})
    assert rejected.status_code == 422


def test_grid_suggestions_preserve_cell_membership():
    from app.ocr_document import ContentDocument, TextBlock
    from app.services.ocr_layout import suggest
    doc = ContentDocument(size=(800, 600), blocks=[
        TextBlock(id='caption_D', source='D', text='D', location={'left': 600, 'top': 40, 'width': 20, 'height': 15}),
        TextBlock(id='caption_A', source='A', text='A', location={'left': 60, 'top': 70, 'width': 20, 'height': 15}),
        TextBlock(id='formula_B', source='SO', text='SO', location={'left': 450, 'top': 410, 'width': 25, 'height': 15}),
    ])
    result = suggest(FIXTURES / 'grid.png', doc.model_dump())
    picture = next(t for t in result['layouts'] if t['columns'] == 4)
    assert any(c['column'] == 3 and 'caption_D' in c['block_ids'] for c in picture['cells'])
    assert any(c['column'] == 0 and 'caption_A' in c['block_ids'] for c in picture['cells'])
    table = next(t for t in result['layouts'] if t['columns'] == 3)
    assert any(c['row'] == 2 and c['column'] == 2 and 'formula_B' in c['block_ids'] for c in table['cells'])


def test_independent_region_asset_is_private_and_immutable(client, engine, seeded):
    from sqlalchemy.orm import Session
    from app.ocr_models import OCRPage
    from app.ocr_document import ContentDocument
    from test_ocr import upload, drain, get_batch
    from test_auth import login
    headers = login(client)
    identity = upload(client, headers, seeded, purpose='question_paper').json()['batch_id']
    drain(engine)
    page_id = get_batch(client, headers, identity)['pages'][0]['page_id']
    with Session(engine) as db:
        page = db.get(OCRPage, page_id)
        page.content_document = ContentDocument(size=(200, 300), regions=[{
            'id': 'diagram', 'rect': {'left': 1, 'top': 1, 'width': 80, 'height': 90},
            'question_label': '2', 'confirmed': True}]).model_dump(mode='json')
        db.commit()
    revision = get_batch(client, headers, identity)['pages'][0]['revision']
    url = f'/api/ocr/pages/{page_id}/regions/diagram/asset'
    first = client.post(url, headers=headers, json={'revision': revision})
    assert first.status_code == 200
    assert client.post(url, headers=headers, json={'revision': revision}).json() == first.json()
    resource = '/api/question-assets/' + first.json()['asset_id']
    assert client.get(resource, headers=headers).status_code == 200
    assert client.get(resource, headers=login(client, 'colleague')).status_code == 404
    assert client.get(resource, headers=login(client, 'student')).status_code == 404
    assert client.get(resource).status_code == 401
    # Replacing the source projection does not rewrite immutable asset bytes.
    before = client.get(resource, headers=headers).content
    client.put(f'/api/ocr/pages/{page_id}/regions', headers=headers, json={'revision': revision, 'regions': []})
    assert client.get(resource, headers=headers).content == before
    from app.services.ocr_media import private_path
    path = private_path(first.json()['asset_id'] + '.png')
    path.unlink()
    assert client.get(resource, headers=headers).status_code == 404
    path.write_bytes(before)
    assert client.get(resource, headers=headers).content == before
    from app.models import TeacherClassSubject
    from sqlalchemy import delete
    with Session(engine) as db:
        db.execute(delete(TeacherClassSubject).where(TeacherClassSubject.teacher_id == seeded['teacher_id']))
        db.commit()
    assert client.get(resource, headers=headers).status_code == 404
    assert client.get(f'/api/ocr/pages/{page_id}/preview', headers=headers).status_code == 404


def test_visual_migration_preserves_legacy_rows_and_rolls_back_failure(tmp_path, monkeypatch):
    from alembic import command, op
    from sqlalchemy import inspect, text
    from sqlalchemy.orm import Session
    from app.database import make_engine
    from test_models import teaching_data
    from conftest import migration_config
    url = 'sqlite:///' + (tmp_path / 'legacy.db').as_posix()
    cfg = migration_config(url)
    command.upgrade(cfg, '0015')
    db_engine = make_engine(url)
    with Session(db_engine) as db:
        teaching_data(db)
        db.commit()
    with db_engine.connect() as connection:
        old = connection.execute(text('select question_id,content,answer from questions')).all()
    command.upgrade(cfg, '0016')
    original_create = op.create_table
    def fail(name, *args, **kwargs):
        if name == 'question_assets':
            raise RuntimeError('injected asset migration failure')
        return original_create(name, *args, **kwargs)
    monkeypatch.setattr(op, 'create_table', fail)
    with pytest.raises(RuntimeError, match='injected'):
        command.upgrade(cfg, 'head')
    assert 'visual_content' not in {c['name'] for c in inspect(db_engine).get_columns('questions')}
    with db_engine.connect() as connection:
        assert connection.scalar(text('select version_num from alembic_version')) == '0016'
    monkeypatch.setattr(op, 'create_table', original_create)
    command.upgrade(cfg, 'head')
    with db_engine.connect() as connection:
        assert connection.execute(text('select question_id,content,answer from questions')).all() == old
        assert connection.execute(text('pragma foreign_key_check')).all() == []
    command.downgrade(cfg, '0015')
    with db_engine.connect() as connection:
        assert connection.execute(text('select question_id,content,answer from questions')).all() == old
    db_engine.dispose()


def test_uncalibrated_rotation_and_single_letter_choices_are_not_guessed():
    from app.services.ocr_fidelity import derive
    location = {'left': 0, 'top': 0, 'width': 100, 'height': 20}
    doc = derive({'img_direction': 1, 'formula_result': [
        {'form_words': 'H_{2}O', 'form_location': location}]},
        [{'text': 'HO', 'location': location}, {'text': 'A.A', 'location': None}], [200, 200])
    assert doc.blocks[0].text == 'HO'
    assert doc.formulas[0].status == 'needs_review'
    assert doc.blocks[1].kind == 'text'


def test_complete_formula_keeps_its_actual_text_range():
    from app.services.ocr_fidelity import derive
    location = {'left': 0, 'top': 0, 'width': 200, 'height': 20}
    source = 'M o S _ { 2 } 中Mo的化合价为+6'
    doc = derive({'formula_result': [{'form_words': 'M o', 'form_location': location}]},
        [{'text': source, 'location': location}], [300, 100])
    formula = doc.formulas[0]
    assert formula.status == 'complete'
    assert doc.blocks[0].source == source
    assert doc.blocks[0].text[slice(*formula.text_range)] == '$Mo$'
    assert formula.text_range[0] > source.index('S')


def test_complete_provider_formula_is_formatted_before_question_extraction():
    from app.services.ocr_fidelity import derive
    location = {'left': 0, 'top': 0, 'width': 500, 'height': 25}
    formula = 'N a H C O _ { 3 } > N a _ { 2 } C O _ { 3 }'
    source = 'D.X可为碳,盐的热稳定性: ' + formula
    doc = derive({'formula_result': [{'form_words': formula, 'form_location': location}]},
                 [{'text': source, 'location': location}], [600, 100])
    assert doc.blocks[0].text == 'D.X可为碳,盐的热稳定性: $NaHCO_{3}>Na_{2}CO_{3}$'
    assert doc.blocks[0].source == source  # Wrong choices remain wrong choices.
    assert doc.formulas[0].status == 'complete'


def test_flow_label_cannot_turn_an_isolated_variable_into_a_molecule():
    from app.services.ocr_fidelity import derive
    location = {'left': 0, 'top': 0, 'width': 500, 'height': 25}
    source = '单质X )氧化物1 氧化物2'
    doc = derive({'formula_result': [{'form_words': 'X _ { 2 }', 'form_location': location}]},
                 [{'text': source, 'location': location}], [600, 100])
    assert doc.blocks[0].text == source
    assert doc.formulas[0].status == 'needs_review'


def test_complete_formula_handles_parentheses_and_does_not_duplicate_delimiters():
    from app.services.ocr_fidelity import derive
    location = {'left': 0, 'top': 0, 'width': 500, 'height': 25}
    for source in ['试剂 K _ { 3 } [ F e ( C N ) _ { 6 } ]', '试剂 $K_{3}[Fe(CN)_{6}]$']:
        doc = derive({'formula_result': [{'form_words': 'K_{3}[Fe(CN)_{6}]', 'form_location': location}]},
                     [{'text': source, 'location': location}], [600, 100])
        assert doc.blocks[0].text == '试剂 $K_{3}[Fe(CN)_{6}]$'
        assert doc.formulas[0].status == 'complete'


@pytest.mark.parametrize(('source', 'formula'), [
    ('$c(HCl)=0.1$', 'HCl'),
    ('$SO_{4}^{2-}+Ba^{2+}$', 'SO_{4}^{2-}'),
    ('$$c(HCl)=0.1$$', 'HCl'),
    (r'\(c(HCl)=0.1\)', 'HCl'),
    (r'\[SO_{4}^{2-}+Ba^{2+}\]', 'SO_{4}^{2-}'),
])
def test_formula_fragment_inside_existing_math_keeps_the_expression_intact(source, formula):
    from app.services.ocr_fidelity import derive
    location = {'left': 0, 'top': 0, 'width': 500, 'height': 25}
    doc = derive({'formula_result': [{'form_words': formula, 'form_location': location}]},
                 [{'text': source, 'location': location}], [600, 100])
    assert doc.blocks[0].text == source
    assert doc.formulas[0].status == 'needs_review'
    assert doc.formulas[0].text_range is None


@pytest.mark.parametrize('source', ['$ H _ { 2 } O $', '$$ H _ { 2 } O $$'])
def test_complete_existing_math_preserves_delimiter_type_and_no_nested_wrapping(source):
    from app.services.ocr_fidelity import derive
    location = {'left': 0, 'top': 0, 'width': 500, 'height': 25}
    doc = derive({'formula_result': [{'form_words': 'H_{2}O', 'form_location': location}]},
                 [{'text': source, 'location': location}], [600, 100])
    delimiter = '$$' if source.startswith('$$') else '$'
    assert doc.blocks[0].text == delimiter + 'H_{2}O' + delimiter
    assert doc.formulas[0].status == 'complete'
    assert doc.blocks[0].text[slice(*doc.formulas[0].text_range)] == doc.blocks[0].text


@pytest.mark.parametrize('source', ['', '中文原文', 'HCl'])
@pytest.mark.parametrize('formula', ['', ' \t\n'])
def test_empty_provider_formula_is_reviewable_without_failing_the_page(source, formula):
    from app.services.ocr_fidelity import derive
    location = {'left': 0, 'top': 0, 'width': 500, 'height': 25}
    doc = derive({'formula_result': [{'form_words': formula, 'form_location': location}]},
                 [{'text': source, 'location': location}], [600, 100])
    assert doc.blocks[0].text == source
    assert doc.formulas[0].status == 'needs_review'
    assert doc.formulas[0].text_range is None


# Reuse the isolated application's existing auth and provider-free fixtures.
from test_ocr import client
from test_auth import seeded, settings


def test_manual_graph_draft_requires_no_provider_and_invalidates_review(client, engine, seeded, monkeypatch):
    from test_ocr import upload, drain, get_batch
    from test_auth import login
    from app.services import ocr_providers
    from app.ocr_models import OCRQuestionDraft
    from sqlalchemy.orm import Session
    headers = login(client)
    identity = upload(client, headers, seeded, purpose='question_paper').json()['batch_id']
    drain(engine)
    def forbidden(*args, **kwargs):
        raise AssertionError('manual workflow must not call providers')
    monkeypatch.setattr(ocr_providers.BAIDU, 'recognize', forbidden)
    monkeypatch.setattr(ocr_providers, 'model_json', forbidden)
    page = get_batch(client, headers, identity)['pages'][0]
    region = {'id': 'manual', 'question_label': ' 2 ', 'confirmed': True,
              'rect': {'left': 10, 'top': 10, 'width': 100, 'height': 100}}
    result = client.put(f"/api/ocr/pages/{page['page_id']}/regions", headers=headers,
        json={'revision': page['revision'], 'regions': [region]})
    assert result.status_code == 200, result.text
    page = result.json()['pages'][0]
    data = {'content': '观察结构图回答问题', 'question_type': 'choice',
            'options': ['选项一', '选项二', '选项三', '选项四'], 'answer': 'A',
            'knowledge_points': ['化学式'], 'difficulty': 'medium', 'analysis': ''}
    body = {'revision': 0, 'label': '2', 'data': data, 'source_page_ids': [page['page_id']],
            'replace_visuals_from_sources': True}
    created = client.post(f'/api/ocr/batches/{identity}/drafts', headers=headers, json=body)
    assert created.status_code == 200, created.text
    draft = created.json()
    assert len(draft['data']['visual_content']['blocks']) == 1
    assert client.post(f"/api/ocr/drafts/{draft['draft_id']}/audit", headers=headers,
        json={'revision': draft['revision']}).status_code == 200
    with Session(engine) as db:
        assert db.get(OCRQuestionDraft, draft['draft_id']).audit_hash
    # Even changing only the associated rectangle invalidates the prior review.
    region['rect']['width'] = 90
    changed = client.put(f"/api/ocr/pages/{page['page_id']}/regions", headers=headers,
        json={'revision': page['revision'], 'regions': [region]})
    assert changed.status_code == 200
    with Session(engine) as db:
        current = db.get(OCRQuestionDraft, draft['draft_id'])
        assert current.audit is None and current.audit_hash is None
        assert current.revision > draft['revision']
    stale = client.patch(f"/api/ocr/drafts/{draft['draft_id']}", headers=headers,
        json={**body, 'revision': draft['revision']})
    assert stale.status_code == 409


def test_asset_creation_rollback_removes_only_uncommitted_files(client, engine, seeded, monkeypatch):
    from test_ocr import upload, drain, get_batch
    from test_auth import login
    from app.auth import load_principal
    from app.services import question_visuals as visuals, ocr_media
    from app.visual_models import QuestionAsset
    from sqlalchemy.orm import Session
    from sqlalchemy import select
    headers = login(client)
    identity = upload(client, headers, seeded, purpose='question_paper').json()['batch_id']
    drain(engine)
    page = get_batch(client, headers, identity)['pages'][0]
    result = client.put(f"/api/ocr/pages/{page['page_id']}/regions", headers=headers, json={
        'revision': page['revision'], 'regions': [{'id': 'rollback', 'question_label': '2',
        'confirmed': True, 'rect': {'left': 1, 'top': 1, 'width': 60, 'height': 60}}]})
    page = result.json()['pages'][0]
    with Session(engine) as db:
        user = load_principal(db, seeded['accounts']['teacher'])
        asset = visuals.create(db, user, page['page_id'], 'rollback', page['revision'], atomic=False)
        path = ocr_media.private_path(asset + '.png')
        assert path.exists()
        db.rollback()
        assert not path.exists()
        assert db.get(QuestionAsset, asset) is None
        # A failed extraction rolls back its savepoint but commits the error state.
        with pytest.raises(RuntimeError):
            with db.begin_nested():
                transient = visuals.create(db, user, page['page_id'], 'rollback', page['revision'], atomic=False)
                transient_path = ocr_media.private_path(transient + '.png')
                assert transient_path.exists()
                raise RuntimeError('injected savepoint failure')
        db.commit()
        assert not transient_path.exists()
        assert db.get(QuestionAsset, transient) is None
        committed = visuals.create(db, user, page['page_id'], 'rollback', page['revision'])
        assert ocr_media.private_path(committed + '.png').exists()
        assert visuals.create(db, user, page['page_id'], 'rollback', page['revision'], atomic=False) == committed
        db.rollback()
        assert ocr_media.private_path(committed + '.png').exists()
        def bad_crop(*args):
            raise ValueError('injected crop failure')
        monkeypatch.setattr(visuals, 'crop', bad_crop)
        with pytest.raises(ValueError, match='injected'):
            visuals.create(db, user, page['page_id'], 'rollback', page['revision'])
        assert len(list(db.scalars(select(QuestionAsset)))) == 1
