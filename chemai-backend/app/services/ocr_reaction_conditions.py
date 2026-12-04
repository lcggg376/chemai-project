"""Recover printed reaction conditions from located PDF glyphs and original pixels."""
import re
from itertools import groupby
from unicodedata import normalize

from PIL import Image


_RELATION = re.compile(r'\\(?:rightleftharpoons|rightarrow|leftarrow)(?:\{\})*|=')
_DIRECTION = re.compile(r'\\(downarrow|uparrow)(?:\{\})?')
_SIDE = re.compile(r'(?:[A-Za-z\d+\-()[\].·]|_\{\d+\}|\^\{[\d+\-]+\}|\\(?:downarrow|uparrow)(?:\{\})?)+')
_CONDITION = re.compile(r'[\u3400-\u9fffA-Za-z\d°℃、，,·/\.\-]{1,16}')
_CONDITION_COMMAND = {'=': r'\xlongequal', 'rightarrow': r'\xrightarrow',
                      'leftarrow': r'\xleftarrow', 'rightleftharpoons': r'\xrightleftharpoons'}


def _operands(latex):
    if len(latex) > 384:
        return None
    # A recognised precipitation or gas symbol can be incorrectly swallowed by
    # the preceding subscript; the independent right operand must confirm it.
    latex = re.sub(r'_\{(\d+)(\\(?:downarrow|uparrow)(?:\{\})?)\}', r'_{\1}\2', latex)
    if relation := _RELATION.search(latex):
        left, right = latex[:relation.start()], latex[relation.end():]
        operator = relation[0].strip('\\{}')
    elif r'\frac' in latex:
        left, rest = latex.split(r'\frac', 1)
        right = next((rest[i:] for i in range(1, len(rest))
                      if rest[i - 1] == '}' and re.match(r'\d*[A-Z]', rest[i:]) and _SIDE.fullmatch(rest[i:])), '')
        operator = 'unread'
    else:
        return None
    if not all(_SIDE.fullmatch(side) and re.search(r'[A-Z]', side) for side in (left, right)):
        return None
    if not any(mark in left + right for mark in ('+', '_', '^')):
        return None
    return left, operator, right


def _flat_side(latex):
    value = re.sub(r'[_^]\{([\d+\-]+)\}', r'\1', latex)
    return _DIRECTION.sub(lambda match: '↓' if match[1] == 'downarrow' else '↑', value)


def _center(rect):
    return rect.top + rect.height / 2


def _source_gap(location, left, right, native):
    near = [(text, rect) for text, rect in native
            if rect and rect.left < location.left + location.width and rect.left + rect.width > location.left
            and location.top <= _center(rect) <= location.top + location.height]
    lhs, rhs = _flat_side(left), _flat_side(right)
    gaps = []
    for text, a in near:
        if not text.endswith(lhs):
            continue
        for text, b in near:
            if not text.startswith(rhs):
                continue
            start, end = a.left + a.width, b.left
            height = max(a.height, b.height)
            if 5 <= end - start <= 9 * height and abs(_center(a) - _center(b)) <= .4 * height:
                gaps.append((start, end, (_center(a) + _center(b)) / 2, height))
    return gaps[0] if len(gaps) == 1 else None


def _condition(side):
    if not side:
        return ''
    # Some fonts put the Celsius degree in a separate, raised native text run.
    main = [(text, rect) for text, rect in side if text not in ('o', '°', 'º')]
    if len(main) != 1:
        return None
    text, rect = main[0]
    notation = re.fullmatch(r'(\d+(?:\.\d+)?)(°?)C', normalize('NFKC', text))
    if notation:
        temperature, degree = notation.groups()
        marker = [r for t, r in side if t in ('o', '°', 'º') and r.height <= rect.height * .6
                  and rect.left + rect.width * .35 <= r.left <= rect.left + rect.width * .85
                  and r.top < rect.top + rect.height * .28]
        if (degree and len(side) == 1) or (not degree and len(side) == 2 and len(marker) == 1):
            return temperature + r'^{\circ}\mathrm{C}'
        return None
    return r'\text{' + text + '}' if len(side) == 1 and _CONDITION.fullmatch(text) else None


def _conditions(native, gap):
    start, end, baseline, height = gap
    above, below = [], []
    for text, rect in native:
        if rect is None or not start <= rect.left + rect.width / 2 <= end:
            continue
        if rect.left + rect.width <= start or rect.left >= end or abs(_center(rect) - baseline) > 1.65 * height:
            continue
        text = re.sub(r'\s+', '', text)
        if rect.top + rect.height <= baseline - 1:
            above.append((text, rect))
        elif rect.top >= baseline + 1:
            below.append((text, rect))
    return _condition(above), _condition(below)


def _double_bar(image, gap):
    start, end, baseline, height = gap
    left, right = max(0, round(start) + 2), min(image.width, round(end) - 2)
    top = max(0, round(baseline - .53 * height))
    bottom = min(image.height, round(baseline + .35 * height))
    if right - left < 12 or bottom <= top:
        return False
    crop = image.crop((left, top, right, bottom))
    ink = [[x for x in range(crop.width) if crop.getpixel((x, row)) < 180] for row in range(crop.height)]
    rows = [row for row, values in enumerate(ink) if len(values) >= .65 * crop.width]
    strokes = [[row for _, row in group] for _, group in groupby(enumerate(rows), lambda entry: entry[1] - entry[0])]
    if (len(strokes) != 2 or any(len(stroke) > height * .25 for stroke in strokes)
            or not 1 < strokes[1][0] - strokes[0][-1] <= max(3, height * .4)):
        return False
    # A pair of arrow shafts is not an equals sign. Clean ends adjacent to
    # each stroke rule out the diagonal heads of drawn reversible arrows.
    for stroke in strokes:
        first, last = ink[stroke[0]][0], ink[stroke[0]][-1]
        adjacent = [row for row in (stroke[0] - 1, stroke[-1] + 1) if 0 <= row < len(ink)]
        if any(sum(abs(x - first) <= 4 or abs(x - last) <= 4 for x in ink[row]) > 1 for row in adjacent):
            return False
    return True


def restore_reaction_conditions(doc, native, formulas_by_line, preview_path=None):
    image = None
    normalized_native = [(re.sub(r'\s+', '', normalize('NFKC', text)), rect) for text, rect in native]
    for block in doc.blocks:
        plans = []
        for formula in formulas_by_line.get(block.id, []):
            equation = _operands(formula.latex) if formula.location else None
            if equation is None:
                continue
            left, operator, right = equation
            gap = _source_gap(formula.location, left, right, normalized_native)
            if gap is None:
                continue
            above, below = _conditions(native, gap)
            if above is None or below is None or not (above or below):
                continue
            if operator == 'unread':
                if image is None and preview_path:
                    try:
                        with Image.open(preview_path) as preview:
                            image = preview.convert('L') if preview.size == doc.size else False
                    except OSError:
                        image = False
                if not image or not _double_bar(image, gap):
                    formula.status, formula.reason = 'needs_review', '无法从原页确认反应符号及条件，请对照原图核对'
                    continue
                operator = '='
            start, end = formula.text_range
            original = block.text[start:end]
            # The projection may have shifted offsets, but must still cover
            # exactly this original delimited expression.
            if original not in (f'${formula.latex}$', f'$${formula.latex}$$'):
                continue
            annotated = _CONDITION_COMMAND[operator] + (f'[{below}]' if below else '') + f'{{{above}}}'
            latex = left + annotated + right
            delimiter = '$$' if original.startswith('$$') else '$'
            plans.append((start, end, f'{delimiter}{latex}{delimiter}', formula, latex))
        for start, end, replacement, formula, latex in sorted(plans, key=lambda plan: plan[0], reverse=True):
            block.text = block.text[:start] + replacement + block.text[end:]
            formula.latex, formula.status, formula.reason = latex, 'recovered', ''
        for formula in formulas_by_line.get(block.id, []):
            start, end = formula.text_range
            change = next((len(value) - (b - a) for a, b, value, target, _ in plans if target is formula), 0)
            displacement = sum(len(value) - (b - a) for a, b, value, _, _ in plans if b <= start)
            formula.text_range = start + displacement, end + change + displacement
