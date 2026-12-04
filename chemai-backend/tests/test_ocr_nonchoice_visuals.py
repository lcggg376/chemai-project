"""Original figure recovery in non-choice stems and their source continuations."""
from PIL import Image, ImageDraw

from app.ocr_document import ContentDocument
from app.services.ocr_layout import bind_continuation_regions, suggest, visual_source_block_ids
from test_ocr_auto_visuals import block


def plot(draw, left, top):
    draw.rectangle((left, top, left + 135, top + 100), outline='black', width=2)
    draw.line([(left, top + 87), (left + 34, top + 78), (left + 80, top + 70),
               (left + 97, top + 25), (left + 135, top + 10)], fill='black', width=2)
    draw.text((left + 124, top + 102), '7.00', fill='black')


def test_nonchoice_apparatus_and_plot_preserved_in_formal_section(tmp_path):
    image = Image.new('RGB', (560, 640), 'white')
    draw = ImageDraw.Draw(image)
    draw.line([(42, 170), (57, 249), (130, 249), (143, 170)], fill='black', width=3)
    draw.line([(58, 207), (128, 207)], fill='black', width=2)
    draw.line([(205, 157), (234, 205), (220, 239), (194, 205), (205, 157)], fill='black', width=3)
    draw.text((42, 259), 'a. sample', fill='black')
    draw.text((194, 259), 'b. sample', fill='black')
    draw.text((42, 346), 'II.', fill='black')
    plot(draw, 55, 381)
    plot(draw, 55, 520)  # An illustration after the original answer must stay out of the stem.
    blocks = [block('heading', '二、非选择题', 42, 30, 350),
              block('title', '17. 请根据实验步骤回答问题。', 42, 69, 395),
              block('first', '(1) 请选择合适的实验装置。', 42, 106, 410),
              block('label_a', 'a. 冷却结晶', 42, 258, 74, 17),
              block('label_b', 'b. 常温过滤', 194, 258, 74, 17),
              block('second', '(2) 滴定曲线如图。', 42, 319, 300),
              block('before_plot', 'Ⅱ。', 42, 343, 24, 20),
              block('axis', '7.00', 178, 480, 26, 17),
              block('answer', '【答案】略', 42, 510, 104)]
    path = tmp_path / 'nonchoice.png'
    image.save(path)
    result = suggest(path, ContentDocument(size=image.size, blocks=blocks).model_dump(mode='json'))
    apparatus, graph = result['regions']
    assert all(r['kind'] == 'image' and r['slot'] == 'content' and r['question_label'] == '17' for r in (apparatus, graph))
    assert apparatus['rect']['top'] <= 157 and apparatus['rect']['top']+apparatus['rect']['height'] >= 272
    assert 363 < graph['rect']['top'] <= 381 and graph['rect']['top']+graph['rect']['height'] < 510
    assert visual_source_block_ids(result) == {'label_a', 'label_b', 'axis'}


def test_continuation_without_main_number_uses_previous_ownership_and_stops_at_next(tmp_path):
    image = Image.new('RGB', (560, 510), 'white')
    draw = ImageDraw.Draw(image)
    draw.line([(55, 104), (75, 76), (106, 76), (128, 104), (106, 133), (75, 133), (55, 104)],
              fill='black', width=2)
    draw.line((128, 104, 168, 104), fill='black', width=2)
    draw.text((170, 97), 'COOH', fill='black')
    plot(draw, 47, 281)
    blocks = [block('prompt', '(4) 推测不同取代基的影响', 42, 33, 380),
              block('molecule', 'COOH', 170, 97, 30, 17),
              block('result', '③ 写出实验结论。', 42, 170, 340),
              block('next', '18. 另一道题的图如下。', 42, 224, 260),
              block('end', '(1) 根据上图分析', 42, 440, 290)]
    path = tmp_path / 'part2.png'
    image.save(path)
    document = ContentDocument(size=image.size, blocks=blocks).model_dump(mode='json')
    result = bind_continuation_regions(document, [{'question_label': '17',
        'block_ids': ['prompt', 'molecule', 'result']}], preview_path=path)
    region, = result['regions']
    assert region['question_label'] == '17' and region['kind'] == 'image'
    assert region['rect']['top'] <= 76 and region['rect']['top']+region['rect']['height'] < 170
    assert visual_source_block_ids(result) == {'molecule'}
