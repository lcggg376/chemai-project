"""Source-bound paper metadata; only knowledge tags may be inferred."""
import re

from sqlalchemy import select

from ..ocr_models import OCRPage, OCRQuestionDraft, OCRImportReceipt

QUESTION = re.compile(r'^\s*[（(]?(\d+)[.、．)）](?!\d)\s*')
HEADER = re.compile(r'^\s*(?:【\s*(参考答案|标准答案|答案|解析|详解|分析|知识点|考点)\s*】|'
                    r'(参考答案|标准答案|答案|解析|详解|分析|知识点|考点|Reference answer|Answer|Analysis|Knowledge)\s*[:：])\s*(.*)$', re.I)
INLINE_HEADER = re.compile(r'(?=【\s*(?:参考答案|标准答案|答案|解析|详解|分析|知识点|考点)\s*】)')
EXPLICIT_STEP = re.compile(r'^(?:(?:推理步骤|计算步骤|解题步骤)(?=[一二三四五六七八九十\d:：]|$)|'
                           r'步骤[一二三四五六七八九十\d]|第[一二三四五六七八九十\d]+步)')


def tags(value):
    """Use the same tag count/length bounds as the question input contract."""
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(v.strip() for v in value
        if isinstance(v, str) and 0 < len(v.strip()) <= 100))[:20]


def source_sections(pages):
    """Associate only explicit question numbers and contiguous same-file pages."""
    sections, current, previous, in_analysis = {}, None, None, False
    for page in sorted(pages, key=lambda p: (p.file_id, p.number)):
        if previous is None or previous.file_id != page.file_id or previous.number + 1 != page.number or not page.text.strip():
            current = None
            in_analysis = False
        previous = page
        lines = [line for line in page.text.splitlines() if line.strip()]
        extracted = (getattr(page, 'extracted', None) or {}).get('questions', [])
        if (page.number == 0 and len(extracted) == 1 and lines and not HEADER.match(lines[0])
                and not any(QUESTION.match(line) for line in lines)):
            label = str(extracted[0].get('label', ''))
            current = {'label': label, 'owner_page_id': page.page_id, 'lines': [], 'entries': [], 'ambiguous': False}
            sections[(page.file_id, label)] = current
        for line_number, line in enumerate(page.text.splitlines()):
            marker = QUESTION.match(line)
            if marker and current is not None and in_analysis and EXPLICIT_STEP.match(line[marker.end():]):
                # Only explicitly named steps are unambiguous. Bare numbered
                # statements still form a boundary, including a new paper's 1).
                marker = None
            if marker:
                label, tail = marker[1], line[marker.end():]
                key = (page.file_id, label)
                # Explicit numbered reference sections may appear later in the
                # same file. A second actual question with that label is ambiguous.
                if HEADER.match(tail):
                    current = sections.get(key)
                    line = tail
                elif key in sections:
                    sections[key]['ambiguous'] = True
                    current = None
                else:
                    current = {'label': label, 'owner_page_id': page.page_id, 'lines': [], 'entries': [], 'ambiguous': False}
                    sections[key] = current
                in_analysis = False
            header = HEADER.match(line)
            if header:
                in_analysis = (header[1] or header[2]).lower() in ('解析', '详解', '分析', 'analysis')
            if current is not None:
                current['lines'].append((line, page))
                current['entries'].append((line, page, line_number))
    return sections


def question_belongs_to_page(page, label, sections):
    section = sections.get((page.file_id, label))
    if section is not None:
        return not section['ambiguous'] and section['owner_page_id'] == page.page_id
    lines = [line for line in page.text.splitlines() if line.strip()]
    if any(QUESTION.match(line) for line in lines) or page.number > 0:
        return False
    # Retain support for a single uploaded, unnumbered question image. A
    # reference-only page must never become a question while its predecessor
    # is still awaiting OCR, regardless of model completion order.
    extracted = (getattr(page, 'extracted', None) or {}).get('questions', [])
    return bool(lines and len(extracted) == 1 and not HEADER.match(lines[0]))


def source_metadata(section):
    result = {'answer': '', 'analysis': '', 'knowledge_points': [], 'sources': []}
    if not section or section['ambiguous']:
        return result
    values = {'answer': [], 'analysis': [], 'knowledge_points': []}
    mode, sources = None, {}
    lines = [(part, page) for line, page in section['lines']
             for part in (INLINE_HEADER.split(line) if HEADER.match(line) else [line]) if part.strip()]
    for line, page in lines:
        if re.match(r'^\s*学生(?:作答|答案|姓名|学号)\s*[:：]', line):
            mode = None
            continue
        if mode == 'knowledge_points' and re.match(r'^\s*[A-D][.、．]', line):
            mode = None
        header = HEADER.match(line)
        if header:
            name, tail = (header[1] or header[2]).lower(), header[3]
            mode = ('answer' if name in ('参考答案', '标准答案', '答案', 'reference answer', 'answer')
                    else 'knowledge_points' if name in ('知识点', '考点', 'knowledge') else 'analysis')
            if mode == 'analysis' and values[mode] and name in ('详解', '分析'):
                values[mode].append(line.strip())
                sources[page.page_id] = page
                continue
            line = tail
        if mode is not None:
            values[mode].append(line)
            sources[page.page_id] = page
    for name in ('answer', 'analysis'):
        text = '\n'.join(values[name]).strip()
        if len(text) <= 20000:
            result[name] = text
    raw_tags = re.split(r'[、,，;；\n]+', '\n'.join(values['knowledge_points']).strip(' []'))
    result['knowledge_points'] = tags(raw_tags)
    if result['answer'] or result['analysis'] or result['knowledge_points']:
        result['sources'] = list(sources.values())
    return result


def apply_metadata(data, source):
    """Reference answers/analysis must be copied; inferred tags are labelled."""
    inferred = tags(data.get('knowledge_points'))
    explicit = source['knowledge_points']
    updated = {**data, 'answer': source['answer'], 'analysis': source['analysis'],
               'knowledge_points': explicit or inferred}
    if data.get('question_type', 'choice') == 'choice':
        selected = re.fullmatch(r'(?:选(?:择)?|答案(?:为|是)?|正确选项(?:为|是)?|选项)?\s*([A-Da-d])\s*(?:项|选项|[.。])?', source['answer'])
        if selected:
            updated['answer'] = selected[1].upper()
    origins = {'answer': 'extracted', 'analysis': 'extracted',
               'knowledge_points': 'extracted' if explicit or not inferred else 'inferred'}
    return updated, origins


def sync_question_metadata(db, batch, inferred_by_draft=None):
    """Update only unpublished metadata inside the caller's transaction.

    Optional {draft_id: [knowledge tags]} comes from an explicit inference call;
    this service itself performs no model/HTTP work and never changes stems.
    """
    if batch.purpose != 'question_paper':
        return []
    pages = list(db.scalars(select(OCRPage).where(OCRPage.batch_id == batch.batch_id)))
    sections = source_sections(pages)
    published = set(db.scalars(select(OCRImportReceipt.draft_id).join(OCRQuestionDraft)
                              .where(OCRQuestionDraft.batch_id == batch.batch_id)))
    changed = []
    for draft in db.scalars(select(OCRQuestionDraft).where(OCRQuestionDraft.batch_id == batch.batch_id)):
        if draft.draft_id in published:
            continue
        primary = {s['page_id'] for s in draft.sources if s.get('origin') not in ('extracted_metadata', 'extracted_continuation')}
        matches = [section for section in sections.values()
                   if section['label'] == draft.label and section['owner_page_id'] in primary]
        source = source_metadata(matches[0] if len(matches) == 1 else None)
        candidate = dict(draft.data)
        if inferred_by_draft is not None and draft.draft_id in inferred_by_draft:
            candidate['knowledge_points'] = tags(inferred_by_draft[draft.draft_id])
        elif draft.field_origins.get('knowledge_points') == 'extracted' and not source['knowledge_points']:
            candidate['knowledge_points'] = []
        data, origins = apply_metadata(candidate, source)
        data = {**data, **{name: value for name, value in draft.data.items()
                          if draft.field_origins.get(name) == 'teacher'}}
        origins = {**draft.field_origins, **{name: origin for name, origin in origins.items()
                                           if draft.field_origins.get(name) != 'teacher'}}
        refs = [s for s in draft.sources if s.get('origin') != 'extracted_metadata']
        known = {s['page_id'] for s in refs}
        for page in source['sources']:
            if page.page_id not in known:
                refs.append({'page_id': page.page_id, 'revision': page.revision,
                             'origin': 'extracted_metadata', 'snippet': page.text[:2000]})
                known.add(page.page_id)
        if data != draft.data or origins != draft.field_origins or refs != draft.sources:
            draft.data, draft.field_origins, draft.sources = data, origins, refs
            draft.audit, draft.audit_hash = None, None
            draft.revision += 1
            changed.append(draft.draft_id)
    if changed:
        batch.revision += 1
    return changed
