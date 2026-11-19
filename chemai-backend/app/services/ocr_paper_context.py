"""Explicit question starts own contiguous source text, including page continuations."""
from copy import deepcopy
import re

from .ocr_metadata import HEADER, QUESTION, source_sections


def compact(text):
    return re.sub(r'\s+', '', text or '')


def question_sources(section, *, metadata=True):
    pages = {}
    for line, page in (section or {}).get('lines', []):
        if not metadata and HEADER.match(line):
            break
        pages[page.page_id] = page
    return list(pages.values())


def question_context(page, pages):
    sections = source_sections(pages)
    owned = [section for (file_id, _), section in sections.items()
             if file_id == page.file_id and section['owner_page_id'] == page.page_id]
    sources, lines, indices, records = {}, {}, {}, {}
    for section in owned:
        for line, source, index in section['entries']:
            sources[source.page_id] = source
            lines.setdefault(source.page_id, []).append(line)
            indices.setdefault(source.page_id, set()).add(index)
            records.setdefault(source.page_id, []).append((index, line))
    # Existing single unnumbered-image extraction remains available. The model
    # result must still contain exactly one question before metadata can attach.
    fallback = (not owned and page.number == 0 and page.text.strip()
                and not any(QUESTION.match(line) for line in page.text.splitlines())
                and not HEADER.match(page.text.lstrip().splitlines()[0]))
    if fallback:
        sources[page.page_id], lines[page.page_id] = page, page.text.splitlines()
        indices[page.page_id] = set(range(len(page.text.splitlines())))
        records[page.page_id] = list(enumerate(page.text.splitlines()))
    return {'sections': sections, 'owned': owned, 'labels': [s['label'] for s in owned],
            'sources': list(sources.values()), 'lines': lines, 'indices': indices,
            'records': records,
            'ambiguous_labels': [s['label'] for s in owned if s['ambiguous']]}


def block_line_indices(document, page):
    """Match whole block spans, including provider blocks with embedded newlines."""
    raw = [(index, compact(line)) for index, line in enumerate(page.text.splitlines()) if line.strip()]
    result, used = {}, set()
    for block in (document or {}).get('blocks', []):
        wanted = [compact(line) for line in block.get('text', '').splitlines() if line.strip()]
        if not wanted:
            continue
        for start in range(len(raw) - len(wanted) + 1):
            span = raw[start:start + len(wanted)]
            positions = {index for index, _ in span}
            if not positions & used and [text for _, text in span] == wanted:
                result[block['id']] = positions
                used.update(positions)
                break
    return result


def matching_block_ids(document, lines, *, page=None, indices=None):
    if page is not None and indices is not None:
        return {ident for ident, positions in block_line_indices(document, page).items() if positions <= indices}
    originals = {compact(line) for line in lines if line.strip()}
    return {b['id'] for b in (document or {}).get('blocks', [])
            if compact(b.get('text')) in originals}


def continuation_contexts(page, sections):
    """Only pre-reference blocks proved to continue an earlier explicit start."""
    document = page.content_document or {}
    if document.get('text_override') is not None:
        return []
    contexts = []
    for (file_id, label), section in sections.items():
        if file_id != page.file_id or section['ambiguous'] or section['owner_page_id'] == page.page_id:
            continue
        lines, indices = [], set()
        for line, source, index in section['entries']:
            if HEADER.match(line):
                break
            if source.page_id == page.page_id:
                lines.append(line)
                indices.add(index)
        ids = matching_block_ids(document, lines, page=page, indices=indices)
        if ids:
            contexts.append({'question_label': label, 'block_ids': sorted(ids)})
    return contexts


def scoped_document(page, lines, labels, sections, indices=None):
    """Keep actual source coordinates; never copy a continuation into another page."""
    from .ocr_layout import bind_continuation_regions
    document = bind_continuation_regions(page.content_document or {}, continuation_contexts(page, sections))
    if not document or document.get('text_override') is not None:
        return document
    document = deepcopy(document)
    ids = matching_block_ids(document, lines, page=page, indices=indices)
    document['blocks'] = [b for b in document.get('blocks', []) if b['id'] in ids]
    document['formulas'] = [f for f in document.get('formulas', []) if f.get('line_id') in ids]
    document['regions'] = [r for r in document.get('regions', []) if r.get('question_label') in labels]
    document['layouts'] = [layout for layout in document.get('layouts', [])
                           if (blocks := [block_id for cell in layout.get('cells', [])
                                         for block_id in cell.get('block_ids', [])]) and set(blocks) <= ids]
    return document


def table_option_references(page, document, sections):
    """Expose explicit A.A references only for a uniquely bound A-D row table."""
    from .ocr_layout import automatic_region
    regions = [r for r in document.get('regions', [])
               if r.get('kind') == 'table' and r.get('slot') == 'content' and r.get('table')
               and (r.get('confirmed') or automatic_region(r))]
    spans = block_line_indices(page.content_document or {}, page)
    blocks, found = document.get('blocks', []), []
    for region in regions:
        label = region['question_label']
        if len([r for r in regions if r['question_label'] == label]) != 1:
            continue
        rows = region['table']['rows']
        choices = [row for row in rows if row and compact(row[0]) in 'ABCD' and len(compact(row[0])) == 1]
        if ([compact(row[0]) for row in choices] != list('ABCD')
                or any(not any(cell.strip() for cell in row[1:]) for row in choices)):
            continue
        section = sections.get((page.file_id, label))
        if not section or section['ambiguous']:
            continue
        body_indices = set()
        for line, source, index in section['entries']:
            if HEADER.match(line):
                break
            if source.page_id == page.page_id:
                body_indices.add(index)
        groups = []
        for start in range(len(blocks) - 3):
            group = blocks[start:start + 4]
            if all(b.get('kind') == 'answer_control'
                   and re.fullmatch(letter + r'[.．、\s]+' + letter, b['text'].strip())
                   and spans.get(b['id']) and spans[b['id']] <= body_indices
                   and b.get('location') and b['location']['top'] >= region['rect']['top'] + region['rect']['height']
                   for letter, b in zip('ABCD', group)):
                groups.append(group)
        if len(groups) == 1:
            found.append({'label': label, 'options': list('ABCD'), 'source_page_id': page.page_id,
                          'source_block_ids': [b['id'] for b in groups[0]], 'table_region_id': region['id']})
    return found


def extraction_input(page, pages):
    from .ocr_layout import visual_source_block_ids
    context = question_context(page, pages)
    source_inputs, pieces, references = [], [], []
    for source in context['sources']:
        lines = context['lines'][source.page_id]
        document = scoped_document(source, lines, context['labels'], context['sections'], context['indices'][source.page_id])
        text = '\n'.join(lines)
        if document and document.get('text_override') is None:
            references.extend(table_option_references(source, document, context['sections']))
            image_ids = visual_source_block_ids(document)
            omitted_ids = image_ids | {b['id'] for b in document.get('blocks', []) if b['kind'] == 'answer_control'}
            omitted_lines = {index for ident, positions in block_line_indices(source.content_document or {}, source).items()
                             if ident in omitted_ids for index in positions}
            # A block crossing a question boundary cannot be included wholesale,
            # but its explicitly owned text lines must not disappear either.
            text = '\n'.join(line for index, line in context['records'][source.page_id] if index not in omitted_lines)
            document = {**document,
                        'blocks': [b for b in document.get('blocks', []) if b['id'] not in image_ids],
                        'formulas': [f for f in document.get('formulas', []) if f.get('line_id') not in image_ids]}
            if image_ids:
                text += '\n部分图示原文由原页裁图保留。只提取其余题干和选项，不推测或重写图中的符号、箭头和条件。'
        pieces.append(text)
        source_inputs.append({'page_id': source.page_id, 'number': source.number,
                              'revision': source.revision, 'text': text, 'content_document': document})
    return {'text': '\n\n'.join(pieces),
            'content_document': next((s['content_document'] for s in source_inputs if s['page_id'] == page.page_id), None),
            'source_pages': source_inputs if len(source_inputs) > 1 else [], 'owned_labels': context['labels'],
            'table_option_references': references}
