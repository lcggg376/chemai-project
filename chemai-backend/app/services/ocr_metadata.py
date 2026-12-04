"""Source-bound paper metadata; only knowledge tags may be inferred."""
import re
from collections import Counter
from itertools import chain, pairwise

from sqlalchemy import select

from ..ocr_models import OCRPage, OCRQuestionDraft, OCRImportReceipt

QUESTION = re.compile(r'^\s*[（(]?(\d+)[.、．)）](?!\d)\s*')
HEADER = re.compile(r'^\s*(?:【\s*(参考答案|标准答案|答案|解析|详解|分析|知识点|考点)\s*】|'
                    r'(参考答案|标准答案|答案|解析|详解|分析|知识点|考点|Reference answer|Answer|Analysis|Knowledge)\s*[:：])\s*(.*)$', re.I)
INLINE_HEADER = re.compile(r'(?=【\s*(?:参考答案|标准答案|答案|解析|详解|分析|知识点|考点)\s*】)')
EXPLICIT_STEP = re.compile(r'^(?:(?:推理步骤|计算步骤|解题步骤)(?=[一二三四五六七八九十\d:：]|$)|'
                           r'步骤[一二三四五六七八九十\d]|第[一二三四五六七八九十\d]+步)')
REASONING = re.compile(r'^(?:根据|依据|由此|由题意|可知|可见|因此|所以|从而|综上|代入可得|联立可得)')
QUESTION_TASK = re.compile(r'回答下列|请(?:回答|计算|说明|判断|填写|写出)|_{2,}|＿{2,}')
ANSWER_NAMES = ('参考答案', '标准答案', '答案', 'reference answer', 'answer')
ANALYSIS_NAMES = ('解析', '详解', '分析', 'analysis')
SECTION = re.compile(r'^\s*(?:[一二三四五六七八九十]+[、.．]\s*)?(?P<kind>'
                     r'单项选择题|不定项选择题|多项选择题|非选择题|选择题|填空题|计算题|实验题|解答题|'
                     r'综合题|简答题|判断题)(?=\s|[（(：:（，,。]|$)')
NOTICE = re.compile(r'^\s*(?:注意事项|答题须知|考生须知|考试说明|答题说明)(?:\s*[:：]|\s|$)')
NOTICE_ITEM = re.compile(r'^(?:答题前|作答选择题|非选择题必须|考生(?:务必|必须)|考试结束|请(?:在答题卡|使用|填写))')
QUESTION_CUE = re.compile(r'[？?]|^(?:下列|以下|已知|如图|关于)')
OPTION_START = re.compile(r'^\s*[A-D][.．、)]')
FOOTER = re.compile(r'^\s*(?:试卷|答案)?\s*第\s*\d+\s*页.*共\s*\d+\s*页\s*$')
NUMBERED_FOOTER = re.compile(r'^\s*(?:试卷|答案)?\s*第\s*(\d{1,3})\s*页\s*[/／·,，]?\s*共\s*(\d{1,3})\s*页\s*$')
FILE_PAGE_RANGE = re.compile(r'^(.+?)[\s_\-（(]+(?:第\s*)?([1-9]\d{0,2})\s*[-–—~～至]\s*([1-9]\d{0,2})\s*[页)）]*\.pdf$', re.I)
CONTINUED_SUBPART = re.compile(r'^\s*[②-⑳]')
TOTAL = re.compile(r'(?:本试卷|全卷|本卷)[^。\n]{0,35}?(?:共|含有)\s*(\d{1,3})\s*(?:道题|小题|题)')


def tags(value):
    """Use the same tag count/length bounds as the question input contract."""
    if not isinstance(value, list):
        return []
    return list(dict.fromkeys(v.strip() for v in value
        if isinstance(v, str) and 0 < len(v.strip()) <= 100))[:20]


def logical_papers(pages, groups=()):
    files = {}
    for page in sorted(pages, key=lambda item: (item.file_id, item.number)):
        files.setdefault(page.file_id, []).append(page)
    membership = {file_id: tuple(group) for group in groups or () for file_id in group}
    papers = []
    seen = set()
    for file_id in files:
        if file_id in seen:
            continue
        order = membership.get(file_id, (file_id,))
        seen.update(order)
        papers.append([page for member in order for page in files.get(member, ())])
    return papers


def paper_pages(pages, groups=()):
    return [page for paper in logical_papers(pages, groups) for page in paper]


def printed_page_position(text):
    footer = next((line for line in reversed(text.splitlines()) if line.strip()), '')
    match = NUMBERED_FOOTER.fullmatch(footer)
    return tuple(map(int, match.groups())) if match else None


def suggest_paper_groups(pages, files, groups):
    """Suggest a split for teacher confirmation when filenames and printed pages agree."""
    assigned = {file_id for group in groups or () for file_id in group}
    file_pages = {}
    for page in pages:
        file_pages.setdefault(page.file_id, []).append(page)
    candidates = {}
    for file in files:
        match = FILE_PAGE_RANGE.fullmatch(file.name or '')
        if file.file_id in assigned or not match:
            continue
        stem, first, last = match[1].casefold().strip(), int(match[2]), int(match[3])
        ordered = sorted(file_pages.get(file.file_id, ()), key=lambda page: page.number)
        size = last - first + 1
        if size <= 0 or len(ordered) != size or file.page_count != size:
            continue
        positions = [printed_page_position(page.text) for page in ordered]
        if not positions[0]:
            continue
        total = positions[0][1]
        if (total < last or positions != [(number, total) for number in range(first, last + 1)]
                or any(page.number != position for position, page in enumerate(ordered))):
            continue
        candidates.setdefault((stem, total), []).append((first, last, file.file_id))
    result = []
    for (_, total), parts in candidates.items():
        parts.sort()
        if (len(parts) >= 2 and parts[0][0] == 1 and parts[-1][1] == total
                and all(left[1] + 1 == right[0] for left, right in pairwise(parts))):
            result.append([file_id for _, _, file_id in parts])
    return result


def new_section(scope, label, page, index):
    return {'scope': scope, 'label': label, 'owner_page_id': page.page_id, 'start': index,
            'lines': [], 'entries': [], 'ambiguous': False, 'end': None,
            'missing_page_id': None, 'conflict_pages': []}


def finishes_at(section, page, index):
    if section is not None and section['end'] is None and section['missing_page_id'] is None:
        boundary = page.text.splitlines()[index].strip() if index is not None else None
        section['end'] = (page.page_id, index, boundary)


def consecutive_pages(first, second):
    return first.file_id != second.file_id or first.number + 1 == second.number


def analysis_step(tail, lines, index, continuation):
    if EXPLICIT_STEP.match(tail):
        return True
    if not REASONING.match(tail) or QUESTION_CUE.search(tail) or QUESTION_TASK.search(tail):
        return False
    # A formal question can use reasoning language in its stem. A choice or
    # declared answer before the next heading/number anchors the new question.
    remainder = (lines[position] for position in range(index + 1, len(lines)))
    for following in chain(remainder, continuation):
        if QUESTION.match(following) or SECTION.match(following) or NOTICE.match(following):
            break
        header = HEADER.match(following)
        if OPTION_START.match(following) or header and (header[1] or header[2]).lower() in ANSWER_NAMES:
            return False
    return True


def source_sections(pages, groups=(), unavailable=()):
    """Index formal questions with actual page positions and explicit gaps."""
    sections = {}
    for paper in logical_papers(pages, groups):
        anchor = paper[0].file_id
        scope, kind = f'{anchor}:0', ''
        current = previous = None
        in_analysis = notices = False
        for page, following_page in pairwise(chain(paper, (None,))):
            if previous and not consecutive_pages(previous, page):
                current, in_analysis = None, False
            previous = page
            if page.page_id in unavailable or not page.text.strip():
                if current is not None and current['end'] is None:
                    current['missing_page_id'] = page.page_id
                current, in_analysis = None, False
                continue
            lines = page.text.splitlines()
            first_line = next(line for line in lines if line.strip())
            starts_mid_subpart = current is None and bool(CONTINUED_SUBPART.match(first_line))
            continuation = (following_page.text.splitlines() if following_page is not None
                            and following_page.page_id not in unavailable and consecutive_pages(page, following_page)
                            else ())
            headings = Counter()
            if len(paper) == 1 and not starts_mid_subpart and not HEADER.match(first_line) and not any(
                    QUESTION.match(line) or NOTICE.match(line) or SECTION.match(line) for line in lines):
                extracted = (getattr(page, 'extracted', None) or {}).get('questions', [])
                if len(extracted) == 1:
                    label = str(extracted[0].get('label', ''))
                    current = new_section(scope, label, page, 0)
                    sections[(scope, label)] = current
            for index, line in enumerate(lines):
                if not line.strip() or FOOTER.match(line):
                    continue
                heading = SECTION.match(line)
                if heading:
                    finishes_at(current, page, index)
                    kind = heading['kind']
                    headings[kind] += 1
                    scope = f'{anchor}:{page.page_id}:{kind}:{headings[kind]}'
                    current, in_analysis, notices = None, False, False
                    starts_mid_subpart = False
                    continue
                if NOTICE.match(line) and current is None:
                    notices = True
                    continue
                marker = QUESTION.match(line)
                if marker:
                    label, tail = marker[1], line[marker.end():]
                    parenthesized = line.lstrip().startswith(('(', '（'))
                    if current is None:
                        # A page beginning within a circled detail is carrying
                        # on a smaller question whose main number is absent.
                        if starts_mid_subpart and parenthesized:
                            continue
                        if NOTICE_ITEM.match(tail):
                            continue
                        if notices:
                            follows_option = next((line for line in lines[index + 1:] if line.strip()), '')
                            if not (QUESTION_CUE.search(tail) or OPTION_START.match(follows_option)):
                                continue
                            notices = False
                    # Parenthesized small numbers and embedded numbered steps
                    # belong to an established main question.
                    next_after_analysis = (in_analysis and current is not None and current['label'].isdigit()
                                           and int(label) == int(current['label']) + 1)
                    subpart = current is not None and (
                        parenthesized and not next_after_analysis
                        or in_analysis and analysis_step(tail, lines, index, continuation)
                        or kind in ('非选择题', '实验题', '计算题', '综合题', '解答题')
                        and int(label) < min(10, int(current['label']) if current['label'].isdigit() else 0)
                    )
                    if not subpart:
                        starts_mid_subpart = False
                        key = (scope, label)
                        finishes_at(current, page, index)
                        if HEADER.match(tail):
                            current = sections.get(key)
                            line = tail
                        elif key in sections:
                            sections[key]['ambiguous'] = True
                            sections[key]['conflict_pages'].append(page.page_id)
                            current = None
                        else:
                            current = new_section(scope, label, page, index)
                            sections[key] = current
                        in_analysis = False
                header = HEADER.match(line)
                if header:
                    final_header = HEADER.match(INLINE_HEADER.split(line)[-1]) or header
                    in_analysis = (final_header[1] or final_header[2]).lower() in ANALYSIS_NAMES
                if current is not None:
                    current['lines'].append((line, page))
                    current['entries'].append((line, page, index))
        if previous is not None:
            finishes_at(current, previous, None)
    return sections


def section_for_page(sections, page, label, *, owner=False):
    matches = [section for section in sections.values() if section['label'] == label and (
        section['owner_page_id'] == page.page_id or
        not owner and any(source.page_id == page.page_id for _, source in section['lines']))]
    return matches[0] if len(matches) == 1 else None


def question_belongs_to_page(page, label, sections):
    section = section_for_page(sections, page, label, owner=True)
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
            mode = ('answer' if name in ANSWER_NAMES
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
    if data.get('question_type', 'choice') == 'choice' and source['answer']:
        first, *trailing = source['answer'].splitlines()
        visual_callouts = all(re.fullmatch(r'\s*[①-⑳Ⅰ-Ⅻ]\s*', line) for line in trailing)
        selected = (re.fullmatch(r'(?:选(?:择)?|答案(?:为|是)?|正确选项(?:为|是)?|选项)?\s*([A-Da-d])\s*(?:项|选项|[.。])?', first)
                    if visual_callouts else None)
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
    sections = source_sections(pages, batch.paper_groups)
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
