from PIL import Image, ImageDraw

from app.services.ocr_fidelity import apply_pdf_text, derive


def source(text, left, top, width, height):
    return {'text': text, 'location': {'left': left, 'top': top, 'width': width, 'height': height}}


def document(formula, width=360):
    line = source(formula, 100, 80, width, 70)
    raw = {'formula_result': [{'form_words': formula, 'form_location': line['location']}]}
    return derive(raw, [line], (640, 240)).model_dump(mode='json')


def test_reversible_reaction_keeps_both_independently_positioned_conditions():
    doc = document(r'2NH_{3}\rightleftharpoons N_{2}+3H_{2}')
    native = [source('① 2NH₃', 75, 109, 85, 22), source('N₂+3H₂ ②. Fe₂O₃', 295, 110, 230, 22),
              source('催化剂', 182, 101, 42, 13), source('加热、加压', 172, 132, 63, 12),
              source('相邻方程式的条件', 350, 97, 95, 13)]
    actual = apply_pdf_text(doc, native)
    latex = r'2NH_{3}\xrightleftharpoons[\text{加热、加压}]{\text{催化剂}}N_{2}+3H_{2}'
    assert actual['blocks'][0]['text'] == f'${latex}$'
    assert actual['formulas'][0]['status'] == 'recovered'
    assert actual['formulas'][0]['latex'] == latex
    assert actual['formulas'][0]['text_range'] == [0, len(latex) + 2]
    assert actual['formulas'][0]['source'] == doc['formulas'][0]['source']
    assert apply_pdf_text(actual, native) == actual


def test_recovers_annotated_equals_from_fraction_only_when_both_bars_are_visible(tmp_path):
    doc = document(r'4Fe^{2+}+O_{2}+4H_{2}O\frac{\frac{x}{y}2Fe_{2}O_{3\downarrow}+8H^{+}')
    native = [source('（2）4Fe2++O₂+4H₂O', 65, 104, 183, 21), source('高压', 252, 83, 44, 21),
              source('加热', 253, 127, 43, 21), source('2Fe₂O₃↓+8H+；', 303, 107, 152, 21)]
    assert apply_pdf_text(doc, native)['formulas'][0]['latex'] == doc['formulas'][0]['latex']
    image = Image.new('L', (640, 240), 255)
    path = tmp_path / 'preview.png'
    draw = ImageDraw.Draw(image)
    draw.line((250, 115, 301, 115), fill=0, width=2)
    image.save(path)
    assert apply_pdf_text(doc, native, preview_path=path)['formulas'][0]['latex'] == doc['formulas'][0]['latex']
    draw.line((250, 120, 301, 120), fill=0, width=2)
    image.save(path)
    actual = apply_pdf_text(doc, native, preview_path=path)
    assert actual['formulas'][0]['latex'] == (
        r'4Fe^{2+}+O_{2}+4H_{2}O\xlongequal[\text{加热}]{\text{高压}}2Fe_{2}O_{3}\downarrow{}+8H^{+}')
    draw.line((300, 115, 294, 110), fill=0, width=2)
    draw.line((251, 120, 257, 125), fill=0, width=2)
    image.save(path)
    uncertain = apply_pdf_text(doc, native, preview_path=path)
    assert uncertain['formulas'][0]['latex'] == doc['formulas'][0]['latex']
    assert uncertain['formulas'][0]['status'] == 'needs_review'


def test_native_superscript_degree_fragment_is_preserved_and_ambiguous_match_is_ignored():
    doc = document(r'Fe_{2}O_{3}+3H_{2}=2Fe+3H_{2}O')
    native = [source('Fe₂O₃+3H₂', 101, 108, 100, 22), source('700 C', 210, 92, 55, 16),
              source('o', 240, 91, 5, 7), source('2Fe+3H₂O；', 278, 109, 92, 21)]
    recovered = apply_pdf_text(doc, native)
    assert recovered['formulas'][0]['latex'] == r'Fe_{2}O_{3}+3H_{2}\xlongequal{700^{\circ}\mathrm{C}}2Fe+3H_{2}O'
    conflict = [*native, source('高压', 214, 89, 37, 16)]
    assert apply_pdf_text(doc, conflict)['formulas'][0]['latex'] == doc['formulas'][0]['latex']
