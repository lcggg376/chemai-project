"""Content generation and one real student turn per Socratic transition."""
from uuid import uuid4
from fastapi import HTTPException
from sqlalchemy import select
from ...services.diagnosis import write_transaction
from ...services.agent_equations import balance
from ..content_models import TutoringState
from ..context import resolve
from . import content_contracts as c
from .content_access import generate, persona
from .common import digest
from .management_access import teacher_student
from .chemistry import normalize
from ..teaching import stuck

STEPS = {
    'ionic_equation': ('判断可拆物质', '写成离子形式', '去除旁观离子', '检查原子和电荷守恒'),
    'stoichiometry': ('提取已知量', '选择关系或公式', '列出关系式', '计算和单位自检'),
    'redox': ('标注化合价', '找出升降', '建立电子守恒', '检查配平系数'),
    'equilibrium': ('确认平衡体系', '分析外界扰动', '建立三段式', '检验计算结果'),
    'periodic_law': ('确定元素位置', '分析原子结构', '推断性质', '解释判断依据'),
    'organic': ('识别条件和官能团', '分析转化关系', '逆推候选结构', '验证所有约束'),
    'general': ('明确问题所求', '整理已知条件', '选择解决方法', '检查自己的结果'),
}


def material(ctx, args):
    ctx.guard()
    ref = getattr(args, 'learning_context', None)
    ref = ref.model_dump() if ref else getattr(ctx, 'reference', None)
    if ctx.user.role == 'student' and ref:
        value = resolve(ctx.db, ctx.user, ref)
        return value
    if ref:
        raise HTTPException(403, '教师辅导不能引用学生私有学习会话')
    return {'problem': getattr(args, 'problem', ''), 'source': '用户提供材料，未作正式评分', 'answer_open': False}


def rendered(canonical, **data):
    return {**data, 'canonical_text': normalize(canonical)}


def source_view(value, target_id=None):
    return {key: val for key, val in {**{k: value[k] for k in ('source', 'reference', 'answer_open') if k in value},
        'target_student_id': target_id}.items() if val is not None}


def first_question(ctx, title=None):
    """Choose a teaching voice without changing the four-step state machine."""
    from .. import persona as personas
    selected = getattr(ctx, 'selected', None)
    if selected is None:
        selected = personas.snapshot('Student', personas.student_stage(ctx.db, ctx.user))
    stage = selected.style.name if selected.style else ''
    if title:
        return {'高中': f'针对“{title}”，你认为需要先明确什么条件或原理？'}.get(
                    stage, f'先看“{title}”：你能说说这一步应该关注什么吗？')
    return {'高中': '你认为这道题涉及什么原理，需要先明确哪些条件？'}.get(
                stage, '你觉得这道题主要考查什么知识点？先说说你的思路。')


def chemistry_tutor(ctx, args):
    mode = persona(ctx)
    target = getattr(args, 'target_student_id', None)
    if target:
        teacher_student(ctx.db, ctx.user, target)
    source = material(ctx, args)
    if not (args.query or args.problem or source.get('question')):
        return rendered('请先告诉我你想讨论的化学问题。', state='insufficient_evidence')
    if mode == 'Student' and source.get('question') and not source['answer_open'] and not args.student_input and not (getattr(ctx, 'teaching_context', None) or {}).get('messages'):
        question = first_question(ctx)
        return rendered(question, mode=mode, next_question=question,
                        waiting_for_student=True, source=source_view(source))
    instruction = ('Teacher模式，800字符以内教研分析：考点、教学策略和学生误区。' if mode == 'Teacher' else
                   '500字符以内启发式辅导，先回应已有思路，只给一个下一问题并等待学生自答，不代劳计算或给当前作业最终答案。')
    result = generate(ctx, c.TutorReply, instruction, {'mode': mode, 'material': source, **args.model_dump(mode='json')},
        canonical_builder=lambda r: normalize(r['text']+('\n'+r['next_question'] if r['next_question'] else '')))
    material(ctx, args)
    if target:
        teacher_student(ctx.db, ctx.user, target)
    if mode != 'Teacher' and (len(result['text']) > 500 or not result['next_question']):
        raise ValueError('辅导回复不符合引导和长度限制')
    return rendered(result['text']+('\n'+result['next_question'] if result['next_question'] else ''),
                    **result, mode=mode, waiting_for_student=mode != 'Teacher', source=source_view(source, target))


def explain_concept(ctx, args):
    source = material(ctx, args)
    result = generate(ctx, c.ConceptReply, '用通俗中文解释概念，最多两个类比/例子，一个理解检查问题。不解答当前作业，不编造教材来源。',
                      {'material': source, **args.model_dump(mode='json')},
                      canonical_builder=lambda r: normalize(r['explanation']+'\n'+'\n'.join(r['examples'])+'\n'+r['check_question']))
    material(ctx, args)
    return rendered(result['explanation']+'\n'+'\n'.join(result['examples'])+'\n'+result['check_question'], **result, source=source_view(source))


def simulate_experiment(ctx, args):
    if not args.experiment_name:
        return rendered('请提供实验名称及必要条件。', state='insufficient_evidence')
    def experiment_text(result):
        if result['clarification']:
            return normalize(result['clarification'])
        lines = ['教学模拟（非实际操作或测量）', '目的：'+result['purpose'], '仪器：'+'、'.join(result['apparatus']),
                 '步骤：'+'；'.join(result['steps']), '现象：'+'；'.join(result['observations']), '方程式：'+'；'.join(result['equations']),
                 '原理：'+result['principle'], '安全：'+result['safety']+' 请勿在家复现危险实验。', '考点：'+'、'.join(result['key_points'])]
        return normalize('\n'.join(lines))
    source = material(ctx, args)
    result = generate(ctx, c.ExperimentReply,
        '只作课堂文字模拟。给目的/仪器/步骤/现象/方程式/原理/安全/考点。条件不明时只在clarification提出一个澄清问题，其余字段留空，不预设反应。不声称测量或实际执行；危险实验必须提示不在家复现。所有字符串合计不超过2000字符。',
        {**args.model_dump(), 'material': source}, canonical_builder=experiment_text)
    material(ctx, args)
    if result['clarification']:
        return rendered(result['clarification'], **result, state='insufficient_evidence', waiting_for_student=True)
    import json
    if len(json.dumps(result, ensure_ascii=False)) > 2500:
        raise ValueError('实验说明超出长度')
    return rendered(experiment_text(result), **result, teaching_simulation=True)


def balance_equation(ctx, args):
    ctx.guard()
    return balance(args.equation)


def draw_molecule(ctx, args):
    if args.formula == 'C2H6O' and not args.name and not args.structure:
        return rendered('请确认是乙醇、二甲醚，还是其他指定结构；仅分子式不能确定连接方式。',
                        state='needs_selection', formula=args.formula, ambiguities=['乙醇', '二甲醚'])
    source = material(ctx, args)
    result = generate(ctx, c.MoleculeReply,
        '只给文字结构，不生成图片/文件/3D。核对名称与分子式，存在异构或冲突放入ambiguities并请求确认，不任意选结构；原子连接说明未经专业结构工具验证。',
        {**args.model_dump(), 'material': source},
        canonical_builder=lambda r: normalize(r['description']+'\n模型生成的文字描述，连接结构待核对。'))
    material(ctx, args)
    if args.formula and result['formula'] != args.formula or args.name and result['name'] != args.name:
        raise ValueError('分子名称/式不一致')
    return rendered(result['description']+'\n模型生成的文字描述，连接结构待核对。', **result,
                    state='needs_selection' if result['ambiguities'] else 'ready', needs_review=True,
                    warnings=['仅文字描述，未做分子结构计算验证'])


def step_by_step_solve(ctx, args):
    run, message = ctx.turn()
    source = material(ctx, args)
    problem = args.problem or args.equation or args.query or source.get('question', {}).get('content', '')
    previous = ctx.db.get(TutoringState, args.tutoring_id) if args.tutoring_id else None
    if args.tutoring_id and (not previous or previous.account_id != ctx.user.account_id or previous.conversation_id != run.conversation_id):
        raise HTTPException(404, '辅导状态不存在')
    if previous and not problem:
        problem = previous.data['material']['problem']
    if not problem:
        return rendered('请先提供题干或方程式，再告诉我你已有的思路。', state='insufficient_evidence')
    subject = previous.subject if previous else args.subject
    value = {'problem': problem, 'context': source.get('reference'), 'question': source.get('question')}
    # Draft text is student input, not part of immutable question identity.
    if value['context']:
        value['context'] = {k: v for k, v in value['context'].items() if k != 'draft'}
    hashed = digest(value)
    if previous and previous.material_hash != hashed:
        raise HTTPException(409, '题目或引用已变化，请重新开始辅导')
    row = previous or ctx.db.scalar(select(TutoringState).where(TutoringState.account_id == ctx.user.account_id,
        TutoringState.conversation_id == run.conversation_id, TutoringState.material_hash == hashed, TutoringState.subject == subject))
    if row and row.last_message_id == message.message_id:
        return row.data['result']
    if row and args.expected_revision != row.revision:
        raise HTTPException(409, '请读取当前辅导版本后继续')
    if row and row.data['result'].get('completed'):
        return row.data['result']
    step, revision = (row.step, row.revision) if row else (1, 0)
    hint_level = row.data.get('hint_level', 0) if row else 0
    feedback, completed = '', False
    if row:
        if not args.student_input or args.student_input not in message.text:
            return row.data['result']
        needs_help = stuck(message.text)
        hint_level = min(3, hint_level + 1) if needs_help else hint_level
        def step_text(r):
            # The model cannot mark an explicit request for help as completion.
            if needs_help:
                r['advance'] = False
                if not r['next_question']:
                    r['next_question'] = '这一步的规则中，你想先弄懂哪一点？'
            return normalize((r['feedback']+'\n' if r['feedback'] else '')+
                ('这一轮辅导已完成自检。' if step == 4 and r['advance'] else r['next_question'] or '请说说你卡住的地方？'))
        response = generate(ctx, c.StepReply,
            '检查学生在当前步骤的真实输入，仅反馈不代算；回答足以继续时advance=true，否则false。next_question只能是一个启发问题，不能给最终答案。needs_help=true时不得推进；依据hint_level和previous_hint补充规则或更具体示范，不重复提问。',
            {'material': value, 'step': step, 'title': STEPS[subject][step-1], 'student_input': message.text,
             'needs_help': needs_help, 'hint_level': hint_level, 'previous_hint': row.data['result'].get('canonical_text', '')},
            canonical_builder=step_text)
        feedback = response['feedback']
        completed = step == 4 and response['advance']
        step = min(4, step+1) if response['advance'] else step
        question = '' if completed else response['next_question']
    else:
        question = first_question(ctx, STEPS[subject][0])
    ident = row.tutoring_id if row else str(uuid4())
    result = c.StepResult.model_validate(rendered((feedback+'\n' if feedback else '')+(question or '这一轮辅导已完成自检。'),
        tutoring_id=ident, revision=revision+1, subject=subject, step=step, title=STEPS[subject][step-1],
        feedback=feedback, next_question=question, waiting_for_student=not completed, completed=completed,
        source={'material_hash':hashed, 'reference':value['context']})).model_dump(mode='json')
    with write_transaction(ctx.db):
        ctx.guard(); material(ctx, args)
        current = ctx.db.get(TutoringState, ident)
        if current and current.last_message_id == message.message_id:
            return current.data['result']
        if current and current.revision != revision:
            raise HTTPException(409, '辅导状态已变化')
        if not current:
            current = TutoringState(tutoring_id=ident, account_id=ctx.user.account_id, conversation_id=run.conversation_id,
                material_hash=hashed, subject=subject, last_message_id=message.message_id, data={})
            ctx.db.add(current)
        current.revision, current.step, current.last_message_id = revision+1, step, message.message_id
        current.data = {'material': value, 'result': result, 'hint_level': hint_level}
    return result


def read_state(ctx, ident):
    from ...student_models import StudentConversation
    ctx.guard()
    state = ctx.db.get(TutoringState, ident)
    if ctx.user.role != 'student' or not state or state.account_id != ctx.user.account_id:
        raise HTTPException(404, '辅导状态不存在')
    conv = ctx.db.get(StudentConversation, state.conversation_id)
    if not conv or conv.deleted:
        raise HTTPException(404, '对话不存在')
    ref = state.data['material'].get('context')
    if ref:
        resolve(ctx.db, ctx.user, ref)
    return state.data['result']
