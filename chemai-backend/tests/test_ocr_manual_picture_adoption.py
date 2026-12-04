"""Teacher-confirmed picture adoption preserves source review and scopes repeated numbers."""
import pytest
from sqlalchemy.orm import Session

from app.ocr_document import ContentDocument
from app.ocr_models import OCRPage
from app.services import ocr_providers as providers
from test_auth import login, seeded, settings
from test_ocr import client
from test_ocr_auto_visuals import block
from test_ocr_import_reliability import CHOICES, extract_fixture, import_draft, request_extraction, upload_parts


def save_regions(client, headers, page, regions):
    response = client.put(f"/api/ocr/pages/{page['page_id']}/regions", headers=headers,
                          json={'revision': page['revision'], 'regions': regions})
    assert response.status_code == 200, response.text
    return response.json()


def region(ident, top, slot='content'):
    return {'id': ident, 'question_label': '1', 'confirmed': True, 'slot': slot,
            'rect': {'left': 4, 'top': top, 'width': 25, 'height': 25}}


def edit_draft(client, headers, draft, *, use_pictures=False):
    return client.patch(f"/api/ocr/drafts/{draft['draft_id']}", headers=headers, json={
        'revision': draft['revision'], 'label': draft['label'], 'data': draft['data'],
        'source_page_ids': [source['page_id'] for source in draft['sources']],
        'replace_visuals_from_sources': use_pictures})


@pytest.mark.parametrize('alter_source', [False, True], ids=['region_edits_only', 'source_text_changed'])
def test_adopt_confirmed_picture_rebases_only_region_revisions(client, engine, seeded, monkeypatch, alter_source):
    headers = login(client)
    model_calls = []

    def model(prompt, payload):
        model_calls.append(payload)
        return extract_fixture(prompt, payload)

    monkeypatch.setattr(providers, 'model_json', model)
    batch = request_extraction(client, headers, engine,
        upload_parts(client, headers, seeded, engine, ['1. 水的化学式是什么？' + CHOICES]))
    page, = batch['pages']
    if alter_source:
        edited = client.patch(f"/api/ocr/pages/{page['page_id']}", headers=headers, json={
            'revision': page['revision'], 'text': page['text'].replace('水的化学式', '水的分子式')})
        assert edited.status_code == 200, edited.text
        page, = edited.json()['pages']
    batch = save_regions(client, headers, page, [region('picture', 20)])
    batch = save_regions(client, headers, batch['pages'][0], [region('picture', 30)])
    draft, = batch['drafts']
    draft['data']['analysis'] = '教师已核对。'
    edited = edit_draft(client, headers, draft)
    assert edited.status_code == 200, edited.text
    draft = edited.json()
    adopted = edit_draft(client, headers, draft, use_pictures=True)
    assert adopted.status_code == 200, adopted.text
    draft = adopted.json()
    assert draft['data']['analysis'] == '教师已核对。'
    assert len(draft['data']['visual_content']['blocks']) == 1
    if alter_source:
        result = client.post(f"/api/ocr/drafts/{draft['draft_id']}/audit", headers=headers,
                             json={'revision': draft['revision']})
        assert result.status_code == 409, result.text
    else:
        assert draft['sources'][0]['revision'] == batch['pages'][0]['revision']
        result = import_draft(client, headers, batch, draft, seeded['bank'])
        assert result['saved'] == 1, result
    assert len(model_calls) == 1


@pytest.mark.parametrize('with_coordinates', [False, True], ids=['cannot_locate', 'scoped_by_coordinates'])
def test_adopt_confirmed_pictures_for_reused_printed_number(client, engine, seeded, monkeypatch, with_coordinates):
    headers = login(client)
    monkeypatch.setattr(providers, 'model_json', extract_fixture)
    first, second = '1. 请选择水的化学式', '1. 请选择用于蒸发的仪器'
    text = f'一、选择题\n{first}{CHOICES}\n二、实验题\n{second}{CHOICES}'
    batch = upload_parts(client, headers, seeded, engine, [text])
    if with_coordinates:
        with Session(engine) as db:
            page = db.get(OCRPage, batch['pages'][0]['page_id'])
            page.content_document = ContentDocument(size=tuple(page.geometry['size']), blocks=[
                block('first', first, 4, 20, 100, 12), block('second', second, 4, 150, 100, 12)
            ]).model_dump(mode='json')
            db.commit()
    batch = request_extraction(client, headers, engine, batch)
    assert [draft['label'] for draft in batch['drafts']] == ['1', '1']
    batch = save_regions(client, headers, batch['pages'][0], [region('first_crop', 45, 'A'), region('second_crop', 170, 'B')])
    for draft, slot in zip(batch['drafts'], ('A', 'B')):
        result = edit_draft(client, headers, draft, use_pictures=True)
        if not with_coordinates:
            assert result.status_code == 409, result.text
            continue
        assert result.status_code == 200, result.text
        assets = result.json()['data']['visual_content']['blocks']
        assert [asset['slot'] for asset in assets] == [slot]
