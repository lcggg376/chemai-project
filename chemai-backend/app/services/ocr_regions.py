"""Version-bound page region edits; no arbitrary resource paths."""
import io

from fastapi import HTTPException
from PIL import Image
from pydantic import ValidationError

from ..ocr_document import ContentDocument, Rectangle
from ..ocr_schemas import PageEdit
from .ocr_documents import page_guard
from . import ocr_media, ocr_pipeline


def save_regions(db, user, page_id, expected, regions):
    page = page_guard(db, user, page_id, expected)
    if page.content_document:
        doc = dict(page.content_document)
    else:
        geometry = page.geometry or {}
        if not page.preview_key or not geometry.get('size'):
            raise HTTPException(409, '请先准备页面预览')
        doc = ContentDocument(size=tuple(geometry['size']), text_override=page.text).model_dump(mode='json')
    from .ocr_layout import automatic_region
    previous = {r['id']: r for r in doc.get('regions', [])}
    saved = []
    for region in regions:
        value = region.model_dump(mode='json')
        old = previous.get(value['id'])
        # An adjusted automatic proposal becomes an ordinary teacher region;
        # it must be confirmed before replacing draft assets. Do not permit a
        # manually supplied automatic-looking ID to bypass that boundary.
        if automatic_region(value) and (not old or any(value.get(key) != old.get(key)
                for key in ('rect', 'question_label', 'slot', 'kind', 'table'))):
            value['id'] = 'region_' + value['id'].removeprefix('auto_')
        saved.append(value)
    doc['regions'] = saved
    try:
        validated = ContentDocument.model_validate(doc)
    except ValidationError:
        raise HTTPException(422, '图片区域超出页面或内容超限') from None
    return ocr_pipeline.edit_page(db, user, page_id, PageEdit(revision=expected, text=page.text),
                                  document=validated.model_dump(mode='json'), extract=False, regions_only=True)


def crop(db, user, page_id, region_id):
    page = page_guard(db, user, page_id)
    doc = ContentDocument.model_validate(page.content_document) if page.content_document else None
    region = next((r for r in doc.regions if r.id == region_id), None) if doc else None
    if region is None or not page.preview_key:
        raise HTTPException(404, '图片区域不存在')
    with Image.open(ocr_media.private_path(page.preview_key)) as image:
        if list(image.size) != list(doc.size):
            raise HTTPException(409, '原页坐标已变化，请重新框选')
        rect: Rectangle = region.rect
        bounds = (int(rect.left), int(rect.top), int(rect.left + rect.width), int(rect.top + rect.height))
        if bounds[2] <= bounds[0] or bounds[3] <= bounds[1]:
            raise HTTPException(422, '区域过小')
        output = io.BytesIO()
        image.crop(bounds).convert('RGB').save(output, format='PNG')
    if output.tell() > ocr_media.MAX_BYTES:
        raise HTTPException(422, '图片区域输出超限')
    return output.getvalue()
