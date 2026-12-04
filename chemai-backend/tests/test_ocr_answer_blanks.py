from app.services.ocr_fidelity import apply_pdf_text, derive
from app.services.ocr_media import _append_pdf_line


def location(left=100, top=100, width=250, height=30):
    return {'left': left, 'top': top, 'width': width, 'height': height}


def native(text, **bounds):
    return {'text': text, 'location': location(**bounds)}


def test_recovers_omitted_answer_lines_only_at_matching_native_text_positions():
    source = [native('系颜色 。'), native('加热溶解、 (填操作编号)。', top=150),
              native('。', top=200, width=86, height=19), native('操作 。', top=250)]
    doc = derive({}, source, (700, 600)).model_dump(mode='json')
    restored = apply_pdf_text(doc, [native('系颜色_______。'), native('加热溶解、_______(填操作编号)。', top=150),
        native('_______。', top=207, width=81, height=8), native('操作_______。', top=400)])
    assert [block['text'].replace(' ', '') for block in restored['blocks']] == [
        '系颜色_______。', '加热溶解、_______(填操作编号)。', '_______。', '操作。']
    assert restored['blocks'][0]['source'] == '系颜色 。'


def test_recovers_native_blank_before_recovered_math_without_editing_formula():
    source = [native('①co=mol/L 。')]
    raw = {'formula_result': [{'form_words': 'mol/L', 'form_location': location(left=260, width=70)}]}
    doc = derive(raw, source, (700, 600)).model_dump(mode='json')
    restored = apply_pdf_text(doc, [native('c = _______mol / L 。', left=128, width=220)])
    assert restored['blocks'][0]['text'] == '①co=_______$mol/L$ 。'
    start, stop = restored['formulas'][0]['text_range']
    assert restored['blocks'][0]['text'][start:stop] == '$mol/L$'


def test_repeated_context_and_teacher_source_stay_unchanged():
    source = [native('颜色 。与颜色 。', width=500), native('填___。', top=150)]
    doc = derive({}, source, (700, 600)).model_dump(mode='json')
    evidence = [native('颜色_______。', left=200, width=180)]
    assert apply_pdf_text(doc, evidence)['blocks'] == doc['blocks']
    assert apply_pdf_text(doc, []) == doc
    overridden = {**doc, 'text_override': '教师修改'}
    assert apply_pdf_text(overridden, [native('颜色_______。与颜色。', width=500)]) == overridden


def test_native_text_keeps_zero_height_underscores_and_restores_multiple_blanks():
    line = '化学方程式为_______和_______。'
    glyphs = [(char, (100 + index * 10, 100, 110 + index * 10, 125) if char != '_' else None)
              for index, char in enumerate(line)]
    evidence = []
    _append_pdf_line(evidence, glyphs)
    doc = derive({}, [native('化学方程式为 和 _。')], (700, 600)).model_dump(mode='json')
    assert apply_pdf_text(doc, evidence)['blocks'][0]['text'].replace(' ', '') == line

    _append_pdf_line(evidence, [('甲', None), ('_', None), ('乙', (110, 100, 120, 125))])
    assert len(evidence) == 1
