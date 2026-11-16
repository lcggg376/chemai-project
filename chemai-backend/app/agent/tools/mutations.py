"""Prepare immutable action previews; only the authenticated confirm API commits."""
from datetime import timedelta
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
from ...models import ExamBank, ExamBankQuestion, ExamBankShare, Question
from ...auth import owned_banks
from ...banks import bank_for_write, add_members, delete_bank_folder
from ...question_contracts import SaveData
from ...services.question_authoring import assign, run_audit
from ...database import utcnow
from ...services.diagnosis import write_transaction
from ..tool_models import ToolAction, ToolRun
from .common import digest, own_draft, owned_question, question_data, identity
from .authoring import bank_view


def bank_snapshot(ctx, bank):
    return {'bank_id': bank.bank_id, 'name': bank.name, 'description': bank.description,
            'is_system': bank.is_system, 'order_version': bank.order_version,
            'members': list(ctx.db.scalars(select(ExamBankQuestion.question_id).where(
                ExamBankQuestion.bank_id == bank.bank_id).order_by(ExamBankQuestion.question_id))),
            'shares': list(ctx.db.scalars(select(ExamBankShare.teacher_id).where(
                ExamBankShare.bank_id == bank.bank_id).order_by(ExamBankShare.teacher_id)))}


def save_snapshot(ctx, payload):
    target = bank_snapshot(ctx, bank_for_write(ctx.db, ctx.user, payload['bank_id'])) if payload.get('bank_id') else None
    if target is None:
        # Newly appearing same-name objects invalidate the earlier create intent.
        matches = list(ctx.db.scalars(owned_banks(ctx.user).where(ExamBank.name == payload['bank_name'])))
        if matches:
            raise HTTPException(409, '同名题库已出现，请重新选择')
    drafts = []
    for ref in payload['drafts']:
        d = own_draft(ctx, ref['draft_id'])
        if d.revision != ref['revision'] or digest(d.data) != d.content_hash:
            raise HTTPException(409, '草稿版本已变化，请重新核对')
        drafts.append({'draft_id': d.draft_id, 'revision': d.revision, 'hash': d.content_hash,
                       'audit': d.audit, 'saved_question_id': d.question_id})
        if d.question_id:
            owned_question(ctx, d.question_id)
    questions = [{'question_id': i, 'data': question_data(owned_question(ctx, i))} for i in payload['question_ids']]
    return {'bank': target, 'drafts': drafts, 'questions': questions}


def new_action(ctx, kind, payload, snapshot, preview):
    row = ToolAction(action_id=str(uuid4()), account_id=ctx.user.account_id, run_id=ctx.run_id,
                     kind=kind, payload={**payload, '_preview': preview}, fingerprint=digest(snapshot), expires_at=utcnow()+timedelta(minutes=15))
    ctx.db.add(row)
    ctx.db.flush()
    return {'action_id': row.action_id, 'state': 'pending', 'preview': preview, 'expires_at': row.expires_at.isoformat()}


def prepare_save(ctx, args):
    with write_transaction(ctx.db):
        ctx.guard()
        payload = args.model_dump(mode='json')
        if not args.bank_id:
            matches = ctx.db.scalars(owned_banks(ctx.user).where(ExamBank.name == args.bank_name)).all()
            if len(matches) > 1:
                return {'state': 'needs_selection', 'candidates': [bank_view(ctx, b) for b in matches]}
            if matches:
                payload['bank_id'] = matches[0].bank_id
            elif not args.create_bank:
                raise HTTPException(404, '未找到题库；新建须明确create_bank和bank_name')
        snap = save_snapshot(ctx, payload)
        if any(d['audit']['overall'] == 'blocked' for d in snap['drafts']):
            raise HTTPException(409, '草稿审核blocked，修改后再保存')
        return new_action(ctx, 'save_to_bank', payload, snap, {'target': snap['bank'] or {'new_bank_name': args.bank_name},
            'drafts': [{'draft_id': r['draft_id'], 'revision': r['revision'], 'question': own_draft(ctx, r['draft_id']).data,
                        'audit_report': own_draft(ctx, r['draft_id']).audit} for r in snap['drafts']],
            'question_ids': args.question_ids, 'requires_teacher_review': True})


def prepare_delete(ctx, args):
    with write_transaction(ctx.db):
        ctx.guard()
        bank = bank_for_write(ctx.db, ctx.user, args.bank_id)
        if bank.is_system:
            raise HTTPException(409, '系统预设题库不能删除')
        snap = bank_snapshot(ctx, bank)
        return new_action(ctx, 'delete_bank', args.model_dump(), snap,
                          {**bank_view(ctx, bank), 'shared_with_count': len(snap['shares']),
                           'message': '仅删除文件夹及成员/分享关联；题目实体及考试、学习引用保留。'})


def confirm(ctx, action_id, data):
    with write_transaction(ctx.db):
        identity(ctx.db, ctx.user)
        row = ctx.db.get(ToolAction, action_id)
        if row is None or row.account_id != ctx.user.account_id:
            raise HTTPException(404, '动作不存在')
        run = ctx.db.get(ToolRun, row.run_id)
        if run.auth_version != ctx.user.token_version:
            raise HTTPException(409, '动作所属登录已失效')
        if row.kind == 'assign_adaptive_practice':
            from .practice_tools import own_preview, confirm_inside
            own_preview(ctx, row.payload['preview_id'])
            if row.state in ('succeeded', 'cancelled'):
                return {'action_id': action_id, 'state': row.state, 'receipt': row.receipt}
            if row.expires_at <= utcnow():
                raise HTTPException(409, '确认动作已过期')
            if not data.approve:
                row.state = 'cancelled'
                return {'action_id': action_id, 'state': 'cancelled', 'receipt': None}
            return confirm_inside(ctx, row)
        if row.state in ('succeeded', 'cancelled'):
            return {'action_id': action_id, 'state': row.state, 'receipt': row.receipt}
        if row.expires_at <= utcnow():
            raise HTTPException(409, '确认动作已过期，请重新准备')
        if not data.approve:
            row.state = 'cancelled'
            return {'action_id': action_id, 'state': 'cancelled', 'receipt': None}
        payload = row.payload
        snap = save_snapshot(ctx, payload) if row.kind == 'save_to_bank' else bank_snapshot(ctx, bank_for_write(ctx.db, ctx.user, payload['bank_id']))
        if digest(snap) != row.fingerprint:
            raise HTTPException(409, '内容或目标题库范围已变化，请重新核对')
        if row.kind == 'delete_bank':
            bank = bank_for_write(ctx.db, ctx.user, payload['bank_id'])
            delete_bank_folder(ctx.db, bank)
            receipt = {'deleted_bank_id': payload['bank_id'], 'questions_preserved': True}
        else:
            bank = bank_for_write(ctx.db, ctx.user, payload['bank_id']) if payload.get('bank_id') else ExamBank(
                name=payload['bank_name'], description=payload['description'],
                teacher_id=ctx.user.profile_id, school_id=ctx.user.school_id)
            ctx.db.add(bank)
            ctx.db.flush()
            ids = list(payload['question_ids'])
            for ref in payload['drafts']:
                d = own_draft(ctx, ref['draft_id'])
                report = run_audit(d.data['content'], d.data['analysis'])
                if report['overall'] == 'blocked' or (report['overall'] == 'warning' and not data.reviewed_warning):
                    raise HTTPException(409, '被拦截内容不可入库；warning须教师明确人工复核')
                if d.question_id:
                    ids.append(d.question_id)
                    continue
                q = Question(teacher_id=ctx.user.profile_id, school_id=ctx.user.school_id, source='ai')
                assign(q, SaveData(**d.data, bank_id=bank.bank_id, confirm_review=data.reviewed_warning), ctx.db)
                ctx.db.add(q)
                ctx.db.flush()
                d.question_id = q.question_id
                ids.append(q.question_id)
            ids = list(dict.fromkeys(ids))
            add_members(ctx.db, bank, ids)
            receipt = {'bank_id': bank.bank_id, 'question_ids': ids, 'saved': True, 'path': '/exam-banks',
                       'index_state': 'pending_on_next_search'}
        row.state, row.receipt = 'succeeded', receipt
        ctx.db.flush()
    # Best effort indexing is independent of the committed business receipt.
    if row.kind == 'save_to_bank':
        from .retrieval import semantic
        try:
            ctx.run_id = row.run_id
            rows = [{'question_id': i, **question_data(owned_question(ctx, i))} for i in receipt['question_ids']]
            _, state = semantic(ctx, rows, bank.name, len(rows))
            receipt = {**receipt, 'index_state': state}
            with write_transaction(ctx.db):
                identity(ctx.db, ctx.user)
                saved = ctx.db.get(ToolAction, action_id)
                saved.receipt = receipt
        except Exception:
            ctx.db.rollback()
            # Saving has succeeded even if an optional index could not be updated.
    return {'action_id': action_id, 'state': 'succeeded', 'receipt': receipt}
