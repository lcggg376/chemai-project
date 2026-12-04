"""Check the 24-page OCR regression against a local private snapshot.

Run from the backend directory. The replay queries SQLite in read-only mode,
uses only stored OCR responses and original media, and prints no exam text.
"""
import argparse
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

from app.services.ocr_fidelity import reconcile_pdf_ocr
from app.services.ocr_layout import suggest
from app.services.ocr_media import native_pdf_text
from app.services.ocr_metadata import source_sections
from app.services.ocr_providers import BaiduOCR


def replay_page(db, storage, page, use_native_text=False):
    evidence = db.execute('''
        SELECT result FROM ocr_evidence WHERE page_id=? AND provider='baidu:doc_analysis'
        ORDER BY evidence_id DESC LIMIT 1
    ''', (page.page_id,)).fetchone()
    if evidence is None:
        raise ValueError('The comparison page has no saved Baidu evidence.')
    result = json.loads(evidence['result'])
    preview_path = storage / page.preview_key
    doc = BaiduOCR.normalize(result['raw'], result['size'])['content_document']
    view = {**result, 'content_document': suggest(preview_path, doc)}
    if use_native_text:
        native = native_pdf_text(storage / page.storage_key, page.number, result['size'])
        view = reconcile_pdf_ocr(view, native, preview_path)
    return view


def replay(db, storage, batch_id):
    pages = [SimpleNamespace(**dict(row)) for row in db.execute('''
        SELECT p.page_id,p.file_id,p.number,p.revision,p.text,p.preview_key,f.storage_key
        FROM ocr_pages p JOIN ocr_files f ON p.file_id=f.file_id
        WHERE p.batch_id=? ORDER BY f.position,p.number
    ''', (batch_id,))]
    order = {page.page_id: i for i, page in enumerate(pages, 1)}
    files = list(dict.fromkeys(page.file_id for page in pages))
    if len(pages) != 24 or len(files) != 2:
        raise ValueError('This replay expects the two source files of the 24-page regression.')
    # Check independent handling and then model the teacher's explicit order.
    separate = source_sections(pages)
    together = source_sections(pages, [files])
    by_label = {s['label']: s for s in together.values()}
    if (len(together) != 20 or list(by_label) != [str(i) for i in range(1, 21)]
            or any(s['ambiguous'] or s['missing_page_id'] is not None for s in together.values())):
        raise ValueError('The ordered sources do not establish all 20 formal questions.')
    continuation = by_label['17']
    continued_pages = list(dict.fromkeys(order[p.page_id] for _, p, _ in continuation['entries']))
    continued_files = {p.file_id for _, p, _ in continuation['entries']}
    if len(continued_files) != 2 or len(continued_pages) < 2:
        raise ValueError('Question 17 has no verified continuation across source files.')
    views = {}
    for label in ('6', '14'):
        page = pages[order[by_label[label]['owner_page_id']] - 1]
        views[label] = replay_page(db, storage, page, use_native_text=label == '14')
    choices = [r for r in views['6']['content_document']['regions'] if r['question_label'] == '6']
    if [(r['slot'], r['kind']) for r in choices] != [(label, 'image') for label in 'ABCD']:
        raise ValueError('Question 6 lost the verified image-option mapping.')
    battery = [r for r in views['14']['content_document']['regions'] if r['question_label'] == '14']
    if len(battery) != 1 or battery[0]['kind'] != 'image' or battery[0]['slot'] != 'content':
        raise ValueError('Question 14 does not show the battery image in its stem.')
    checks = views['14']['content_document']['pdf_text_checks']
    if not any(check['status'] == 'adopted' and 'Ⅱ' in check['native_text'] for check in checks):
        raise ValueError('Question 14 lacks an aligned native numeral correction.')
    return {'pages': len(pages), 'separate_file_sections': len(separate), 'verified_questions': len(together),
            'cross_file_continuation': {'question': 17, 'pages': continued_pages},
            'question_6_image_slots': [r['slot'] for r in choices],
            'question_14': {'image_slot': battery[0]['slot'], 'native_numeral_check': True}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, required=True)
    parser.add_argument('--storage', type=Path, required=True)
    parser.add_argument('--batch-id', type=int, required=True)
    args = parser.parse_args()
    database = args.database.resolve(strict=True)
    storage = args.storage.resolve(strict=True)
    with sqlite3.connect(database.as_uri() + '?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row
        result = replay(db, storage, args.batch_id)
    print(json.dumps(result, indent=2))


if __name__ == '__main__':
    main()
