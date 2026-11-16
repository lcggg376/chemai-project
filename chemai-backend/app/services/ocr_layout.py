"""Finite raster grid suggestions. Every suggested layout needs human review."""
from PIL import Image
from ..ocr_document import ContentDocument, TableLayout, TableCell, Rectangle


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
        layouts = []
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
    return ContentDocument.model_validate(doc.model_dump()).model_dump(mode='json')
