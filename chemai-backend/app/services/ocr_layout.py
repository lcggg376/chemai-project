"""Pixel-backed layout suggestions; their question/option bindings need review."""
import hashlib
import json
import re
from types import SimpleNamespace

from PIL import Image, ImageDraw
from ..ocr_document import ContentDocument, TableLayout, TableCell, Rectangle, Region, TableContent


def _runs(indices):
    groups = []
    for value in indices:
        if groups and value <= groups[-1][-1] + 3:
            groups[-1].append(value)
        else:
            groups.append([value])
    return [sum(g) // len(g) for g in groups]


def suggest(path, document):
    doc = ContentDocument.model_validate(document)
    if doc.direction not in (None, 0):
        return document
    with Image.open(path) as source:
        if tuple(source.size) != tuple(doc.size):
            return document
        image = source.convert('L')
        pixels = image.load()
        width, height = image.size
        groups = {}
        for y in range(height):
            start = None
            best = (0, 0)
            for x in range(width + 1):
                if x < width and pixels[x, y] < 110:
                    if start is None:
                        start = x
                elif start is not None:
                    if x - start > best[1] - best[0]:
                        best = (start, x)
                    start = None
            if best[1] - best[0] >= width / 4:
                # Quantization tolerates JPEG edges without merging different grids.
                key = (round(best[0] / 5) * 5, round(best[1] / 5) * 5)
                groups.setdefault(key, []).append(y)
        grids = []
        for (left, right), rows in groups.items():
            ys = _runs(rows)
            section = ys[:1]
            for y in ys[1:]:
                previous = section[-1]
                connected = all(any(
                    sum(pixels[x, k] < 110 for k in range(previous, y + 1)) >= .75 * (y - previous + 1)
                    for x in range(max(0, boundary - 3), min(width, boundary + 4)))
                    for boundary in (left, right))
                if not connected:
                    grids.append((left, right, section))
                    section = []
                section.append(y)
            if section:
                grids.append((left, right, section))
        layouts, grid_lines = [], []
        for left, right, ys in grids:
            if not 2 <= len(ys) <= 51:
                continue
            top, bottom = ys[0], ys[-1]
            xs = _runs([x for x in range(max(0, left - 3), min(width, right + 3))
                        if sum(pixels[x, y] < 110 for y in range(top, bottom + 1)) >= .8 * (bottom - top + 1)])
            if not 2 <= len(xs) <= 21:
                continue
            if (len(xs) - 1) * (len(ys) - 1) > 400:
                continue
            cells = []
            for r in range(len(ys) - 1):
                for c in range(len(xs) - 1):
                    matching = []
                    for block in doc.blocks:
                        loc = block.location
                        if loc and xs[c] <= loc.left + loc.width / 2 < xs[c + 1] and ys[r] <= loc.top + loc.height / 2 < ys[r + 1]:
                            matching.append(block.id)
                    cells.append(TableCell(row=r, column=c, block_ids=matching))
            layouts.append(TableLayout(rect=Rectangle(left=xs[0], top=top, width=xs[-1] - xs[0], height=bottom - top),
                                       rows=len(ys) - 1, columns=len(xs) - 1, cells=cells))
            grid_lines.append((xs, ys))
            if len(layouts) == 20 or sum(len(t.cells) for t in layouts) >= 400:
                break
    doc.layouts = layouts
    # Reorder only the text slots belonging to a detected grid. Captions at
    # different heights stay in their columns; all non-grid text stays put.
    for table in layouts:
        by_id = {b.id: b for b in doc.blocks}
        ordered = [block_id for cell in sorted(table.cells, key=lambda c: (c.row, c.column))
                   for block_id in sorted(cell.block_ids, key=lambda k: (
                       by_id[k].location.top, by_id[k].location.left))]
        positions = [i for i, b in enumerate(doc.blocks) if b.id in set(ordered)]
        if len(positions) == len(ordered):
            for index, block_id in zip(positions, ordered):
                doc.blocks[index] = by_id[block_id]
    if doc.text_override is None:
        doc.regions, doc.layouts = _suggest_regions(image, doc, grid_lines)
    return ContentDocument.model_validate(doc.model_dump()).model_dump(mode='json')


_QUESTION = re.compile(r'^\s*(\d+)[.、．]\s*')
_OPTION = re.compile(r'^\s*([A-D])[.、．]\s*')
_ANSWER = re.compile(r'^\s*【\s*(?:答案|参考答案|解析|详解|分析)\s*】')
_AUTO = ('auto_flow_', 'auto_image_', 'auto_table_', 'auto_option_')


def automatic_region(region):
    return str(region.get('id', '')).startswith(_AUTO)


def _overlap(a, b):
    width = max(0, min(a.left + a.width, b.left + b.width) - max(a.left, b.left))
    height = max(0, min(a.top + a.height, b.top + b.height) - max(a.top, b.top))
    return width * height / min(a.width * a.height, b.width * b.height)


def _candidate(kind, rect, label, slot='content', table=None):
    payload = [kind, rect.model_dump(), label, slot]
    ident = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()[:20]
    return Region(id=f'auto_{kind}_{ident}', rect=rect, question_label=label, slot=slot,
                  kind='table' if table else 'image', table=table, confirmed=False)


def bind_continuation_regions(document, contexts):
    """Bind measured tables to an explicitly established same-file continuation.

    The caller supplies {question_label, block_ids} for a unique contiguous
    source section before its reference-answer boundary. This helper never
    infers a question number, combines page coordinate systems, or invents a
    crop when the current page has no measured layout.
    """
    if not contexts:
        return document
    doc = ContentDocument.model_validate(document)
    if doc.direction not in (None, 0) or doc.text_override is not None:
        return document
    by_id = {block.id: block for block in doc.blocks}
    bindings = []
    for context in contexts:
        if not isinstance(context, dict):
            continue
        label = str(context.get('question_label', '')).strip()
        identifiers = context.get('block_ids')
        if not label or len(label) > 50 or not isinstance(identifiers, (list, tuple, set)):
            continue
        ids = {identifier for identifier in identifiers if isinstance(identifier, str)}
        if ids and ids <= by_id.keys():
            bindings.append((label, ids))
    cells_used = sum(len(table.cells) for table in doc.layouts) + sum(
        sum(len(row) for row in region.table.rows) for region in doc.regions if region.table)
    text_used = sum(len(cell) for region in doc.regions if region.table
                    for row in region.table.rows for cell in row)
    for layout in doc.layouts:
        ids = {identifier for cell in layout.cells for identifier in cell.block_ids}
        owners = {label for label, allowed in bindings if ids and ids <= allowed}
        if len(owners) != 1 or any(_ANSWER.match(by_id[identifier].text) for identifier in ids):
            continue
        rows = [['' for _ in range(layout.columns)] for _ in range(layout.rows)]
        for cell in layout.cells:
            ordered = sorted(cell.block_ids, key=lambda identifier: (
                by_id[identifier].location.top if by_id[identifier].location else 0,
                by_id[identifier].location.left if by_id[identifier].location else 0))
            rows[cell.row][cell.column] = '\n'.join(by_id[identifier].text for identifier in ordered)
        if any(len(cell) > 3000 for row in rows for cell in row) or sum(len(cell) for row in rows for cell in row) > 60000:
            continue
        # Keep the original measured table, including its A-D row labels and
        # headers. A continuation table is not guessed into four option images.
        bounds = layout.rect
        left, top = max(0, bounds.left - 3), max(0, bounds.top - 3)
        region = _candidate('table', Rectangle(left=left, top=top,
            width=min(doc.size[0], bounds.left + bounds.width + 3) - left,
            height=min(doc.size[1], bounds.top + bounds.height + 3) - top),
            next(iter(owners)), table=TableContent(rows=rows))
        existing = next((index for index, old in enumerate(doc.regions) if old.id == region.id), None)
        if existing is not None and doc.regions[existing].confirmed:
            continue
        if any(old.id != region.id and _overlap(old.rect, region.rect) > .6 for old in doc.regions):
            continue  # Existing teacher/other bindings win, even with another label.
        previous = doc.regions[existing] if existing is not None else None
        before = sum(len(row) for row in previous.table.rows) if previous and previous.table else 0
        after = sum(len(row) for row in rows)
        previous_text = sum(len(cell) for row in previous.table.rows for cell in row) if previous and previous.table else 0
        table_text = sum(len(cell) for row in rows for cell in row)
        if (cells_used - before + after > 400 or text_used - previous_text + table_text > 60000
                or existing is None and len(doc.regions) >= 100):
            continue
        if existing is None:
            doc.regions.append(region)
        else:
            doc.regions[existing] = region
        cells_used += after - before
        text_used += table_text - previous_text
    return ContentDocument.model_validate(doc.model_dump()).model_dump(mode='json')


def _sections(doc):
    from .ocr_metadata import source_sections
    lines, source_blocks = [], []
    for block in doc.blocks:
        block_lines = block.text.split('\n')
        lines.extend(block_lines)
        source_blocks.extend([block] * len(block_lines))
    page = SimpleNamespace(page_id=0, file_id=0, number=0, revision=0, text='\n'.join(lines))
    anchors = [(source_blocks[s['start']], s['label']) for s in source_sections([page]).values()
               if not s['ambiguous'] and source_blocks[s['start']].location]
    anchors.sort(key=lambda item: (item[0].location.top, item[0].location.left))
    for index, (anchor, label) in enumerate(anchors):
        start = anchor.location.top
        end = anchors[index + 1][0].location.top if index + 1 < len(anchors) else doc.size[1]
        # A two-column reading order is not inferred from single-column bands.
        if (end - start < anchor.location.height * 2 or index and
                start - anchors[index-1][0].location.top < anchor.location.height * 2):
            continue
        blocks = [b for b in doc.blocks if b.location and start <= b.location.top < end]
        reference = [b.location.top for b in blocks if _ANSWER.match(b.text)]
        if reference:
            end = min(reference)
            blocks = [b for b in blocks if b.location.top < end]
        yield label, anchor, end, blocks


def _ink_bounds(image, bounds, pad=5):
    left, top, right, bottom = [int(v) for v in bounds]
    if right <= left or bottom <= top:
        return None
    ink = image.crop((left, top, right, bottom)).point(lambda value: 255 if value < 170 else 0)
    found = ink.getbbox()
    if not found or sum(ink.histogram()[1:]) < 25:
        return None
    x0, y0, x1, y1 = found
    x0, y0 = max(left, left + x0 - pad), max(top, top + y0 - pad)
    x1, y1 = min(right, left + x1 + pad), min(bottom, top + y1 + pad)
    return Rectangle(left=x0, top=y0, width=x1-x0, height=y1-y0)


def _has_unread_graphic(image, rect, blocks, grid_lines=None):
    bounds = (int(rect.left), int(rect.top), int(rect.left + rect.width), int(rect.top + rect.height))
    mask = image.crop(bounds).point(lambda value: 255 if value < 150 else 0)
    draw = ImageDraw.Draw(mask)
    for block in blocks:
        loc = block.location
        if loc is None:
            continue
        draw.rectangle((loc.left-rect.left-2, loc.top-rect.top-2,
                        loc.left+loc.width-rect.left+2, loc.top+loc.height-rect.top+2), fill=0)
    if grid_lines:
        xs, ys = grid_lines
        for x in xs:
            draw.line((x-rect.left, 0, x-rect.left, mask.height), fill=0, width=7)
        for y in ys:
            draw.line((0, y-rect.top, mask.width, y-rect.top), fill=0, width=7)
    residual = mask.getbbox()
    return bool(residual and residual[2]-residual[0] >= 24 and residual[3]-residual[1] >= 10
                and sum(mask.histogram()[1:]) >= 45)


def _padded_rect(size, left, top, right, bottom):
    x, y = max(0, left-3), max(0, top-3)
    return Rectangle(left=x, top=y, width=min(size[0], right+3)-x, height=min(size[1], bottom+3)-y)


def _option_crops(image, doc, rows, grid, blocks):
    xs, ys = grid
    # Measured cells may include a separate caption row, as in 2×2
    # apparatus layouts, or the caption and figure can share one cell.
    if len(xs) == 5 and len(ys) >= 3:
        option_rows = [(0, len(rows), len(rows)-1, 'ABCD')]
    elif len(xs) == 3 and len(ys) in (3, 5):
        step = len(rows) // 2
        option_rows = [(0, step, step-1, 'AB'), (step, 2*step, 2*step-1, 'CD')]
    else:
        return []
    rectangles = []
    for first, last, caption_row, letters in option_rows:
        labels = [_OPTION.match(value) for value in rows[caption_row]]
        if not all(labels) or [m[1] for m in labels] != list(letters):
            return []
        for column, letter in enumerate(letters):
            rect = _padded_rect(doc.size, xs[column], ys[first], xs[column+1], ys[last])
            if not _has_unread_graphic(image, rect, blocks, grid):
                return []
            rectangles.append((letter, rect))
    return rectangles


def _figure_in_question(image, section, grid=None):
    _, anchor, end, blocks = section
    options = [b for b in blocks if b.kind != 'answer_control' and _OPTION.match(b.text)
               and (grid is None or b.location.top >= grid.top + grid.height)]
    if not options and grid is None:
        return None
    top = anchor.location.top + anchor.location.height + 2
    bottom = min((b.location.top for b in options), default=end) - 5
    middle = [b for b in blocks if top <= b.location.top < bottom]
    # A prose continuation above the figure belongs to the question stem.
    for block in sorted(middle, key=lambda b: b.location.top):
        if len(block.text) > 18 and re.search(r'[，,。；;]', block.text):
            top = max(top, block.location.top + block.location.height + 3)
        else:
            break
    if bottom - top < 12:
        return None
    left = max(0, min(b.location.left for b in blocks) - 20)
    right = min(image.width, max(b.location.left+b.location.width for b in blocks) + 20)
    return _ink_bounds(image, (left, top, right, bottom))


def _suggest_regions(image, doc, grid_lines):
    regions = [r for r in doc.regions if r.confirmed or not automatic_region({'id': r.id})]
    sections = list(_sections(doc))
    by_id = {b.id: b for b in doc.blocks}
    text_layouts = []
    cells_used = sum(len(t.cells) for t in doc.layouts) + sum(
        sum(len(row) for row in r.table.rows) for r in regions if r.table)

    def append(region):
        nonlocal cells_used
        existing = next((index for index, r in enumerate(regions) if r.id == region.id), None)
        if existing is not None:
            old = regions[existing]
            if not old.confirmed:
                before = sum(len(row) for row in old.table.rows) if old.table else 0
                after = sum(len(row) for row in region.table.rows) if region.table else 0
                if cells_used - before + after <= 400:
                    regions[existing] = region
                    cells_used += after - before
            return
        if len(regions) >= 100 or any(
                r.question_label == region.question_label and _overlap(r.rect, region.rect) > .6 for r in regions):
            return
        extra = sum(len(row) for row in region.table.rows) if region.table else 0
        if cells_used + extra > 400:
            return
        regions.append(region)
        cells_used += extra

    for table, (xs, ys) in zip(doc.layouts, grid_lines):
        section = next((s for s in sections if s[1].location.top <= table.rect.top
                        and table.rect.top + table.rect.height <= s[2]), None)
        rows = [['' for _ in range(table.columns)] for _ in range(table.rows)]
        for cell in table.cells:
            rows[cell.row][cell.column] = '\n'.join(by_id[k].text for k in sorted(cell.block_ids,
                key=lambda key: (by_id[key].location.top, by_id[key].location.left)))
        grid = xs, ys
        # Remove the frame and measured ruling before testing for graphic ink.
        # A wired apparatus can itself have several convincing "cells".
        grid_blocks = [b for b in doc.blocks if b.location and _overlap(b.location, table.rect) > .15]
        rect = _padded_rect(doc.size, xs[0], ys[0], xs[-1], ys[-1])
        if _has_unread_graphic(image, rect, grid_blocks, grid):
            if section and (crops := _option_crops(image, doc, rows, grid, grid_blocks)):
                for letter, option_rect in crops:
                    append(_candidate('option', option_rect, section[0], letter))
            elif section:
                expanded = _figure_in_question(image, section, table.rect)
                if expanded and _overlap(expanded, table.rect) >= .8:
                    left, top = min(rect.left, expanded.left), min(rect.top, expanded.top)
                    right = max(rect.left + rect.width, expanded.left + expanded.width)
                    bottom = max(rect.top + rect.height, expanded.top + expanded.height)
                    rect = Rectangle(left=left, top=top, width=right-left, height=bottom-top)
                append(_candidate('image', rect, section[0]))
            continue
        text_layouts.append(table)
        if section:
            if any(len(cell) > 3000 for row in rows for cell in row) or sum(len(cell) for row in rows for cell in row) > 60000:
                continue
            append(_candidate('table', rect, section[0], table=TableContent(rows=rows)))

    for section in sections:
        label, anchor, _, blocks = section
        rect = _figure_in_question(image, section)
        if not rect or any(_overlap(rect, table.rect) > .4 for table in doc.layouts):
            continue
        middle = [b for b in blocks if rect.top <= b.location.top < rect.top + rect.height]
        flow = bool(re.search(r'转化关系|转化流程|流程图', anchor.text))
        if not flow and not _has_unread_graphic(image, rect, middle):
            continue
        append(_candidate('flow' if flow else 'image', rect, label))
    return regions, text_layouts


def visual_source_block_ids(document):
    """Only source-image OCR labels/flow lines, never stems or option prose."""
    blocks = document.get('blocks', [])
    result = set()
    for region in document.get('regions', []):
        ident = region.get('id', '')
        flow = ident.startswith('auto_flow_') or region.get('confirmed') and ident.startswith('region_flow_')
        graphic = ident.startswith('auto_image_') or region.get('confirmed') and ident.startswith('region_image_')
        if not (flow or graphic) or region.get('slot') != 'content':
            continue
        rect = region['rect']
        for block in blocks:
            loc = block.get('location')
            text = block.get('text', '')
            if not loc or _QUESTION.match(text) or _OPTION.match(text) or _ANSWER.match(text):
                continue
            if (rect['left'] <= loc['left'] and rect['top'] <= loc['top']
                    and loc['left']+loc['width'] <= rect['left']+rect['width']
                    and loc['top']+loc['height'] <= rect['top']+rect['height']
                    and (flow or len(text) <= 16)):
                result.add(block['id'])
    return result


def _strip_content_table_copies(lines, document):
    """Remove whole row-major copies of bound tables, never individual cells."""
    for region in document.get('regions', []):
        if (region.get('kind') != 'table' or region.get('slot') != 'content'
                or not str(region.get('question_label') or '').strip()
                or not (region.get('confirmed') or automatic_region(region))):
            continue
        rows = (region.get('table') or {}).get('rows', [])
        # Only a complete contiguous copy qualifies. In particular, keep OCR
        # line breaks inside cells and all formula/punctuation characters.
        cells = [cell for row in rows for cell in row if isinstance(cell, str) and cell.strip()]
        sequence = [line.strip() for cell in cells for line in cell.splitlines() if line.strip()]
        if len(cells) < 2 or sum(map(len, sequence)) < 10:
            continue
        kept, index = [], 0
        while index < len(lines):
            if [line.strip() for line in lines[index:index+len(sequence)]] == sequence:
                index += len(sequence)
            else:
                kept.append(lines[index])
                index += 1
        # A table-only model response is not a usable empty question stem.
        if any(line.strip() for line in kept):
            lines = kept
    return lines


def strip_visual_source_text(data, document, previous_document=None):
    """Remove exact source copies already preserved as visuals, not inferred text."""
    ids = visual_source_block_ids(document)
    source_lines = set()
    def comparable(text):
        return re.sub(r'\s+|\$', '', text)
    for doc in (document, previous_document or {}):
        for block in doc.get('blocks', []):
            if block['id'] in ids:
                for field in ('source', 'text'):
                    line = block.get(field, '')
                    # Tiny labels are removed from model input but not from a
                    # draft: an isolated variable can also be ordinary prose.
                    if len(comparable(line)) >= 10:
                        source_lines.add(comparable(line))
    content = data.get('content')
    if not isinstance(content, str):
        return data
    original_lines = content.splitlines()
    kept = _strip_content_table_copies(original_lines, document)
    kept = [line for line in kept if comparable(line) not in source_lines]
    cleaned = '\n'.join(kept).strip()
    return {**data, 'content': cleaned} if cleaned and kept != original_lines else data
