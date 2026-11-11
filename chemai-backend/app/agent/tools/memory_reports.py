"""Read formal memory, summarize owned content, preview reports without publishing."""
import asyncio
import re
from collections import Counter
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
from ...database import utcnow
from ...auth import managed_exams
from ...models import Student, Account, Diagnosis, ExamRecord, ExamPaper
from ...student_models import StudentPlan, StudentConversation, StudentMessage, StudentRun
from ...services import student_evidence, parent_evidence, agent_learning
from ...services.diagnosis import report_for, write_transaction
from .. import memory
from ..storage import root
from ..tool_models import ToolRun
from ..content_models import SessionSummary, ContentPreview
from .common import digest
from .content_access import target, generate
from .management_access import student_view, teacher_student
from .management_contracts import Target
from . import content_contracts as c

CONTENT_NAMES = {'chemistry_tutor', 'simulate_experiment', 'balance_equation', 'explain_concept', 'draw_molecule'}


def scope(ctx, student_id):
    ctx.guard()
    value = {'role': ctx.user.role, 'account_id': ctx.user.account_id, 'student_id': student_id}
    if ctx.user.role == 'parent':
        run = ctx.guard()
        value['binding'] = dict(run.scope)
    if ctx.user.role == 'teacher':
        value['teacher_id'] = ctx.user.profile_id
    return value


def cache(ctx, value, namespace):
    ctx.db.rollback()
    try:
        with memory._lock:
            # Always refresh from freshly authorized facts; never trust the cache as authority.
            asyncio.run(memory.exchange(root()/'memory.sqlite', namespace, value))
        ctx.guard()
        return 'ok'
    except (HTTPException, InterruptedError):
        raise
    except Exception:
        return 'database_fallback'


def memory_student_get(ctx, args, synchronize=True):
    student, _, error = target(ctx, args)
    if error:
        return error
    access = scope(ctx, student.student_id)
    access['memory_type'] = args.memory_type
    diagnoses = agent_learning.diagnosis_history(ctx.db, ctx.user, student.student_id)
    plans = ctx.db.scalars(select(StudentPlan).join(Account, Account.account_id == StudentPlan.account_id).where(
        Account.student_id == student.student_id, Account.role == 'student', Account.status == 'active', StudentPlan.state == 'active')
        .order_by(StudentPlan.plan_id.desc())).all()
    active = next((p for p in plans if ctx.user.role != 'teacher' or
        p.origin_kind == 'teacher' and p.created_by_teacher_id == ctx.user.profile_id or
        p.origin_kind == 'personal' and p.basis.get('teacher_id') == ctx.user.profile_id), None)
    plan = {'plan_id': active.plan_id, 'revision': active.revision, 'origin_kind': active.origin_kind,
            'title': active.content.get('title', ''), 'tasks': active.content.get('tasks', [])} if active else None
    if ctx.user.role == 'student':
        facts = student_evidence.report(ctx.db, student.student_id, 'all')
        count = sum(v['sample_count'] for v in facts['by_source'].values())
    elif ctx.user.role == 'teacher':
        count = len(agent_learning.formal_rows(ctx.db, ctx.user, student.student_id))
    else:
        count = sum(v['sample_count'] for v in parent_evidence.snapshot(ctx.db, student.student_id)['by_source'].values())
    completed = student_evidence.evidence(ctx.db, student.student_id)[2]
    if ctx.user.role == 'teacher':
        from ...practice_models import PracticeSession
        allowed = set(ctx.db.scalars(select(PracticeSession.session_id).where(PracticeSession.student_id == student.student_id,
            PracticeSession.teacher_id == ctx.user.profile_id, PracticeSession.school_id == ctx.user.school_id)))
        completed = [r for r in completed if r['session_id'] in allowed]
    value = {'student': student_view(student), 'diagnoses': diagnoses if args.memory_type != 'learning_plan' else [],
        'active_plan': plan if args.memory_type != 'diagnoses' else None,
        'profile': {'name': student.display_name, 'formal_sample_count': count, 'completed_practice_sessions': len(completed),
                    'profile_schema': 'diagnosis-four-v1', 'diagnosis_profile': diagnoses[0]['profile'] if diagnoses else None,
                    'legacy_schema': 'legacy-three-v1', 'legacy_profile': student.barrier_profile}, 'scope': access}
    value['basis_hash'] = digest(value)
    namespace = ('school', str(student.school_id), 'actor', str(ctx.user.account_id), 'student', str(student.student_id), digest(access))
    value['cache_status'] = cache(ctx, value, namespace) if synchronize else 'not_requested'
    target(ctx, args)
    return value


async def teacher_preferences(path, namespace):
    from langgraph.store.sqlite.aio import AsyncSqliteStore
    async with AsyncSqliteStore.from_conn_string(str(path)) as store:
        result = await store.aget(namespace, 'preferences')
        return result.value if result else None


def memory_teacher_get(ctx, args):
    ctx.guard()
    if ctx.user.role != 'teacher' or args.teacher_id and args.teacher_id != ctx.user.profile_id:
        raise HTTPException(404, '教师配置不存在')
    ctx.db.rollback()
    try:
        with memory._lock:
            raw = asyncio.run(teacher_preferences(root()/'memory.sqlite', ('school', str(ctx.user.school_id), 'teacher', str(ctx.user.profile_id))))
    except Exception:
        return {'state': 'unavailable', 'cache_status': 'unavailable'}
    ctx.guard()
    if not isinstance(raw, dict):
        return {'configured': False, 'cache_status': 'ok'}
    from .management_access import classes
    allowed = {str(row.class_id) for row in classes(ctx.db, ctx.user)}
    config = raw.get('class_config', {})
    safe_config = {key: {'difficulty': val['difficulty']} for key, val in config.items()
        if key in allowed and isinstance(val, dict) and val.get('difficulty') in ('easy', 'medium', 'hard', 'mixed')} if isinstance(config, dict) else {}
    return {'configured': True, 'teaching_style': raw.get('teaching_style', '')[:500] if isinstance(raw.get('teaching_style'), str) else None,
            'difficulty_preference': raw.get('difficulty_preference') if raw.get('difficulty_preference') in ('easy', 'medium', 'hard', 'mixed') else None,
            'class_config': safe_config, 'cache_status': 'ok'}


def summary_source(ctx, kind, ident, frozen=None):
    active_run = ctx.guard()
    if kind == 'student_conversation':
        if ctx.user.role != 'student' or not str(ident).isdecimal():
            raise HTTPException(404, '对话不存在')
        conv = ctx.db.get(StudentConversation, int(ident))
        if frozen is None and isinstance(active_run, StudentRun) and active_run.conversation_id != int(ident):
            raise HTTPException(404, '只能总结当前对话')
        if not conv or conv.account_id != ctx.user.account_id or conv.deleted:
            raise HTTPException(404, '对话不存在')
        rows = ctx.db.scalars(select(StudentMessage).join(StudentRun, StudentRun.run_id == StudentMessage.run_id).where(
            StudentMessage.conversation_id == conv.conversation_id, StudentRun.state == 'succeeded').order_by(StudentMessage.message_id)).all()
        values = [(str(m.message_id), m.role, m.text) for m in rows if m.text]
    else:
        run = ctx.db.get(ToolRun, str(ident))
        if ctx.user.role != 'teacher' or not run or run.account_id != ctx.user.account_id:
            raise HTTPException(404, '工具运行不存在')
        values = []
        for key, call in run.calls.items():
            if call.get('state') != 'completed' or call.get('tool') not in CONTENT_NAMES or call.get('alias_of'):
                continue
            result = call.get('result', {})
            if result.get('status') != 'ok':
                continue
            args = call.get('arguments', {})
            if args.get('target_student_id'):
                teacher_student(ctx.db, ctx.user, args['target_student_id'])
            data = result.get('data', {})
            text = str(args.get('query') or args.get('concept') or args.get('equation') or args.get('name') or '')+'\n'+str(data.get('canonical_text') or data.get('balanced_equation') or '')
            values.append((key, 'tool', text))
    if frozen is not None:
        chosen = [v for v in values if v[0] in frozen['ids']]
        if len(chosen) != len(frozen['ids']) or digest(chosen) != frozen['hash']:
            raise HTTPException(409, '摘要来源已变化')
    else:
        chosen = values[-20:]
    source = {'kind': kind, 'id': str(ident), 'ids': [v[0] for v in chosen], 'hash': digest(chosen),
              'truncated': len(values) > 20 or any(len(v[2]) > 120 for v in chosen)}
    return source, [{'role': v[1], 'text': v[2][:120]} for v in chosen]


def summarize_session(ctx, args):
    source, messages = summary_source(ctx, args.source_kind, args.source_id)
    if not messages:
        return {'state': 'insufficient_evidence', 'source_range': source}
    if args.target_student_id:
        if ctx.user.role != 'teacher':
            raise HTTPException(403, '不能指定其他学生')
        teacher_student(ctx.db, ctx.user, args.target_student_id)
    basis = digest(source)
    previous = ctx.db.scalar(select(SessionSummary).where(SessionSummary.account_id == ctx.user.account_id, SessionSummary.kind == 'summary', SessionSummary.basis_hash == basis))
    if previous:
        return read_summary(ctx, previous.content_id)
    result = generate(ctx, c.SummaryReply, '总结实际讨论，不诊断学生，不推测掌握度。正文最多200字符，topics/unresolved每条最多60字符。', {'messages': messages},
                      canonical_builder=lambda r: r['summary'])
    if any(len(x) > 60 for x in result['topics']+result['unresolved']):
        raise ValueError('摘要条目过长')
    ident = str(uuid4())
    data = c.SummaryResult.model_validate({**result, 'summary_id': ident, 'revision': 1, 'source_range': source,
            'basis_hash': basis, 'truncated': source['truncated'], 'canonical_text': result['summary']}).model_dump(mode='json')
    with write_transaction(ctx.db):
        ctx.guard(); summary_source(ctx, args.source_kind, args.source_id, source)
        previous = ctx.db.scalar(select(SessionSummary).where(SessionSummary.account_id == ctx.user.account_id, SessionSummary.kind == 'summary', SessionSummary.basis_hash == basis))
        if previous:
            return read_summary(ctx, previous.content_id)
        ctx.db.add(SessionSummary(content_id=ident, account_id=ctx.user.account_id, student_id=ctx.user.profile_id if ctx.user.role == 'student' else None,
            kind='summary', basis_hash=basis, source={**source, '_guard_policy_version': '1'}, data=data))
    return data


def read_summary(ctx, ident):
    ctx.guard()
    row = ctx.db.get(SessionSummary, ident)
    if not row or row.account_id != ctx.user.account_id:
        raise HTTPException(404, '摘要不存在')
    summary_source(ctx, row.source['kind'], row.source['id'], row.source)
    legacy = not row.source.get('_guard_policy_version')
    if legacy:
        from ..guard import obviously_unsafe
        if obviously_unsafe({key: row.data.get(key) for key in ('summary', 'topics', 'unresolved', 'canonical_text')}):
            raise HTTPException(409, '旧摘要包含需重新核查的内容')
    return {**row.data, 'legacy_unreviewed': legacy}


def weekly_facts(ctx, student, week):
    if ctx.user.role != 'student':
        return agent_learning.weekly_facts(ctx.db, ctx.user, student.student_id, week)
    start, end = parent_evidence.week_window(week)
    rows = student_evidence.evidence(ctx.db, student.student_id)[0]
    current = [r for r in rows if start <= r['time'] < end]
    prior = [r for r in rows if start-(end-start) <= r['time'] < start]
    counts = Counter(kp for r in current if not r['correct'] for kp in set(r['question'].get('knowledge_points', [])))
    facts = {'by_source': {kind: student_evidence.metric([r for r in current if r['source'] == kind]) for kind in student_evidence.SOURCES},
        'current': student_evidence.metric(current), 'previous': student_evidence.metric(prior), 'sample_count': len(current),
        'weak_points': [{'knowledge_point': k, 'error_count': n} for k, n in counts.most_common(3)]}
    return {'start': start.isoformat(), 'end_exclusive': end.isoformat(), 'as_of': utcnow().isoformat(), 'timezone': 'Asia/Shanghai'}, facts, digest([(r['key'], r['score'], r.get('revision'), r['time']) for r in rows if start-(end-start) <= r['time'] < end])


def report_data(ctx, args, kind):
    student, _, error = target(ctx, args)
    if error:
        return None, error
    access = scope(ctx, student.student_id)
    period, facts, basis = weekly_facts(ctx, student, args.week_start)
    # Revision-sensitive formal data is included in the fingerprint, not only correctness.
    if ctx.user.role == 'teacher':
        from ...services.adaptive_practice import evidence_many
        _, versions = evidence_many(ctx.db, [student.student_id], ctx.user.profile_id)
        basis = digest([basis, versions])
    if kind == 'parent_report':
        report = agent_learning.diagnosis(ctx.db, ctx.user, student)
        facts = {**facts, 'diagnosis': {k: report[k] for k in ('profile', 'legacy_profile', 'state', 'weak_points', 'as_of')}}
        basis = digest([basis, report['basis_hash']])
    source = {'student_id': student.student_id, 'week_start': period['start'][:10], 'scope': access,
              'formal_hash': basis, 'kind': kind}
    return (student, period, facts, source), None


def validate_numbers(text, facts):
    from ...services.report_validation import validate_claims
    validate_claims(text, facts)


def preview(ctx, args, kind='digest'):
    value, error = report_data(ctx, args, kind)
    if error:
        return error
    student, period, facts, source = value
    basis = digest(source)
    old = ctx.db.scalar(select(ContentPreview).where(ContentPreview.account_id == ctx.user.account_id, ContentPreview.kind == kind, ContentPreview.basis_hash == basis))
    if old:
        return read_preview(ctx, old.content_id)
    common = {'student': student_view(student), 'period': period, 'facts': facts, 'scope': source['scope'], 'basis_hash': basis,
              'component': 'parent_report_preview' if kind == 'parent_report' else 'weekly_digest'}
    if not facts['sample_count']:
        return {**common, 'state': 'insufficient_evidence', 'ai_state': 'insufficient_evidence', 'summary': '本周暂无足够正式记录，不能据此判断没有学习。'}
    try:
        result = generate(ctx, c.ReportReply,
            ('生成家长可读预览，summary不超过200字符。' if kind == 'parent_report' else '生成学习周摘要，summary不超过400字符。')+
            '只用所给正式事实，鼓励、通俗、不制造焦虑。不写原题答案、私聊、教师备注或排名。建议最多3条。无比较不能说进步；不捏造数字。',
            {'period': period, 'facts': facts, 'scope': source['scope']['role']})
        if kind == 'parent_report' and len(result['summary']) > 200:
            raise ValueError('报告摘要过长')
        validate_numbers(result['summary']+result['detail'], facts)
    except (ValueError, KeyError, TypeError):
        again, error = report_data(ctx, args, kind)
        if error or digest(again[3]) != basis:
            raise HTTPException(409, '正式依据已变化，请重新生成')
        return {**common, 'state': 'unavailable', 'ai_state': 'unavailable'}
    with write_transaction(ctx.db):
        ctx.guard()
        again, error = report_data(ctx, args, kind)
        if error or digest(again[3]) != basis:
            raise HTTPException(409, '正式依据已变化，请重新生成')
        old = ctx.db.scalar(select(ContentPreview).where(ContentPreview.account_id == ctx.user.account_id, ContentPreview.kind == kind, ContentPreview.basis_hash == basis))
        if old:
            return read_preview(ctx, old.content_id)
        ident = str(uuid4())
        data = c.ReportResult.model_validate({**common, **result, 'preview_id': ident, 'revision': 1, 'ai_state': 'ok'}).model_dump(mode='json')
        ctx.db.add(ContentPreview(content_id=ident, account_id=ctx.user.account_id, student_id=student.student_id,
            kind=kind, basis_hash=basis, source={**source, '_guard_policy_version': '1'}, data=data))
    return data


def read_preview(ctx, ident):
    ctx.guard()
    row = ctx.db.get(ContentPreview, ident)
    if not row or row.account_id != ctx.user.account_id:
        raise HTTPException(404, '预览不存在')
    args = c.Weekly(student_id=row.student_id, week_start=row.source['week_start'])
    value, error = report_data(ctx, args, row.kind)
    if error or digest(value[3]) != row.basis_hash:
        raise HTTPException(409, '正式依据已变化')
    legacy = not row.source.get('_guard_policy_version')
    if legacy:
        from ..guard import obviously_unsafe
        if obviously_unsafe({key: row.data.get(key) for key in ('summary', 'detail', 'suggestions')}):
            raise HTTPException(409, '旧报告包含需重新核查的内容')
    return {**row.data, 'legacy_unreviewed': legacy}
