"""Teacher-only facades; grading and publication remain human action cards."""
import re
from uuid import uuid5, NAMESPACE_URL
from sqlalchemy import select
from fastapi import HTTPException
from ...ocr_models import OCRPage, OCREvidence, OCRSheet, OCRAnswerDraft
from ...ocr_schemas import Command
from ...services import ocr_pipeline, ocr_agent
from ...services.ocr_common import batch_guard, version
from ...services.ocr_content import progress
from ...audit import atoms
from .content_access import source_key
from .common import digest


def batch(ctx, ident, mutate=False):
    ctx.guard()
    row = batch_guard(ctx.db, ctx.user, ident, mutate)
    if row.purpose != 'answer_sheet':
        raise HTTPException(409, '请选择答题卡批次')
    return row


def view(ctx, ident):
    row = batch(ctx, ident)
    data = progress(ctx.db, ctx.user, ident)
    data['batch_status'] = data.pop('status'); data.pop('saved'); data.pop('total')
    data['state'] = 'failed' if row.cancelled else 'preparing' if any(j['state'] in ('pending', 'running') for j in data['jobs']) else 'failed' if data['counts'].get('failed') else 'ready'
    if row.cancelled:
        data['code'] = 'cancelled'
    return data


def scan_answer_sheet(ctx, args):
    batch(ctx, args.batch_id)
    if args.operation == 'start':
        ocr_pipeline.recognize(ctx.db, ctx.user, args.batch_id,
            Command(revision=args.expected_revision, request_key='agent:'+digest(source_key(ctx))))
    return view(ctx, args.batch_id)


def prepare(ctx, args, kind):
    row = batch(ctx, args.batch_id, True)
    action_id = str(uuid5(NAMESPACE_URL, f'ocr:{ctx.user.account_id}:{source_key(ctx)}:{kind}'))
    action = ocr_agent.prepare_action(ctx.db, ctx.user, row.batch_id, args.expected_revision,
        [s.model_dump(mode='json') for s in args.sheets], kind, action_id=action_id)
    return {**view(ctx, row.batch_id), 'state': 'pending', 'action': action,
        'frozen_scope': action['scope'], 'ready_to_confirm': True}


def grade_handwriting(ctx, args):
    if args.operation == 'prepare':
        return prepare(ctx, args, 'grade')
    row = batch(ctx, args.batch_id)
    summary = {'drafts': 0, 'suggested': 0, 'confirmed': 0, 'manual_required': 0}
    for answer in ctx.db.scalars(select(OCRAnswerDraft).join(OCRSheet).where(OCRSheet.batch_id == row.batch_id)):
        summary['drafts'] += 1
        summary['suggested'] += bool(answer.suggestion)
        summary['confirmed'] += bool(answer.confirmed)
        summary['manual_required'] += bool(answer.suggestion and answer.suggestion.get('state') == 'manual_required')
    return {**view(ctx, row.batch_id), 'suggestion_summary': summary}


def save_grading_results(ctx, args):
    return prepare(ctx, args, 'save')


FORMULA = re.compile(r'(?<![A-Za-z])(?:[A-Z][a-z]?(?:[0-9₀-₉]+)?|\([A-Za-z0-9₀-₉]+\)[0-9₀-₉]*)+(?:\^?[0-9]*[+\-⁺−⁻])?(?![A-Za-z])')


def extract_formula(ctx, args):
    ctx.guard()
    page = ctx.db.get(OCRPage, args.page_id)
    if not page:
        raise HTTPException(404, '页面不存在')
    batch_guard(ctx.db, ctx.user, page.batch_id)
    version(page, args.expected_revision)
    if not page.provider and not page.text:
        return {'page_id': page.page_id, 'revision': page.revision, 'state': 'insufficient_evidence', 'code': 'ocr_not_ready'}
    evidence = ctx.db.scalar(select(OCREvidence).where(OCREvidence.page_id == page.page_id).order_by(OCREvidence.evidence_id.desc()).limit(1))
    lines = evidence.result.get('lines', []) if evidence and evidence.result.get('text') == page.text else []
    values = []
    for match in FORMULA.finditer(page.text):
        original = match[0]
        plain = original.translate(str.maketrans('₀₁₂₃₄₅₆₇₈₉', '0123456789'))
        try:
            atoms(plain)
            parseable = True
        except ValueError:
            parseable = False
        if not parseable and not re.search(r'[0-9₀-₉⁺⁻]', original):
            continue
        observed = next((line for line in lines if original in line.get('text', '')), None)
        latex = re.sub(r'\d+', lambda m: '_{'+m[0]+'}', plain) if parseable else None
        values.append({'original': original, 'latex': latex, 'snippet': page.text[max(0, match.start()-30):match.end()+30],
            'source': {'page_id': page.page_id, 'revision': page.revision, 'provider': page.provider,
                       'offset': match.start(), 'location': observed.get('location') if observed else None,
                       'confidence': observed.get('confidence') if observed else None}, 'needs_review': bool(page.needs_review or not parseable or not observed)})
    return {'page_id': page.page_id, 'revision': page.revision, 'formulas': values[args.offset:args.offset+args.limit],
        'total': len(values), 'offset': args.offset, 'limit': args.limit,
        'next_offset': args.offset+args.limit if args.offset+args.limit < len(values) else None,
        'source': {'page_id': page.page_id, 'revision': page.revision, 'provider': page.provider}, 'needs_review': bool(page.needs_review),
        'code': None if values else 'no_formulas'}
