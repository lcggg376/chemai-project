"""Explicit question starts own contiguous source text, including page continuations."""
from copy import deepcopy
from difflib import SequenceMatcher
import re
from collections import Counter

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import load_only

from ..ocr_models import OCRFile, OCRImportReceipt, OCRPage, OCRQuestionDraft
from .ocr_common import audit, batch_guard, digest, transaction, version
from .ocr_metadata import HEADER, QUESTION, NOTICE, SECTION, logical_papers, section_for_page, source_sections


def paper_source(db, batch, *, text_only=False):
    from .ocr_pipeline import current_recognition_jobs
    query = select(OCRPage).where(OCRPage.batch_id == batch.batch_id)
    if text_only:
        query = query.options(load_only(OCRPage.page_id, OCRPage.file_id, OCRPage.number, OCRPage.preview_key,
            OCRPage.provider, OCRPage.revision, OCRPage.text))
    papers = logical_papers(list(db.scalars(query)), batch.paper_groups)
    pages = [page for paper in papers for page in paper]
    unavailable = current_recognition_jobs(db, batch, pages=pages)
    if text_only:
        singleton_ids = [paper[0].page_id for paper in papers if len(paper) == 1
                         and paper[0].page_id not in unavailable and paper[0].text.strip()]
        if singleton_ids:
            # The unnumbered single-page fallback consults the preceding extraction.
            db.scalars(select(OCRPage).options(load_only(OCRPage.page_id, OCRPage.extracted))
                       .where(OCRPage.page_id.in_(singleton_ids))).all()
    return pages, source_sections(pages, batch.paper_groups, unavailable), unavailable


def section_fingerprint(section, *, revisions=None):
    if revisions is None:
        revisions = {page.page_id: page.revision for _, page in section['lines']}
    return digest([section['owner_page_id'], section['start'], section['label'],
                   list(revisions.items()), section['end'], section['missing_page_id'],
                   section['ambiguous']])


def boundary_revisions(sections, pages_by_id):
    return {str(section['end'][0]): pages_by_id[section['end'][0]].revision for section in sections if section['end']}


def draft_start_pages(draft):
    return {source['page_id'] for source in draft.sources
            if source.get('origin') not in ('extracted_metadata', 'extracted_continuation')}


def draft_section(draft, sections):
    starts = draft_start_pages(draft)
    matches = [section for section in sections.values()
               if section['label'] == draft.label and section['owner_page_id'] in starts]
    if len(matches) > 1:
        matches = [section for section in matches if section['scope'] == draft.paper_scope]
    return matches[0] if len(matches) == 1 else None


def obsolete_subquestion_draft(draft, sections, pages_by_id, published_ids):
    """Retain history, but keep proved subquestions out of the review list."""
    if (draft.draft_id in published_ids or 'teacher' in draft.field_origins.values()
            or draft_section(draft, sections) is not None
            or not any(source.get('origin') == 'extracted' for source in draft.sources)):
        return False
    marker = re.compile(r'^\s*[（(]\s*' + re.escape(draft.label) + r'\s*[)）]')
    starts = draft_start_pages(draft)
    if any(section['label'] != draft.label and page.page_id in starts and marker.match(line)
           for section in sections.values() if not section['ambiguous']
           for line, page in section['lines']):
        return True
    for page_id in starts:
        page = pages_by_id.get(page_id)
        if page is None:
            continue
        visible = [line.strip() for line in page.text.splitlines() if line.strip()]
        if visible and re.match(r'^[②-⑳]', visible[0]):
            for line in visible[1:]:
                if SECTION.match(line) or QUESTION.match(line) and not line.startswith(('(', '（')):
                    break
                if marker.match(line):
                    return True
    return False


def completed_signatures(drafts, published_ids, sections):
    completed = set()
    for draft in drafts:
        if draft.source_fingerprint:
            completed.add(draft.source_fingerprint)
        if draft.draft_id not in published_ids:
            continue
        section = draft_section(draft, sections)
        if section and (draft.paper_scope is None
                        or draft.paper_scope.partition(':')[2] == section['scope'].partition(':')[2]):
            completed.add(section_fingerprint(section))
    return completed


def change_file_groups(db, user, batch_id, data):
    with transaction(db):
        batch = batch_guard(db, user, batch_id, True)
        if batch.purpose != 'question_paper':
            raise HTTPException(409, '请选择试卷导入用途')
        version(batch, data.revision)
        ids = [file_id for group in data.groups for file_id in group]
        known = set(db.scalars(select(OCRFile.file_id).where(OCRFile.batch_id == batch_id)))
        if any(file_id not in known for file_id in ids):
            raise HTTPException(404, '文件不属于当前试卷批次')
        if len(set(ids)) != len(ids):
            raise HTTPException(422, '每个文件只能归入一个连续分组')
        if data.groups == (batch.paper_groups or []):
            return
        _, previous, _ = paper_source(db, batch, text_only=True)
        published = select(OCRImportReceipt.receipt_id).where(
            OCRImportReceipt.draft_id == OCRQuestionDraft.draft_id,
            OCRImportReceipt.revision == OCRQuestionDraft.revision).exists()
        drafts = list(db.scalars(select(OCRQuestionDraft).where(
            OCRQuestionDraft.batch_id == batch_id, ~published)))
        batch.paper_groups = data.groups
        _, current, _ = paper_source(db, batch, text_only=True)
        for draft in drafts:
            before, after = draft_section(draft, previous), draft_section(draft, current)
            if before is None:
                continue
            signature = section_fingerprint(before)
            if after is not None and signature == section_fingerprint(after):
                continue
            if not draft.source_fingerprint and any(source.get('origin') == 'extracted' for source in draft.sources):
                draft.source_fingerprint = signature
            draft.audit, draft.audit_hash = None, None
            draft.revision += 1
        batch.revision += 1
        audit(db, user, batch_id, 'paper_group_order', batch_id, {'groups': data.groups})


def compact(text):
    return re.sub(r'\s+', '', text or '')


def question_sources(section, *, metadata=True):
    pages = {}
    for line, page in (section or {}).get('lines', []):
        if not metadata and HEADER.match(line):
            break
        pages[page.page_id] = page
    return list(pages.values())


def question_context(page, pages, *, sections=None, scope=None, selected=None):
    sections = source_sections(pages) if sections is None else sections
    owned = [section for section in sections.values() if section['owner_page_id'] == page.page_id
             and (scope is None or scope == section['scope'])
             and (selected is None or section['label'] in selected)]
    sources, lines, indices, records = {}, {}, {}, {}
    for section in owned:
        for line, source, index in section['entries']:
            sources[source.page_id] = source
            lines.setdefault(source.page_id, []).append(line)
            indices.setdefault(source.page_id, set()).add(index)
            records.setdefault(source.page_id, []).append((index, line))
    # Existing single unnumbered-image extraction remains available. The model
    # result must still contain exactly one question before metadata can attach.
    fallback = (not owned and scope is None and selected is None and page.number == 0 and page.text.strip()
                and not any(QUESTION.match(line) or NOTICE.match(line) or SECTION.match(line)
                            for line in page.text.splitlines())
                and not HEADER.match(page.text.lstrip().splitlines()[0]))
    if fallback:
        sources[page.page_id], lines[page.page_id] = page, page.text.splitlines()
        indices[page.page_id] = set(range(len(page.text.splitlines())))
        records[page.page_id] = list(enumerate(page.text.splitlines()))
    return {'sections': sections, 'owned': owned, 'labels': [s['label'] for s in owned],
            'sources': list(sources.values()), 'lines': lines, 'indices': indices,
            'records': records,
            'ambiguous_labels': [s['label'] for s in owned if s['ambiguous']]}


def standalone_unnumbered_pages(pages, sections, unavailable, groups):
    counts = Counter(page.file_id for page in pages)
    grouped = {file_id for group in groups or () for file_id in group if len(group) > 1}
    owners = {section['owner_page_id'] for section in sections.values()}
    return [page for page in pages if page.page_id not in unavailable and page.preview_key
            and counts[page.file_id] == 1 and page.file_id not in grouped and page.page_id not in owners
            and question_context(page, pages, sections=sections)['sources']]


def paper_extraction_context(page_id, payload, pages_by_id, sections, unavailable, unnumbered):
    """Resolve an entire queued derivation against the same current paper snapshot."""
    page = pages_by_id.get(page_id)
    if ('paper_context' not in payload or page is None or page_id in unavailable
            or page.revision != payload['revision']):
        return None
    expected = payload['question_versions']
    if not expected and page_id not in unnumbered:
        return None
    scope = None
    if expected:
        matches = [section for section in sections.values() if section['owner_page_id'] == page_id
                   and not section['ambiguous'] and section['end'] is not None
                   and expected.get(section['label']) == section_fingerprint(section)]
        if len(matches) != len(expected) or len({section['scope'] for section in matches}) != 1:
            return None
        scope = matches[0]['scope']
    context = question_context(page, pages_by_id.values(), sections=sections, scope=scope, selected=expected or None)
    if ({str(source.page_id): source.revision for source in context['sources']} != payload['source_revisions']
            or boundary_revisions(context['owned'], pages_by_id) != payload.get('boundary_revisions', {})
            or context['labels'] != payload['owned_labels']):
        return None
    return context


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


def stem_entries(section):
    for line, page, index in section['entries']:
        if HEADER.match(line):
            break
        yield line, page, index


def preserved_stem_text(section, documents):
    """Keep explicitly numbered subparts and written answer spaces in the source stem."""
    from .ocr_layout import visual_source_block_ids
    marker = re.compile(r'^\s*[（(]\s*(\d+)\s*[)）]')
    seen, included, omitted = set(), [], {}
    for line, page, index in stem_entries(section):
        if (current := marker.match(line)) is not None:
            seen.add(current[1])
        if page.page_id not in omitted:
            document = documents.get(page.page_id, {})
            visual_ids = visual_source_block_ids(document) if document.get('text_override') is None else set()
            omitted[page.page_id] = {index for block_id, indices in block_line_indices(document, page).items()
                                     if block_id in visual_ids for index in indices}
        if index not in omitted[page.page_id]:
            included.append(line)
    text = '\n'.join(included).strip()
    return text if 0 < len(text) <= 20000 and (len(seen) >= 2 or re.search(r'_{3,}', text)) else None


def stem_visual_positions(section, documents, content):
    """Place a crop between the matching stem lines above and below its source rectangle."""
    if not isinstance(content, str) or not content or not any(doc.get('regions') for doc in documents.values()):
        return {}
    entries = list(stem_entries(section))
    source = [compact(line) for line, _, _ in entries]
    displayed = [compact(line) for line in content.splitlines()]
    matches = SequenceMatcher(None, source, displayed, autojunk=False).get_matching_blocks()
    matched = {}
    for start, target, length in matches:
        for offset in range(length):
            line, page, index = entries[start + offset]
            if line.strip():
                matched.setdefault(page.page_id, {})[index] = target + offset

    pages = {page.page_id: page for _, page, _ in entries}
    positions = {}
    for page_id, document in documents.items():
        if page_id not in matched or document.get('text_override') is not None:
            continue
        spans = block_line_indices(document, pages[page_id])
        coordinates = [(matched[page_id][index], loc['top'] + loc['height'] / 2)
                       for block in document.get('blocks', []) if (loc := block.get('location'))
                       for index in spans.get(block['id'], ()) if index in matched[page_id]]
        for region in document.get('regions', []):
            if region['slot'] != 'content':
                continue
            rect = region['rect']
            before = max((line for line, y in coordinates if y <= rect['top']), default=None)
            after = min((line for line, y in coordinates if y >= rect['top'] + rect['height']), default=None)
            if before is not None and (after is None or before == after - 1):
                positions.setdefault(page_id, {})[region['id']] = before
            elif before is None and after is not None:
                positions.setdefault(page_id, {})[region['id']] = after - 1
    return positions


def continuation_contexts(page, sections):
    """Only pre-reference blocks proved to continue an earlier explicit start."""
    document = page.content_document or {}
    if document.get('text_override') is not None:
        return []
    contexts = []
    for section in sections.values():
        if section['ambiguous'] or section['owner_page_id'] == page.page_id:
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
            contexts.append({'question_label': section['label'], 'block_ids': sorted(ids)})
    return contexts


def scoped_regions(page, document, labels, sections, indices=None):
    """Partition repeated labels on one page only where coordinates resolve ownership."""
    regions = [region for region in document.get('regions', []) if region.get('question_label') in labels]
    occurrences = {}
    for section in sections.values():
        positions = {index for _, source, index in section['entries'] if source.page_id == page.page_id}
        if positions and section['label'] in labels:
            occurrences.setdefault(section['label'], []).append(positions)
    repeated = {label: positions for label, positions in occurrences.items() if len(positions) > 1}
    if not repeated:
        return regions
    line_indices = block_line_indices(document, page)
    block_tops = [(line_indices[block['id']], block['location']['top']) for block in document.get('blocks', [])
                  if block.get('location') and block['id'] in line_indices]
    owned = [region for region in regions if region['question_label'] not in repeated]
    for label, copies in repeated.items():
        starts = [(min((top for span, top in block_tops if min(copy) in span), default=None), copy)
                  for copy in copies]
        if any(top is None for top, _ in starts) or len({top for top, _ in starts}) != len(starts):
            continue
        starts.sort(key=lambda start: start[0])
        for i, (top, positions) in enumerate(starts):
            if indices is not None and not positions & indices:
                continue
            bottom = starts[i+1][0] if i+1 < len(starts) else document['size'][1]
            owned.extend(region for region in regions if region['question_label'] == label
                         and top <= region['rect']['top']
                         and region['rect']['top']+region['rect']['height'] <= bottom)
    return owned


def scoped_document(page, lines, labels, sections, indices=None, *, bound_document=None):
    """Keep actual source coordinates; never copy a continuation into another page."""
    from .ocr_layout import bind_continuation_regions
    document = (bound_document if bound_document is not None else
                bind_continuation_regions(page.content_document or {}, continuation_contexts(page, sections)))
    if not document:
        return document
    document = deepcopy(document)
    document['regions'] = scoped_regions(page, document, labels, sections, indices)
    if document.get('text_override') is not None:
        return document
    ids = matching_block_ids(document, lines, page=page, indices=indices)
    document['blocks'] = [b for b in document.get('blocks', []) if b['id'] in ids]
    document['formulas'] = [f for f in document.get('formulas', []) if f.get('line_id') in ids]
    if 'pdf_text_checks' in document:
        document['pdf_text_checks'] = [item for item in document['pdf_text_checks'] if item['block_id'] in ids]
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
        section = section_for_page(sections, page, label)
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


def extraction_input(page, pages, *, context=None, bound_documents=None):
    from .ocr_layout import visual_source_block_ids
    context = context if context is not None else question_context(page, pages)
    source_inputs, pieces, references = [], [], []
    for source in context['sources']:
        lines = context['lines'][source.page_id]
        document = scoped_document(source, lines, context['labels'], context['sections'], context['indices'][source.page_id],
                                   bound_document=(bound_documents or {}).get(source.page_id))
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
