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
    if not flat:
        return []
    # Locate exact provider formula text before trying lossy OCR variants.
    # A compact index maps back to actual characters, never estimated pixels.
    indices = [i for i, char in enumerate(source) if not char.isspace()]
    joined = ''.join(source[i] for i in indices)
    exact = []
    for match in re.finditer(re.escape(flat), joined):
        before = joined[match.start() - 1:match.start()] if match.start() else ''
        after = joined[match.end():match.end() + 1]
        if before and re.fullmatch(r'[A-Za-z0-9_^{\\]', before):
            continue
        if after and re.fullmatch(r'[A-Za-z0-9_^}\\]', after):
            continue
        exact.append((indices[match.start()], indices[match.end() - 1] + 1))
    if exact:
        return exact
    bare = re.sub(r'[_^]\{[^{}]*\}', '', flat)
    # An isolated variable is not evidence of a missing subscript. In reaction
    # diagrams OCR can merge X with the O2 label above the following arrow.
    if re.fullmatch(r'[A-Za-z]', bare) and bare != flat:
        return []
    variants = {flat, bare, re.sub(r'[_^]\{([^{}]*)\}', r'\1', flat)}
    if bare.startswith('1'):
        variants.add('l' + bare[1:])
    matches = []
    for token in re.finditer(r'[A-Za-z0-9\\_{}^+\-=.<>\[\]() \t]+', source):
        text = token.group().strip()
        if compact(text) in variants:
            start = token.start() + len(token.group()) - len(token.group().lstrip())
            matches.append((start, start + len(text)))
    # Complete provider LaTeX may contain punctuation outside token grammar.
    if compact(source).strip('$') == flat:
        return [(0, len(source))]
    return matches


def _math_spans(source):
    """Locate existing delimited expressions without interpreting their TeX."""
    index = 0
    while index < len(source):
        if source.startswith(('\\(', '\\['), index):
            opening = source[index:index + 2]
            closing = '\\)' if opening == '\\(' else '\\]'
        elif source[index] == '\\':
            index += 2  # Escaped dollar signs are ordinary text.
            continue
        elif source[index] == '$':
            opening = closing = '$$' if source.startswith('$$', index) else '$'
        else:
            index += 1
            continue
        body_start = index + len(opening)
        end = source.find(closing, body_start)
        while end >= 0:
            preceding = len(source[:end]) - len(source[:end].rstrip('\\'))
            if preceding % 2 == 0:
                break
            end = source.find(closing, end + len(closing))
        if end < 0:
            index = body_start
            continue
        yield index, body_start, end, end + len(closing), opening, closing
        index = end + len(closing)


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
        enclosing = next((span for span in _math_spans(block.source)
                          if span[1] <= start and end <= span[2]), None)
        if enclosing and (enclosing[4] not in ('$', '$$')
                          or compact(block.source[enclosing[1]:enclosing[2]]) != latex):
            # A provider may identify just HCl inside $c(HCl)=0.1$.
            # Preserve the whole existing expression, including its delimiters;
            # flagging the fragment also prevents readers wrapping it again.
            candidate.reason = '公式位于已有数学表达式内，保留完整原文待核对'
            continue
        candidate.status = 'complete' if compact(block.source[start:end]).strip('$') == latex else 'recovered'
        candidate.reason = ''
        if enclosing:
            start, end = enclosing[0], enclosing[3]
            replacement = enclosing[4] + candidate.latex + enclosing[5]
        else:
            replacement = '$' + candidate.latex + '$'
        plans.append((block, start, end, candidate, replacement))
    # Competing formula detections must never silently overwrite one another.
    for block in blocks:
        changes = [p for p in plans if p[0] is block]
        for _, start, end, candidate, replacement in sorted(changes, key=lambda p: p[1], reverse=True):
            if any(other is not candidate and max(start, a) < min(end, b)
                   for _, a, b, other, _ in changes):
                candidate.status, candidate.reason = 'needs_review', '同一文字范围对应多个公式'
                continue
            block.text = block.text[:start] + replacement + block.text[end:]
        applied = [(a, b, other, replacement) for _, a, b, other, replacement in changes
                   if other.status in ('complete', 'recovered')]
        for start, end, candidate, replacement in applied:
            offset = sum(len(value) - (b - a) for a, b, _, value in applied if b <= start)
            candidate.text_range = (start + offset, start + offset + len(replacement))
    return ContentDocument(size=tuple(size), direction=raw.get('img_direction'), blocks=blocks, formulas=candidates)
