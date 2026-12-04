"""Bounded private image/PDF handling. PDFium runs in a disposable subprocess."""
import base64
from ctypes import c_int
import io
import json
import math
import os
from pathlib import Path
import re
import subprocess
import sys
import uuid
from urllib.parse import urlencode

from PIL import Image, ImageOps

MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 25_000_000
MAX_PDF_TEXT_CHARS = 12000
MAX_PDF_TEXT_LINES = 400
MAX_PDF_TEXT_RESPONSE = 200000
_SUBSCRIPT_DIGITS = str.maketrans('0123456789', '₀₁₂₃₄₅₆₇₈₉')
Image.MAX_IMAGE_PIXELS = MAX_PIXELS
FORMATS = {'JPEG': ('image/jpeg', {'.jpg', '.jpeg'}), 'PNG': ('image/png', {'.png'}),
           'BMP': ('image/bmp', {'.bmp'}), 'WEBP': ('image/webp', {'.webp'})}


class MediaError(ValueError):
    pass


def root():
    path = Path(os.environ.get('OCR_STORAGE_DIR') or Path(__file__).resolve().parents[2] / 'data' / 'ocr-private').resolve()
    public_root = Path(__file__).resolve().parents[3] / 'chemai-frontend' / 'dist'
    if path.is_relative_to(public_root.resolve()):
        raise MediaError('OCR存储目录不能位于公开前端静态目录内')
    path.mkdir(parents=True, exist_ok=True)
    return path


def key(suffix):
    return uuid.uuid4().hex + suffix


def private_path(value):
    if not re.fullmatch(r'[a-f0-9]{32}\.(pdf|jpg|png|bmp|webp|json)', value or ''):
        raise MediaError('无效材料编号')
    path = (root() / value).resolve()
    if path.parent != root():
        raise MediaError('无效材料编号')
    return path


def validate_image(path, name, mime):
    try:
        with Image.open(path) as image:
            kind = image.format
            if kind not in FORMATS or Path(name).suffix.lower() not in FORMATS[kind][1]:
                raise MediaError('图片后缀与实际格式不匹配')
            actual = FORMATS[kind][0]
            if mime not in (actual, 'application/octet-stream', ''):
                raise MediaError('图片类型与内容不匹配')
            if image.width * image.height > MAX_PIXELS or image.width < 1 or image.height < 1:
                raise MediaError('图片不能超过2500万像素')
            if getattr(image, 'n_frames', 1) != 1:
                raise MediaError('请上传单帧图片，多页内容请使用PDF')
            image.verify()
        return actual
    except MediaError:
        raise
    except Exception:
        raise MediaError('图片损坏或无法解码') from None


def pdf_process(path, page=None, output=None, *, native_size=None):
    args = [sys.executable, '-m', 'app.services.ocr_media', str(path)]
    if native_size is not None:
        args.extend(['text', str(page), *map(str, native_size)])
    elif page is not None:
        args.extend([str(page), str(output)])
    try:
        result = subprocess.run(args, capture_output=True, timeout=30, check=True,
                                cwd=Path(__file__).resolve().parents[2],
                                creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
        if len(result.stdout) > (MAX_PDF_TEXT_RESPONSE if native_size is not None else 4096):
            raise ValueError()
        return json.loads(result.stdout)
    except Exception:
        raise MediaError('PDF损坏、加密、资源超限或处理超时') from None


def inspect_file(path, name, mime):
    if path.read_bytes()[:5] == b'%PDF-':
        if Path(name).suffix.lower() != '.pdf' or mime not in ('application/pdf', 'application/octet-stream', ''):
            raise MediaError('PDF后缀或类型不匹配')
        pages = pdf_process(path)['pages']
        if not 1 <= pages <= 20:
            raise MediaError('PDF必须为1至20页')
        return 'application/pdf', pages
    return validate_image(path, name, mime), 1


def preview(path, mime, number, destination):
    if mime == 'application/pdf':
        return pdf_process(path, number, destination)
    with Image.open(path) as image:
        source_size = list(image.size)
        orientation = image.getexif().get(274, 1)
        image = ImageOps.exif_transpose(image).convert('RGB')
        image.thumbnail((4096, 4096))
        image.save(destination, 'JPEG', quality=92)
        return {'original_size': source_size, 'size': list(image.size), 'orientation': orientation}


def native_pdf_text(path, number, preview_size):
    """Read privately with the same PDFium process and resource bounds as rendering."""
    try:
        return pdf_process(path, number, native_size=preview_size)['lines']
    except MediaError:
        # A missing/unusable text layer cannot stop the page's OCR.
        return []


def baidu_image(path):
    with Image.open(path) as source:
        image = source.convert('RGB')
        image.thumbnail((4096, 4096))
        if min(image.size) < 64:
            raise MediaError('识别图像最短边需至少64像素')
        for quality in (92, 82, 72, 60):
            buffer = io.BytesIO()
            image.save(buffer, format='JPEG', quality=quality)
            encoded = base64.b64encode(buffer.getvalue()).decode('ascii')
            if len(urlencode({'image': encoded}).encode()) < 3_900_000:
                return encoded, list(image.size)
        raise MediaError('识别图像编码后超限，请重新拍照或使用较小清晰图片')


def _pdf_char_box(pdfium, page, textpage, index, size):
    left, bottom, right, top = textpage.get_charbox(index)
    if not all(math.isfinite(value) for value in (left, bottom, right, top)):
        return None
    x0, y0, x1, y1 = c_int(), c_int(), c_int(), c_int()
    convert = pdfium.raw.FPDF_PageToDevice
    if not (convert(page, 0, 0, *size, 0, left, top, x0, y0)
            and convert(page, 0, 0, *size, 0, right, bottom, x1, y1)):
        return None
    if not (0 <= x0.value < x1.value <= size[0] and 0 <= y0.value < y1.value <= size[1]):
        return None
    return x0.value, y0.value, x1.value, y1.value


def _pdf_text_lines(pdfium, page, size):
    width, height = page.get_size()
    if (page.get_rotation() or not (0 < min(size) <= max(size) <= 4096)
            or min(width, height) <= 0
            or abs(size[1] * width / height - size[0]) > 2):
        return []
    textpage = page.get_textpage()
    try:
        count = textpage.count_chars()
        if not 0 < count <= MAX_PDF_TEXT_CHARS:
            return []
        lines, glyphs = [], []
        for index in range(count):
            code = pdfium.raw.FPDFText_GetUnicode(textpage, index)
            char = chr(code) if 0 < code <= 0x10ffff else '\ufffd'
            if char in ('\r', '\n'):
                _append_pdf_line(lines, glyphs)
                glyphs = []
                if len(lines) >= MAX_PDF_TEXT_LINES:
                    break
            elif char.isspace():
                glyphs.append((' ', None))
            elif char.isprintable() and char != '\ufffd' and not pdfium.raw.FPDFText_HasUnicodeMapError(textpage, index):
                glyphs.append((char, _pdf_char_box(pdfium, page, textpage, index, size)))
            else:
                glyphs.append(('\ufffd', None))
        else:
            _append_pdf_line(lines, glyphs)
        return lines
    finally:
        textpage.close()


def _append_pdf_line(lines, glyphs):
    source = ''.join(char for char, _ in glyphs)
    text = source.strip()
    if not 0 < len(text) <= 512 or any(box is None and not char.isspace() and char not in '_＿'
                                        for char, box in glyphs):
        return
    # A PDF can encode an answer rule as mapped underscores with zero-height
    # glyph boxes. Use the surrounding glyphs to locate that text line.
    boxes = [box for _, box in glyphs if box is not None]
    if not boxes:
        return
    x0, y0, x1, y1 = zip(*boxes)
    left, top, right, bottom = min(x0), min(y0), max(x1), max(y1)
    item = {'text': text, 'location': {'left': left, 'top': top, 'width': right - left, 'height': bottom - top}}
    styled = list(source)
    for match in re.finditer(r'([A-Z][a-z]?)([0-9]{1,4})(?![0-9.])', source):
        _, char_top, _, char_bottom = glyphs[match.start()][1]
        height = char_bottom - char_top
        digit_boxes = [glyphs[i][1] for i in range(match.start(2), match.end(2))]
        if all(digit_bottom-digit_top <= .8*height and digit_top-char_top >= .3*height
               and digit_bottom-char_bottom >= .1*height for _, digit_top, _, digit_bottom in digit_boxes):
            styled[match.start(2):match.end(2)] = list(match[2].translate(_SUBSCRIPT_DIGITS))
    styled_text = ''.join(styled).strip()
    if styled_text != text:
        item['styled_text'] = styled_text
    lines.append(item)


def _pdf_main():
    # One short-lived process owns all PDFium objects. No PDFium thread pool.
    if os.name != 'nt':
        import resource
        resource.setrlimit(resource.RLIMIT_AS, (768 * 1024**2, 768 * 1024**2))
    import pypdfium2 as pdfium
    with pdfium.PdfDocument(sys.argv[1]) as document:
        if document.get_version() is None or len(document) > 20:
            raise MediaError('无效PDF')
        # Encrypted documents are never accepted even when the empty password opens them.
        if pdfium.raw.FPDF_GetSecurityHandlerRevision(document.raw) >= 0:
            raise MediaError('不支持加密PDF')
        if len(sys.argv) == 2:
            print(json.dumps({'pages': len(document)}))
            return
        if sys.argv[2] == 'text':
            page = document[int(sys.argv[3])]
            try:
                print(json.dumps({'lines': _pdf_text_lines(pdfium, page, tuple(map(int, sys.argv[4:6])))}))
            finally:
                page.close()
            return
        number = int(sys.argv[2])
        page = document[number]
        try:
            width, height = page.get_size()
            if min(width, height) <= 0:
                raise MediaError('无效PDF页面')
            scale = min(2, 4096 / max(width, height), (MAX_PIXELS / (width * height)) ** .5)
            bitmap = page.render(scale=scale)
            try:
                image = bitmap.to_pil().convert('RGB')
                image.save(sys.argv[3], 'JPEG', quality=92)
                print(json.dumps({'original_size': [width, height], 'size': list(image.size), 'orientation': 1}))
            finally:
                bitmap.close()
        finally:
            page.close()


if __name__ == '__main__':
    _pdf_main()
