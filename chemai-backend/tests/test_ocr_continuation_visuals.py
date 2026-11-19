"""A continuation binds only already-measured evidence in its own page space."""
from copy import deepcopy

from PIL import Image, ImageDraw

from app.ocr_document import ContentDocument, TextBlock, Rectangle
from app.services.ocr_layout import suggest, bind_continuation_regions


def continuation_table(tmp_path):
    image = Image.new('RGB', (900, 650), 'white')
    draw = ImageDraw.Draw(image)
    xs, ys = [40, 100, 550, 850], [40, 100, 160, 220, 280, 370]
    for x in xs:
        draw.line((x, ys[0], x, ys[-1]), fill='black', width=2)
    for y in ys:
        draw.line((xs[0], y, xs[-1], y), fill='black', width=2)
    values = [['', '结构', '性质']] + [[letter, '结构'+letter, '性质'+letter] for letter in 'ABCD']
    values[1][1] = '$SO_{3}$的VSEPR模型为平面三角形'
    values[3][1] = '乙烯和乙炔均含有 键'  # Missing OCR symbol stays missing; original pixels are retained.
    blocks = []
    for row, cells in enumerate(values):
        for column, text in enumerate(cells):
            if not text:
                continue
            blocks.append(TextBlock(id=f'cell_{row}_{column}', source=text, text=text,
                location=Rectangle(left=xs[column]+8, top=ys[row]+12, width=100 if column else 20, height=20)))
    blocks.append(TextBlock(id='reference', source='【答案】A', text='【答案】A',
        location=Rectangle(left=40, top=420, width=100, height=20)))
    path = tmp_path/'continuation.png'
    image.save(path)
    document = ContentDocument(evidence_id=11, size=image.size, blocks=blocks).model_dump(mode='json')
    document = suggest(path, document)
    assert len(document['layouts']) == 1 and document['regions'] == []
    return document, [block.id for block in blocks if block.id != 'reference']


def test_continuation_keeps_one_complete_table_in_its_original_page_coordinates(tmp_path):
    document, ids = continuation_table(tmp_path)
    original = deepcopy(document)
    result = bind_continuation_regions(document, [{'question_label': '13', 'block_ids': ids}])
    region, = result['regions']
    assert region['question_label'] == '13' and region['slot'] == 'content'
    assert region['kind'] == 'table' and not region['confirmed']
    assert region['id'].startswith('auto_table_')
    assert result['size'] == original['size'] and result['evidence_id'] == 11
    assert result['blocks'] == original['blocks'] and result['layouts'] == original['layouts']
    table = original['layouts'][0]['rect']
    assert region['rect'] == {'left': table['left']-3, 'top': table['top']-3,
        'width': table['width']+6, 'height': table['height']+6}
    assert region['rect']['top'] + region['rect']['height'] < 420
    rows = region['table']['rows']
    assert len(rows) == 5 and all(len(row) == 3 for row in rows)
    assert [row[0] for row in rows[1:]] == list('ABCD')
    assert rows[1][1] == '$SO_{3}$的VSEPR模型为平面三角形'
    assert rows[3][1] == '乙烯和乙炔均含有 键'
    assert document == original


def test_missing_partial_or_ambiguous_context_cannot_bind_a_table(tmp_path):
    document, ids = continuation_table(tmp_path)
    for contexts in [[], [{'question_label': '', 'block_ids': ids}],
                     [{'question_label': '13', 'block_ids': ids[:-1]}],
                     [{'question_label': '13', 'block_ids': ['another_page_block']}],
                     [{'question_label': '13', 'block_ids': ids}, {'question_label': '14', 'block_ids': ids}]]:
        assert bind_continuation_regions(document, contexts)['regions'] == []
    context = [{'question_label': '13', 'block_ids': ids}]
    assert bind_continuation_regions({**document, 'layouts': []}, context)['regions'] == []
    assert bind_continuation_regions({**document, 'direction': 1}, context)['regions'] == []
    assert bind_continuation_regions({**document, 'text_override': '教师修改'}, context)['regions'] == []


def test_reference_cells_are_not_repackaged_as_a_question_table(tmp_path):
    document, ids = continuation_table(tmp_path)
    altered = deepcopy(document)
    target = next(block for block in altered['blocks'] if block['id'] == ids[-1])
    target['text'] = '【解析】答案说明'
    assert bind_continuation_regions(altered, [{'question_label': '13', 'block_ids': ids}])['regions'] == []


def test_rebinding_is_idempotent_and_preserves_existing_teacher_regions(tmp_path):
    document, ids = continuation_table(tmp_path)
    context = [{'question_label': '13', 'block_ids': ids}]
    result = bind_continuation_regions(document, context)
    assert bind_continuation_regions(result, context) == result
    edited = deepcopy(result)
    edited['regions'][0].update(id='teacher_table', question_label='other', confirmed=True)
    assert bind_continuation_regions(edited, context) == edited
    confirmed = deepcopy(result)
    confirmed['regions'][0]['confirmed'] = True
    next(block for block in confirmed['blocks'] if block['id'] == 'cell_1_1')['text'] = '新识别文字'
    assert bind_continuation_regions(confirmed, context)['regions'] == confirmed['regions']
