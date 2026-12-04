"""Deterministic PDF evidence and figure classifications without vendor I/O."""
from copy import deepcopy
from types import SimpleNamespace

from PIL import Image, ImageDraw

from app.ocr_document import ContentDocument
from app.services import ocr_providers as providers
from app.services.ocr_fidelity import apply_pdf_text, reconcile_pdf_ocr, restore_pdf_option_text
from app.services.ocr_layout import suggest
from app.services.ocr_media import native_pdf_text, preview
from app.services.ocr_metadata import source_sections
from app.services.ocr_paper_context import scoped_document
from test_auth import login, seeded, settings
from test_ocr import client, drain, get_batch
from test_ocr_auto_visuals import block


def make_writable_text_pdf(path):
    contents = (b'BT /F1 16 Tf 10 110 Td (A. The formula is H) Tj /F1 10 Tf -4 Ts (2) Tj '
                b'/F1 16 Tf 0 Ts (O here.) Tj ET')
    objects = [b'<< /Type /Catalog /Pages 2 0 R >>',
               b'<< /Type /Pages /Kids [3 0 R] /Count 1 >>',
               b'<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 150] '
               b'/Resources << /Font << /F1 4 0 R >> >> /Contents 5 0 R >>',
               b'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>',
               b'<< /Length ' + str(len(contents)).encode() + b' >>\nstream\n' + contents + b'\nendstream']
    data = bytearray(b'%PDF-1.4\n')
    offsets = []
    for ident, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data.extend(f'{ident} 0 obj\n'.encode() + obj + b'\nendobj\n')
    xref = len(data)
    data.extend(b'xref\n0 6\n0000000000 65535 f \n')
    for offset in offsets:
        data.extend(f'{offset:010d} 00000 n \n'.encode())
    data.extend(f'trailer << /Root 1 0 R /Size 6 >>\nstartxref\n{xref}\n%%EOF\n'.encode())
    path.write_bytes(data)


def test_native_pdf_uses_measured_subscript_without_rewriting_ocr_or_original(tmp_path):
    pdf, picture = tmp_path/'text.pdf', tmp_path/'render.jpg'
    make_writable_text_pdf(pdf)
    original = pdf.read_bytes()
    geometry = preview(pdf, 'application/pdf', 0, picture)
    native, = native_pdf_text(pdf, 0, geometry['size'])
    assert native['text'] == 'A. The formula is H2O here.'
    assert native['styled_text'] == 'A. The formula is H₂O here.'
    rect = native['location']
    doc = ContentDocument(size=geometry['size'], blocks=[
        block('line', 'A. The formula is HO here.', rect['left'], rect['top'], rect['width'], rect['height'])])
    provider = {'raw': {'words_result': [{'words': doc.blocks[0].source}]},
                'text': doc.blocks[0].text, 'content_document': doc.model_dump(mode='json')}
    before = deepcopy(provider)
    original_picture = picture.read_bytes()
    checked = reconcile_pdf_ocr(provider, [native], picture)
    assert checked['text'] == native['styled_text']
    assert checked['content_document']['pdf_text_checks'] == [{
        'block_id': 'line', 'native_text': native['styled_text'],
        'location': native['location'], 'status': 'adopted'}]
    assert checked['raw'] == provider['raw'] and provider == before
    assert pdf.read_bytes() == original and picture.read_bytes() == original_picture


def test_native_text_checks_roman_number_and_keeps_ambiguous_source_for_review():
    doc = ContentDocument(size=(600, 400), blocks=[
        block('a', 'A.充电时I为阳极', 20, 50, 220),
        block('b', 'B.充电时I为阳极', 20, 100, 220),
        block('c', 'C.铁离子为$Fe^{3+}$。', 20, 150, 220)])
    native = [{'text': b.text.replace('时I', '时Ⅱ'), 'location': b.location.model_dump()}
              for b in doc.blocks[:2]]
    native.append({'text': 'B.充电时Ⅲ为阳极', 'location': doc.blocks[1].location.model_dump()})
    native.append({'text': 'C.铁离子为$Fe^{2+}$。', 'location': doc.blocks[2].location.model_dump()})
    result = apply_pdf_text(doc.model_dump(mode='json'), native)
    assert [b['text'] for b in result['blocks']] == ['A.充电时Ⅱ为阳极', doc.blocks[1].text, doc.blocks[2].text]
    assert [check['status'] for check in result['pdf_text_checks']] == ['adopted', 'needs_review', 'needs_review']
    assert apply_pdf_text(result, native) == result
    assert result['blocks'][0]['source'] == 'A.充电时I为阳极'
    raw_options = ['充电时I为阳极', '充电时I为阳极', '铁离子为$Fe^{3+}$。', '其他选择']
    assert restore_pdf_option_text(raw_options, [result]) == ['充电时Ⅱ为阳极', *raw_options[1:]]
    unrelated_options = ['放电时I为阳极', *raw_options[1:]]
    assert restore_pdf_option_text(unrelated_options, [result]) == unrelated_options
    # Matching words alone cannot tie a correction to the right region.
    displaced = [{**native[0], 'location': {**native[0]['location'], 'top': 330}}]
    assert not apply_pdf_text(doc.model_dump(mode='json'), displaced)['pdf_text_checks']


def test_scan_without_native_text_falls_back_to_same_ocr_result(tmp_path):
    pdf, picture = tmp_path/'scan.pdf', tmp_path/'render.jpg'
    Image.new('RGB', (300, 400), 'white').save(pdf)
    geometry = preview(pdf, 'application/pdf', 0, picture)
    result = {'raw': {'words_result': []},
              'content_document': ContentDocument(size=geometry['size']).model_dump(mode='json')}
    assert native_pdf_text(pdf, 0, geometry['size']) == []
    assert reconcile_pdf_ocr(result, [], picture) is result


def test_paper_worker_keeps_native_and_original_evidence_access_controlled(client, engine, seeded, tmp_path, monkeypatch):
    pdf, picture = tmp_path/'text.pdf', tmp_path/'render.jpg'
    make_writable_text_pdf(pdf)
    size = preview(pdf, 'application/pdf', 0, picture)['size']
    native, = native_pdf_text(pdf, 0, size)
    raw = {'img_direction': 0, 'results': [], 'words_result': [
        {'words': 'A. The formula is HO here.', 'location': native['location']}]}

    def unused_model(*_args, **_kwargs):
        raise AssertionError('Recognition cannot call the extraction model.')

    monkeypatch.setattr(providers, 'model_json', unused_model)
    monkeypatch.setattr(providers.BAIDU, 'recognize', lambda _: providers.BaiduOCR.normalize(raw, size))
    headers = login(client)
    uploaded = client.post('/api/ocr/batches', headers=headers,
        data={'class_id': seeded['class'], 'purpose': 'question_paper', 'request_key': 'native-evidence'},
        files=[('files', ('synthetic.pdf', pdf.read_bytes(), 'application/pdf'))])
    assert uploaded.status_code == 201, uploaded.text
    batch_id = uploaded.json()['batch_id']
    drain(engine)
    batch = get_batch(client, headers, batch_id)
    started = client.post(f'/api/ocr/batches/{batch_id}/recognize', headers=headers,
        json={'revision': batch['revision'], 'request_key': 'native-evidence-recognize'})
    assert started.status_code == 200, started.text
    drain(engine)
    page, = get_batch(client, headers, batch_id)['pages']
    assert page['text'] == native['styled_text']
    assert page['content_document']['pdf_text_checks'][0]['status'] == 'adopted'
    url = f"/api/ocr/pages/{page['page_id']}/evidence"
    evidence, = client.get(url, headers=headers).json()['items']
    assert evidence['result']['raw'] == raw
    assert evidence['result']['native_pdf_lines'] == [native]
    assert client.get(url, headers=login(client, 'teacher2')).status_code == 404


def test_two_by_two_picture_choices_and_ambiguous_image_group(tmp_path):
    image = Image.new('RGB', (600, 500), 'white')
    draw = ImageDraw.Draw(image)
    xs, ys = (35, 210, 540), (80, 185, 215, 320, 355)
    for x in xs:
        draw.line((x, ys[0], x, ys[-1]), fill='black', width=2)
    for y in ys:
        draw.line((xs[0], y, xs[-1], y), fill='black', width=2)
    blocks = [block('stem', '6. 下列实验装置判断正确的是', 35, 25, 400)]
    for index, label in enumerate('ABCD'):
        x, y = xs[index % 2], ys[index // 2 * 2]
        draw.line((x+30, y+20, x+40, y+63, x+70, y+63, x+80, y+20), fill='black', width=3)
        blocks.append(block(label, label+'. apparatus', x+10, y+111, 90, 16))
    path = tmp_path/'picture-grid.png'
    image.save(path)
    doc = ContentDocument(size=image.size, blocks=blocks).model_dump(mode='json')
    regions = suggest(path, doc)['regions']
    assert [(r['slot'], r['kind']) for r in regions] == [(label, 'image') for label in 'ABCD']
    assert regions[0]['rect']['width'] < regions[1]['rect']['width']
    ambiguous = deepcopy(doc)
    ambiguous['blocks'][3]['text'] = 'A. duplicate label'
    region, = suggest(path, ambiguous)['regions']
    assert region['slot'] == 'content' and region['kind'] == 'image' and not region['confirmed']
    assert region['rect']['width'] >= xs[-1] - xs[0]


def test_bordered_battery_keeps_wire_and_outside_labels_alongside_data_table(tmp_path):
    image = Image.new('RGB', (650, 560), 'white')
    draw = ImageDraw.Draw(image)
    draw.rectangle((50, 60, 550, 165), outline='black', width=2)
    draw.line((50, 111, 550, 111), fill='black', width=2)
    draw.line((300, 60, 300, 165), fill='black', width=2)
    draw.rectangle((100, 280, 435, 397), outline='black', width=2)
    draw.line((260, 280, 260, 396), fill='black', width=11)
    draw.line((125, 378, 125, 237, 200, 237), fill='black', width=10)
    draw.line((410, 378, 410, 237, 334, 237), fill='black', width=10)
    draw.line((72, 300, 130, 330), fill='black', width=2)
    draw.text((52, 294), 'I', fill='black')
    draw.line((410, 324, 495, 305), fill='black', width=2)
    draw.text((493, 295), 'II', fill='black')
    blocks = [block('q13', '13. 文字数据表格', 50, 22, 300), block('q14', '14. 下列示意图有两个电极', 50, 195, 310)]
    for row, y in enumerate((70, 123)):
        for column, x in enumerate((75, 325)):
            blocks.append(block(f'{row}:{column}', f'文字{row}:{column}', x, y, 120))
    blocks.extend([block('electrode1', 'I', 50, 291, 12), block('electrode2', 'II', 488, 291, 18),
                   block('membrane', '离子交换膜', 271, 300, 90),
                   block('option', 'A. 电极Ⅱ', 50, 420, 120)])
    blocks.sort(key=lambda b: (b.location.top, b.location.left))
    path = tmp_path/'table-and-battery.png'
    image.save(path)
    doc = ContentDocument(size=image.size, blocks=blocks).model_dump(mode='json')
    actual = suggest(path, doc)
    by_label = {r['question_label']: r for r in actual['regions']}
    assert by_label['13']['table']['rows'] == [['文字0:0', '文字0:1'], ['文字1:0', '文字1:1']]
    battery = by_label['14']
    assert battery['kind'] == 'image' and battery['slot'] == 'content'
    rect = battery['rect']
    assert rect['top'] <= 232 and rect['left'] <= 52
    assert rect['left']+rect['width'] >= 500 and rect['top']+rect['height'] >= 397


def test_restarted_question_number_on_same_page_keeps_each_visual_in_its_section():
    text = ['一、选择题', '1. 第一部分问题', 'A. 图形选项', '二、实验题', '1. 第二部分问题', '测量实验量']
    blocks = [block(f'line_{index}', line, 40, 30+index*60, 250) for index, line in enumerate(text)]
    doc = ContentDocument(size=(600, 500), blocks=blocks).model_dump(mode='json')
    doc['regions'] = [{'id': ident, 'question_label': '1', 'kind': 'image', 'slot': 'content', 'confirmed': True,
                       'rect': {'left': 310, 'width': 200, 'top': top, 'height': 50}}
                      for ident, top in (('first', 140), ('second', 285), ('ambiguous', 245))]
    page = SimpleNamespace(page_id=10, file_id=2, number=0, revision=0, text='\n'.join(text),
                           content_document=doc)
    sections = source_sections([page])
    assert len(sections) == 2
    for ident, section in zip(('first', 'second'), sections.values()):
        lines = [entry[0] for entry in section['entries']]
        indices = {entry[2] for entry in section['entries']}
        projected = scoped_document(page, lines, ['1'], sections, indices)
        assert [region['id'] for region in projected['regions']] == [ident]
