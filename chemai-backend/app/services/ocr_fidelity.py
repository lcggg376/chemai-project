"""Evidence-only text and formula reconciliation."""
from difflib import SequenceMatcher
import re
from unicodedata import normalize

from pydantic import ValidationError

from ..ocr_document import ContentDocument, FormulaCandidate, PDFTextCheck, Rectangle, TextBlock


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


_PDF_PUNCTUATION = str.maketrans('，；：．（）', ',;:.()')
_ROMAN_NUMERAL = re.compile(r'[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩⅪⅫ]+')
_SUB_DIGITS = '₀₁₂₃₄₅₆₇₈₉'
_BASE_DIGITS = '0123456789'
_SUBSCRIPTS = str.maketrans(_SUB_DIGITS, _BASE_DIGITS)
_TO_SUBSCRIPTS = str.maketrans(_BASE_DIGITS, _SUB_DIGITS)
_TEX_SUBSCRIPTS = re.compile(r'_\{([0-9]{1,4})\}')


def _comparison_text(value):
    characters, ranges = [], []
    start = 0
    while start < len(value):
        if subscript := _TEX_SUBSCRIPTS.match(value, start):
            characters.extend(subscript[1].translate(_TO_SUBSCRIPTS))
            ranges.extend([(start, subscript.end())] * len(subscript[1]))
            start = subscript.end()
        else:
            if not value[start].isspace() and value[start] != '$':
                characters.append(value[start])
                ranges.append((start, start+1))
            start += 1
    return ''.join(characters).translate(_PDF_PUNCTUATION), ranges


def _supported_pdf_change(before, after, native, offset):
    if re.fullmatch(r'[IVX]{1,4}', before) and _ROMAN_NUMERAL.fullmatch(after):
        expected = normalize('NFKC', after)
        return before == expected or set(before+expected) == {'I'} and abs(len(before)-len(expected)) == 1
    # Require a native subscript on an element symbol. An unrelated digit
    # or a disagreement about a subscript already present needs teacher review.
    return (bool(re.fullmatch(r'[₀-₉]{1,4}', after))
            and before in ('', after.translate(_SUBSCRIPTS))
            and bool(re.search(r'[A-Z][a-z]?$', native[:offset])))


def _pdf_changes(block, native, formulas):
    original, ranges = _comparison_text(block.text)
    if not 4 <= len(original) <= 512 or len(native) < 4:
        return None
    if original == native:
        return []
    matching = SequenceMatcher(None, original, native, autojunk=False)
    if matching.ratio() < .55:
        return None  # An unrelated text-layer fragment is not a disagreement.
    if matching.ratio() < .8:
        return False
    changes = []
    for kind, start, stop, begin, end in matching.get_opcodes():
        if kind == 'equal':
            continue
        if not _supported_pdf_change(original[start:stop], native[begin:end], native, begin):
            return False
        left = ranges[start][0] if start < len(ranges) else len(block.text)
        right = ranges[stop - 1][1] if start < stop else left
        if any(left < f.text_range[1] and right > f.text_range[0] for f in formulas):
            return False
        changes.append((left, right, native[begin:end]))
    return changes


def _aligned_pdf_region(native_region, ocr_region):
    return coverage(native_region, ocr_region) >= .65 and coverage(ocr_region, native_region) >= .55


_ANSWER_LINE = re.compile(r'[_＿](?:[ \t]*[_＿])*')
_ANSWER_ALIGNMENT_TOKEN = re.compile(_ANSWER_LINE.pattern + r'|[^$\s]')


def _blank_alignment(text):
    """Return comparable glyphs, their original positions, and blank boundaries."""
    glyphs, locations, blanks = [], [], []
    for token in _ANSWER_ALIGNMENT_TOKEN.finditer(text):
        value = token[0]
        if value[0] in '_＿':
            blanks.append((len(glyphs), value.count('_') + value.count('＿')))
            continue
        normalized = normalize('NFKC', value).translate(_PDF_PUNCTUATION)
        glyphs.extend(normalized)
        locations.extend([token.span()] * len(normalized))
    return ''.join(glyphs), locations, blanks


def _shared_prefix_length(first, second):
    return next((index for index, (a, b) in enumerate(zip(first, second)) if a != b), min(len(first), len(second)))


def _answer_line_offset(reference, boundary, current):
    # Demand matching text beside the blank. An equal best match is ambiguous.
    before, after = reference[max(0, boundary - 8):boundary][::-1], reference[boundary:boundary + 8]
    scores = []
    for index in range(len(current) + 1):
        left = _shared_prefix_length(before, current[max(0, index - 8):index][::-1])
        right = _shared_prefix_length(after, current[index:index + 8])
        if (before and not left) or (after and not right) or left + right < min(4, len(reference)):
            continue
        scores.append((left + right, index))
    scores.sort(reverse=True)
    if scores and (len(scores) == 1 or scores[0][0] > scores[1][0]):
        return scores[0][1]
    return None


def _answer_line_changes(text, glyphs, locations, reference, blanks):
    math = list(_math_spans(text))
    for boundary, width in blanks:
        index = _answer_line_offset(reference, boundary, glyphs)
        if index is None or not 3 <= width <= 48:
            continue
        left = locations[index - 1][1] if index else 0
        right = locations[index][0] if index < len(locations) else len(text)
        known = _ANSWER_LINE.search(text, left, right)
        if known:
            left, right = known.span()
        else:
            # Place a blank before the opening delimiter of an adjoining unit.
            right = next((start for start, body, _, _, _, _ in math if left <= start < body == right), right)
            left = right
        if left > right or any(start < right and left < end for start, _, _, end, _, _ in math):
            continue
        replacement = '_' * width
        if text[left:right] != replacement:
            yield left, right, replacement


def _restore_answer_lines(doc, native, formulas_by_line):
    sources = {}
    for text, rect in native:
        if rect is None or not re.search(r'[_＿](?:[ \t]*[_＿]){2}', text):
            continue
        glyphs, _, blanks = _blank_alignment(text)
        matches = [block for block in doc.blocks if block.kind == 'text' and block.location is not None
                   and coverage(rect, block.location) >= .65]
        if glyphs and len(matches) == 1:
            sources.setdefault(matches[0].id, []).append((glyphs, blanks, rect))
    for block in doc.blocks:
        if block.id not in sources:
            continue
        glyphs, locations, _ = _blank_alignment(block.text)
        proposals = {}
        for reference, blanks, rect in sources[block.id]:
            same_width = min(rect.width, block.location.width) >= .8 * max(rect.width, block.location.width)
            if len(reference) < 4 and (reference != glyphs or not same_width):
                continue
            for left, right, value in _answer_line_changes(block.text, glyphs, locations, reference, blanks):
                proposals.setdefault((left, right), set()).add(value)
        changes = [(left, right, next(iter(values))) for (left, right), values in proposals.items() if len(values) == 1]
        for left, right, value in sorted(changes, reverse=True):
            block.text = block.text[:left] + value + block.text[right:]
        for formula in formulas_by_line.get(block.id, []):
            start, end = formula.text_range
            displacement = sum(len(value) - (right - left) for left, right, value in changes if right <= start)
            formula.text_range = start + displacement, end + displacement


def apply_pdf_text(document, native_lines, *, preview_path=None):
    """Correct only supported glyph changes with unique text and pixel alignment."""
    doc = ContentDocument.model_validate(document)
    if doc.direction not in (None, 0) or doc.text_override is not None or not native_lines:
        return document
    native = [(line.get('styled_text', line['text']), rectangle(line['location'], doc.size)) for line in native_lines]
    formulas_by_line = {}
    for formula in doc.formulas:
        if formula.text_range is not None:
            formulas_by_line.setdefault(formula.line_id, []).append(formula)
    _restore_answer_lines(doc, native, formulas_by_line)
    from .ocr_reaction_conditions import restore_reaction_conditions
    restore_reaction_conditions(doc, native, formulas_by_line, preview_path)
    checked_blocks = {check.block_id for check in doc.pdf_text_checks}
    for block in doc.blocks:
        if len(doc.pdf_text_checks) >= 400:
            break
        if block.location is None or block.id in checked_blocks:
            continue
        aligned = [(text, rect) for text, rect in native if rect is not None
                   and _aligned_pdf_region(rect, block.location)]
        formulas = formulas_by_line.get(block.id, [])
        candidates = [(raw, rect, _pdf_changes(block, _comparison_text(raw)[0], formulas))
                      for raw, rect in aligned]
        candidates = [(raw, rect, changes) for raw, rect, changes in candidates if changes is not None]
        if not candidates:
            continue
        raw, rect, changes = candidates[0]
        if len(candidates) > 1:
            if all(change == [] for _, _, change in candidates):
                continue
            raw, rect, _ = next(candidate for candidate in candidates if candidate[2] != [])
            changes = False
        if changes == []:
            continue
        if changes and any(other is not block and other.location and _aligned_pdf_region(rect, other.location)
                           for other in doc.blocks):
            changes = False
        if changes:
            for start, end, value in reversed(changes):
                block.text = block.text[:start] + value + block.text[end:]
            for formula in formulas:
                start, end = formula.text_range
                displacement = sum(len(value) - (right - left) for left, right, value in changes if right <= start)
                formula.text_range = start + displacement, end + displacement
        doc.pdf_text_checks.append(PDFTextCheck(block_id=block.id, native_text=raw, location=rect,
                                  status='adopted' if changes else 'needs_review'))
    if sum(len(block.text) for block in doc.blocks) > 60000:
        return document
    return doc.model_dump(mode='json')


def reconcile_pdf_ocr(result, native_lines, preview_path):
    """Record the native layer alongside vendor evidence, without changing raw."""
    if not native_lines or not result.get('content_document'):
        return result
    document = apply_pdf_text(result['content_document'], native_lines, preview_path=preview_path)
    if document.get('pdf_text_checks'):
        from .ocr_layout import suggest
        document = suggest(preview_path, document)
    return {**result, 'native_pdf_lines': native_lines, 'content_document': document,
            'text': '\n'.join(block['text'] for block in document['blocks']),
            'needs_review': result.get('needs_review', False) or any(
                check['status'] == 'needs_review' for check in document.get('pdf_text_checks', []))}


def restore_pdf_option_text(options, documents):
    """Retain verified glyphs if extraction copied the corresponding raw choice."""
    choices = {letter: set() for letter in 'ABCD'}
    option = re.compile(r'\s*([A-D])[.．、)]\s*(.+)')
    for document in documents:
        adopted = {check['block_id'] for check in document.get('pdf_text_checks', []) if check['status'] == 'adopted'}
        for block in document.get('blocks', []):
            if block['id'] not in adopted:
                continue
            before = option.fullmatch(block['source'])
            after = option.fullmatch(block['text'])
            if before and after and before[1] == after[1]:
                choices[before[1]].add((_comparison_text(before[2])[0], after[2]))
    result = list(options)
    for index, letter in enumerate('ABCD'):
        if len(choices[letter]) == 1:
            ((original, verified),) = choices[letter]
            if _comparison_text(result[index])[0] == original:
                result[index] = verified
    return result
