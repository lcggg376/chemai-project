"""Evidence-only formula reconciliation. Ambiguous matches remain candidates."""
import re

from pydantic import ValidationError

from ..ocr_document import ContentDocument, FormulaCandidate, Rectangle, TextBlock


def rectangle(value, size):
    try:
        rect = Rectangle.model_validate(value)
        return rect if rect.fits(size) else None
    except (ValidationError, TypeError):
        return None


def compact(value):
    return re.sub(r'\s+', '', value)


def display_latex(value):
    # A TeX control word needs a boundary before the following element symbol.
    bounded = re.sub(r'\\(rightleftharpoons|rightarrow|leftarrow|leftrightarrow|downarrow|uparrow)(?![A-Za-z])',
                     r'\\\1{}', value)
    return compact(bounded)


def coverage(inner, outer):
    width = max(0, min(inner.left + inner.width, outer.left + outer.width) - max(inner.left, outer.left))
    height = max(0, min(inner.top + inner.height, outer.top + outer.height) - max(inner.top, outer.top))
    return width * height / (inner.width * inner.height)


def _anchors(source, latex):
    # Match complete formula tokens or their subscript/charge-stripped forms.
    # Never estimate character offsets from image width or invent chemistry.
    flat = compact(latex)
    bare = re.sub(r'[_^]\{[^{}]*\}', '', flat)
    variants = {flat, bare, re.sub(r'[_^]\{([^{}]*)\}', r'\1', flat)}
    if bare.startswith('1'):
        variants.add('l' + bare[1:])
    matches = []
    for token in re.finditer(r'[A-Za-z0-9\\_{}^+\-=.\[\] \t]+', source):
        text = token.group().strip()
        if compact(text) in variants:
            start = token.start() + len(token.group()) - len(token.group().lstrip())
            matches.append((start, start + len(text)))
    # Complete provider LaTeX may contain punctuation outside token grammar.
    if compact(source).strip('$') == flat:
        return [(0, len(source))]
    return matches


def derive(raw, lines, size):
    blocks = [TextBlock(id=f'line_{i}', source=line['text'], text=line['text'],
                        location=rectangle(line.get('location'), size),
                        kind='text')
              for i, line in enumerate(lines)]
    section_start = 0
    for index, block in enumerate(blocks):
        if re.match(r'^\s*\d+[.、]', block.source):
            section_start = index
        group = blocks[index:index + 4]
        if len(group) != 4 or any(not re.fullmatch(letter + r'[.\s]+' + letter, b.source.strip())
                                  for letter, b in zip('ABCD', group)):
            continue
        preceding = {m.group(1) for b in blocks[section_start:index]
                     if (m := re.match(r'^\s*([A-D])(?:[.、].+|\s*)$', b.source))}
        if preceding == set('ABCD'):
            for control in group:
                control.kind = 'answer_control'
    raw_formulas = raw.get('formula_result', [])
    if not isinstance(raw_formulas, list) or len(raw_formulas) > 2000:
        raise ValueError('公式结果超限或格式错误')
    candidates = []
    plans = []
    for i, value in enumerate(raw_formulas):
        if not isinstance(value, dict) or not isinstance(value.get('form_words'), str):
            raise ValueError('公式结果格式错误')
        source = value['form_words']
        rect = rectangle(value.get('form_location'), size)
        latex = compact(source)
        candidate = FormulaCandidate(id=f'formula_{i}', source=source, latex=display_latex(source),
                                     location=rect, status='needs_review', reason='无法唯一对应原文区域')
        candidates.append(candidate)
        if raw.get('img_direction') not in (None, 0):
            candidate.reason = '页面方向未校准，请对照原图人工选择公式'
            continue
        nearby = [b for b in blocks if rect and b.location and coverage(rect, b.location) >= .7]
        if len(nearby) != 1:
            continue
        block = nearby[0]
        candidate.line_id = block.id
        matches = _anchors(block.source, latex)
        if len(matches) != 1:
            continue
        start, end = matches[0]
        if compact(block.source[start:end]).strip('$') == latex:
            candidate.status, candidate.reason = 'complete', ''
            candidate.text_range = (start, end)
        else:
            plans.append((block, start, end, candidate))
    # Competing formula detections must never silently overwrite one another.
    for block in blocks:
        changes = [p for p in plans if p[0] is block]
        for _, start, end, candidate in sorted(changes, key=lambda p: p[1], reverse=True):
            if any(other is not candidate and max(start, a) < min(end, b)
                   for _, a, b, other in changes):
                candidate.reason = '同一文字范围对应多个公式'
                continue
            block.text = block.text[:start] + '$' + candidate.latex + '$' + block.text[end:]
            candidate.status, candidate.reason = 'recovered', ''
        for candidate in candidates:
            if candidate.line_id != block.id or candidate.text_range is None:
                continue
            start, end = candidate.text_range
            applied = [(a, b, other) for _, a, b, other in changes if other.status == 'recovered']
            if any(max(start, a) < min(end, b) for a, b, _ in applied):
                candidate.status, candidate.reason, candidate.text_range = 'needs_review', '公式文字范围重叠', None
                continue
            offset = sum(len(other.latex) + 2 - (b - a) for a, b, other in applied if b <= start)
            candidate.text_range = (start + offset, end + offset)
    return ContentDocument(size=tuple(size), direction=raw.get('img_direction'), blocks=blocks, formulas=candidates)
