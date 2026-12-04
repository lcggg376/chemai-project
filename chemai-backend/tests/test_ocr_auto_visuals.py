"""Pixel-backed automatic crops stay private review evidence, never guessed diagrams."""
from copy import deepcopy
import io

from PIL import Image, ImageDraw
from sqlalchemy.orm import Session

from app.ocr_document import ContentDocument, TextBlock, Rectangle
from app.ocr_models import OCRPage
from app.services import ocr_providers as providers
from app.services.ocr_layout import suggest, visual_source_block_ids, strip_visual_source_text
from test_auth import seeded, settings, login
from test_ocr import client, drain, get_batch


def block(identity, text, x, y, width, height=20, **extra):
    return TextBlock(id=identity, source=text, text=text,
                     location=Rectangle(left=x, top=y, width=width, height=height), **extra)


def flow_page():
    image = Image.new('RGB', (600, 400), 'white')
    draw = ImageDraw.Draw(image)
    draw.text((40, 20), '7. Conversion relation', fill='black')
    draw.line((40, 83, 480, 83), fill='black', width=2)
    for x, label in [(140, 'O2'), (260, 'H2O'), (390, 'NaOH')]:
        draw.line((x-5, 78, x, 83, x-5, 88), fill='black', width=2)
        draw.text((x-20, 60), label, fill='black')
    draw.text((40, 72), 'X', fill='black')
    blocks = [block('q7', '7.能满足下列物质间直接转化关系的是', 40, 20, 360),
              block('flow', '单质X)氧化物1 氧化物2 酸(或碱)盐', 40, 70, 440)]
    for index, letter in enumerate('ABCD'):
        draw.text((40, 120+index*30), letter+'. option', fill='black')
        blocks.append(block('option_'+letter, letter+'. 普通选项文字', 40, 120+index*30, 200))
    blocks.append(block('reference', '【答案】 B', 40, 260, 100))
    return image, ContentDocument(size=image.size, blocks=blocks).model_dump(mode='json')


def test_flow_crop_preserves_real_arrow_condition_pixels_and_only_substitutes_its_ocr(tmp_path):
    image, document = flow_page()
    path = tmp_path/'flow.png'; image.save(path)
    result = suggest(path, document)
    region, = result['regions']
    assert region['question_label'] == '7' and region['slot'] == 'content'
    assert region['kind'] == 'image' and not region['confirmed']
    rect = region['rect']
    assert rect['top'] <= 60 and rect['top']+rect['height'] >= 90
    assert rect['left'] <= 40 and rect['left']+rect['width'] >= 480
    assert visual_source_block_ids(result) == {'flow'}
    cleaned = strip_visual_source_text({'content': '题干保持\n'+document['blocks'][1]['text'],
                                       'options': ['普通选项']}, result)
    assert cleaned == {'content': '题干保持', 'options': ['普通选项']}
    old = deepcopy(document); old['blocks'][1]['text'] = '单质$X_{2}$ )氧化物1 氧化物2 酸(或碱)盐'
    historic = {'content': '题干保持\n'+old['blocks'][1]['text']}
    assert strip_visual_source_text(historic, result, old)['content'] == '题干保持'
    assert strip_visual_source_text({'content': '普通题干谈论单质X和盐，不是原图OCR行'}, result)['content'].startswith('普通题干')


def test_real_grid_builds_cell_rows_and_picture_options_use_measured_columns(tmp_path):
    image = Image.new('RGB', (800, 700), 'white'); draw = ImageDraw.Draw(image)
    blocks = [block('q1', '1.图片选项', 40, 20, 200), block('q4', '4.表格试题', 40, 250, 200)]
    for xs, ys in [([40, 160, 330, 500, 740], [60, 170, 200]), ([40, 130, 400, 740], [300, 380, 450, 520, 590, 660])]:
        for x in xs:
            draw.line((x, ys[0], x, ys[-1]), fill='black', width=2)
        for y in ys:
            draw.line((xs[0], y, xs[-1], y), fill='black', width=2)
    for index, (x, letter) in enumerate(zip([50, 170, 340, 510], 'ABCD')):
        blocks.append(block('choice_'+letter, letter+'. 图片', x, 175, 50, 15))
        draw.rectangle((x+5, 90, x+35, 140), outline='black')
    table_rows = [['选项', '劳动项目', '化学知识']] + [[letter, '项目'+letter, '知识'+letter] for letter in 'ABCD']
    for row, values in enumerate(table_rows):
        for column, value in enumerate(values):
            blocks.append(block(f'cell_{row}_{column}', value, [50, 140, 410][column], [325, 400, 470, 540, 610][row], 50))
    path = tmp_path/'grids.png'; image.save(path)
    doc = ContentDocument(size=image.size, blocks=blocks).model_dump(mode='json')
    result = suggest(path, doc)
    option_images = [r for r in result['regions'] if r['question_label'] == '1']
    assert [r['slot'] for r in option_images] == list('ABCD')
    assert all(r['kind'] == 'image' and not r['confirmed'] for r in option_images)
    assert len({r['rect']['width'] for r in option_images}) > 1
    table, = [r for r in result['regions'] if r['question_label'] == '4']
    layout = next(t for t in result['layouts'] if t['columns'] == 3)
    rows = table['table']['rows']
    assert len(rows) == layout['rows'] == 5 and all(len(row) == 3 for row in rows)
    assert rows[0] == ['选项', '劳动项目', '化学知识']
    assert [row[0] for row in rows[1:]] == list('ABCD')
    # Every cell comes from an observed OCR block, never generated table text.
    texts = {b['text'] for b in result['blocks']}
    assert all(cell in texts or not cell for row in rows for cell in row)
    # A later local formula recovery can update unreviewed cell text. Teacher
    # confirmed region contents are preserved instead of overwritten.
    revised = deepcopy(result)
    next(b for b in revised['blocks'] if b['id'] == 'cell_1_2')['text'] = '$H_{2}O$'
    rebuilt = suggest(path, revised)
    assert next(r for r in rebuilt['regions'] if r['question_label'] == '4')['table']['rows'][1][2] == '$H_{2}O$'
    next(r for r in revised['regions'] if r['question_label'] == '4')['confirmed'] = True
    preserved = suggest(path, revised)
    assert next(r for r in preserved['regions'] if r['question_label'] == '4')['table']['rows'][1][2] == '知识A'
    oversized = deepcopy(doc)
    next(b for b in oversized['blocks'] if b['id'] == 'cell_1_2')['text'] = 'x' * 3001
    bounded = suggest(path, oversized)
    assert bounded['layouts'] and not any(r['question_label'] == '4' for r in bounded['regions'])


def test_no_pixels_rotation_or_user_text_override_never_create_visuals(tmp_path):
    image, document = flow_page()
    path = tmp_path/'page.png'
    Image.new('RGB', image.size, 'white').save(path)
    assert suggest(path, document)['regions'] == []
    image.save(path)
    rotated = {**document, 'direction': 1}
    assert suggest(path, rotated) == rotated
    changed = {**document, 'text_override': '教师手工修正后的内容'}
    assert suggest(path, changed)['regions'] == []
    assert suggest(path, {**document, 'size': [800, 400]})['regions'] == []


def test_existing_teacher_region_wins_over_an_overlapping_auto_candidate(tmp_path):
    image, document = flow_page()
    path = tmp_path/'flow.png'; image.save(path)
    original = suggest(path, document)['regions'][0]
    manual = {**original, 'id': 'teacher_crop', 'confirmed': True}
    result = suggest(path, {**document, 'regions': [manual]})
    assert result['regions'] == [manual]


def test_plot_axis_and_points_are_automatically_kept_from_real_ink(tmp_path):
    image = Image.new('RGB', (600, 500), 'white'); draw = ImageDraw.Draw(image)
    draw.line((60, 65, 60, 300, 310, 300), fill='black', width=2)
    draw.line((70, 260, 120, 170, 180, 90, 230, 250, 285, 210), fill='black', width=2)
    draw.text((173, 65), 'f', fill='black')
    blocks = [block('q9', '9.第一电离能与原子序数的关系如图', 40, 20, 400),
              block('point', 'f', 173, 65, 12, 15)]
    blocks += [block('option_'+letter, letter+'. 普通选项文字', 40, 340+index*30, 200)
               for index, letter in enumerate('ABCD')]
    path = tmp_path/'plot.png'; image.save(path)
    doc = ContentDocument(size=image.size, blocks=blocks).model_dump(mode='json')
    result = suggest(path, doc)
    region, = result['regions']
    assert region['id'].startswith('auto_image_') and region['question_label'] == '9'
    assert region['rect']['left'] <= 60 and region['rect']['top'] <= 65
    assert region['rect']['left']+region['rect']['width'] >= 310
    assert region['rect']['top']+region['rect']['height'] >= 300
    assert visual_source_block_ids(result) == {'point'}
    # A second question starting on the same row makes ownership ambiguous.
    doc['blocks'].append(block('parallel', '10.另一栏的题目', 400, 20, 150).model_dump(mode='json'))
    assert suggest(path, doc)['regions'] == []


def test_adjusted_flow_substitution_waits_for_teacher_confirmation(tmp_path):
    image, document = flow_page()
    path = tmp_path/'flow.png'; image.save(path)
    result = suggest(path, document)
    region = result['regions'][0]
    region['id'] = 'region_' + region['id'].removeprefix('auto_')
    assert visual_source_block_ids(result) == set()
    region['confirmed'] = True
    assert visual_source_block_ids(result) == {'flow'}


def test_auto_crops_attach_without_manual_boxing_but_public_create_and_permissions_still_guard(client, engine, seeded, monkeypatch):
    image, document = flow_page()
    output = io.BytesIO(); image.save(output, 'PNG')
    headers = login(client)
    upload = client.post('/api/ocr/batches', headers=headers,
        data={'class_id': seeded['class'], 'purpose': 'question_paper', 'request_key': 'auto-flow'},
        files=[('files', ('flow.png', output.getvalue(), 'image/png'))])
    assert upload.status_code == 201
    identity = upload.json()['batch_id']; drain(engine)
    calls = []
    def recognize(path):
        doc = suggest(path, document)
        return {'provider': 'test', 'text': '\n'.join(b['text'] for b in doc['blocks']),
                'needs_review': True, 'content_document': doc}
    def extract(_prompt, payload):
        calls.append(payload)
        assert document['blocks'][1]['text'] not in payload['text']
        assert not any(b['id'] == 'flow' for b in payload['content_document']['blocks'])
        return {'answers': [], 'questions': [{'label': '7', 'data': {
            'content': '能满足转化关系的是\n'+document['blocks'][1]['text'],
            'options': ['one', 'two', 'three', 'four']}}]}
    monkeypatch.setattr(providers.BAIDU, 'recognize', recognize)
    monkeypatch.setattr(providers, 'model_json', extract)
    before = get_batch(client, headers, identity)
    start = client.post(f'/api/ocr/batches/{identity}/recognize', headers=headers,
                       json={'revision': before['revision'], 'request_key': 'recognize'})
    assert start.status_code == 200; drain(engine)
    batch = get_batch(client, headers, identity)
    assert not calls and not batch['drafts']
    extraction = client.post(f'/api/ocr/batches/{identity}/extract', headers=headers,
                            json={'revision': batch['revision'], 'request_key': 'extract-flow'})
    assert extraction.status_code == 200, extraction.text
    drain(engine)
    batch = get_batch(client, headers, identity)
    assert len(calls) == 1 and len(batch['drafts']) == 1
    data = batch['drafts'][0]['data']
    assert data['content'] == '能满足转化关系的是'
    visual, = data['visual_content']['blocks']
    assert visual['slot'] == 'content' and '待核对' in visual['caption']
    page = batch['pages'][0]; region = page['content_document']['regions'][0]
    assert not region['confirmed']
    create_url = f"/api/ocr/pages/{page['page_id']}/regions/{region['id']}/asset"
    assert client.post(create_url, headers=headers, json={'revision': page['revision']}).status_code == 409
    image_url = '/api/question-assets/'+visual['asset_id']
    assert client.get(image_url, headers=headers).status_code == 200
    assert client.get(image_url, headers=login(client, 'teacher2')).status_code == 404
    assert client.get(image_url, headers=login(client, 'student')).status_code == 404
    # Editing a proposal cannot masquerade as fresh automatic evidence.
    region['rect']['left'] += 1
    edited = client.put(f"/api/ocr/pages/{page['page_id']}/regions", headers=headers,
                        json={'revision': page['revision'], 'regions': [region]})
    assert edited.status_code == 200
    changed = edited.json()['pages'][0]['content_document']['regions'][0]
    assert changed['id'].startswith('region_') and not changed['confirmed']
    with Session(engine) as db:
        assert db.get(OCRPage, page['page_id']).content_document['regions'][0]['id'] == changed['id']
