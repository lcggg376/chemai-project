"""A real continuation-table copy is removed only as a complete exact block."""
from copy import deepcopy

import pytest

from app.services.ocr_layout import strip_visual_source_text


@pytest.fixture
def table_question():
    # Batch 9 question 13: saved OCR cell text, including its two line wraps
    # and missing symbol before 键. Neither is reconstructed by this cleanup.
    rows = [
        ['', '结构', '性质'],
        ['A', '$SO_{3}$的VSEPR模型为平面三角形', '$SO_{3}$具有氧化性'],
        ['B', '钾和钠的原子结构不同,电子跃迁时能量变化不同', '钾和钠的焰色不同'],
        ['C', '乙烯和乙炔分子均含有 键', '两者均可发生加聚反应'],
        ['D', '石墨层中未参与杂化的p轨道中的电子,可在整个碳原子平面中运\n动',
         '石墨具有类似金属的导电\n性'],
    ]
    region = {'id': 'auto_table_source_13', 'kind': 'table', 'slot': 'content',
              'question_label': '13', 'confirmed': False, 'table': {'rows': rows},
              'rect': {'left': 194, 'top': 161, 'width': 681, 'height': 302}}
    document = {'evidence_id': 11, 'size': [1191, 1684], 'regions': [region], 'blocks': []}
    copied = '\n'.join(cell for row in rows for cell in row if cell)
    data = {'content': '由结构不能推测出对应性质的是\n'+copied,
            'options': ['；'.join(row[1:]) for row in rows[1:]],
            'answer': 'A', 'analysis': '原文解析保持', 'knowledge_points': ['分子结构'],
            'visual_content': {'blocks': [{'asset_id': 'saved-page13-crop', 'slot': 'content',
                                          'kind': 'table', 'table': {'rows': deepcopy(rows)}}]}}
    return data, document, copied


def test_exact_real_table_copy_is_removed_without_changing_the_table_or_options(table_question):
    data, document, copied = table_question
    original, source = deepcopy(data), deepcopy(document)
    result = strip_visual_source_text(data, document)
    assert result == {**original, 'content': '由结构不能推测出对应性质的是'}
    assert data == original and document == source
    assert strip_visual_source_text(result, document) == result
    # A genuine separate stem line identical to one cell must remain.
    data['content'] = '结构\n'+data['content']+'\n根据表中信息判断。'
    assert strip_visual_source_text(data, document)['content'] == '结构\n由结构不能推测出对应性质的是\n根据表中信息判断。'


@pytest.mark.parametrize('change', ['partial', 'altered', 'reordered', 'interrupted', 'joined', 'formula'])
def test_inexact_or_noncontiguous_table_text_is_not_deleted(table_question, change):
    data, document, copied = table_question
    if change == 'partial':
        copied = copied.replace('钾和钠的焰色不同\n', '')
    elif change == 'altered':
        copied = copied.replace('具有氧化性', '具有还原性')
    elif change == 'reordered':
        copied = copied.replace('结构\n性质', '性质\n结构')
    elif change == 'interrupted':
        copied = copied.replace('\nB\n', '\n这里是独立题干说明。\nB\n')
    elif change == 'joined':
        copied = copied.replace('平面中运\n动', '平面中运动')
    elif change == 'formula':
        copied = copied.replace('$SO_{3}$', 'SO3')
    data['content'] = '由结构不能推测出对应性质的是\n'+copied
    assert strip_visual_source_text(data, document) == data


@pytest.mark.parametrize('change', ['no_binding', 'option_slot', 'unconfirmed_manual', 'no_label'])
def test_only_attached_content_tables_can_replace_their_text(table_question, change):
    data, document, _ = table_question
    region = document['regions'][0]
    if change == 'no_binding':
        document['layouts'] = [{'rows': 5, 'columns': 3}]
        document['regions'] = []
    elif change == 'option_slot':
        region['slot'] = 'A'
    elif change == 'unconfirmed_manual':
        region['id'] = 'teacher_region'
    elif change == 'no_label':
        region['question_label'] = ''
    assert strip_visual_source_text(data, document) == data


def test_all_whole_copies_are_removed_but_an_empty_stem_is_never_created(table_question):
    data, document, copied = table_question
    data['content'] += '\n'+copied
    assert strip_visual_source_text(data, document)['content'] == '由结构不能推测出对应性质的是'
    data['content'] = copied
    assert strip_visual_source_text(data, document) == data
    data['content'] = ' \n'+copied+'\n '
    assert strip_visual_source_text(data, document) == data
