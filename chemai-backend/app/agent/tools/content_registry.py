"""15 requested/reconciled contracts, shared by persona adapters."""
from fastapi import HTTPException
from . import content_contracts as c, tutoring as t, memory_reports as m, ocr_tools as o
from .content_access import student_context

ALL = ('Teacher', 'Tutor', 'Student', 'Parent')
LEARN = ('Teacher', 'Tutor', 'Student')
TEACH = ('Teacher',)
TITLES = {'chemistry_tutor': '化学辅导', 'simulate_experiment': '实验模拟', 'balance_equation': '方程式配平',
          'explain_concept': '概念解释', 'draw_molecule': '分子结构文字', 'step_by_step_solve': '分步解题',
          'scan_answer_sheet': '扫描答题卡', 'grade_handwriting': '手写答案建议批改', 'extract_formula': '提取化学公式',
          'save_grading_results': '保存正式批改结果', 'summarize_session': '辅导总结', 'memory_student_get': '学生记忆',
          'memory_teacher_get': '教师偏好', 'generate_parent_report': '家长报告预览', 'weekly_digest': '每周学习摘要'}
# schema, output, limit, roles, description, handler, human confirmation
TOOLS = {
    'chemistry_tutor': (c.TeacherTutorInput, c.TextResult, 3, LEARN, '化学辅导：教师800字教研，学生500字启发；只给一个下一问题，不写成绩。', t.chemistry_tutor, False),
    'simulate_experiment': (c.Experiment, c.ExperimentResult, 2, ('Student', 'Tutor'), '课堂实验文字模拟，含目的/仪器/步骤/现象/方程式/原理/安全/考点，非实际操作。', t.simulate_experiment, False),
    'balance_equation': (c.Equation, c.EquationResult, 3, ('Teacher', 'Tutor'), '配平完整中性分子方程式，精确元素守恒和四维审核；离子/复杂结构需核对。', t.balance_equation, False),
    'explain_concept': (c.Concept, c.ConceptResult, 5, LEARN, '通俗解释化学概念，最多两例及一个检查问题，不提供当前作业完整解答。', t.explain_concept, False),
    'draw_molecule': (c.Molecule, c.MoleculeResult, 3, LEARN, '提供分子结构文字描述；异构歧义先确认，不生成图片或3D，连接描述待核对。', t.draw_molecule, False),
    'step_by_step_solve': (c.Step, c.StepResult, 5, ('Student',), '苏格拉底四步引导。用服务端辅导标识/版本，每个真实学生回合至多推进一步，不能代算。', t.step_by_step_solve, False),
    'scan_answer_sheet': (c.Scan, c.OCRResult, 3, TEACH, '读取本人已上传答题卡进度；明确start及版本才识别，不能把识别当作已保存成绩。', o.scan_answer_sheet, False),
    'grade_handwriting': (c.Grade, c.OCRResult, 2, TEACH, '读取建议批改状态或prepare明确所选作答的教师确认卡，确认后才派发批改任务。', o.grade_handwriting, True),
    'extract_formula': (c.Formula, c.FormulaResult, 3, TEACH, '从本人当前版本OCR页提取有原文证据的化学公式，不补答案、不自动重做付费识别。', o.extract_formula, False),
    'save_grading_results': (c.SaveGrades, c.OCRResult, 2, TEACH, '为逐题核对完的明确作答准备正式保存卡，教师点击确认后才入库并触发诊断。', o.save_grading_results, True),
    'summarize_session': (c.Summary, c.SummaryResult, 2, LEARN, '总结本人成功对话/辅导观察，最多200字且标明来源范围；绝不写学生画像。', m.summarize_session, False),
    'memory_student_get': (c.Memory, c.MemoryResult, 1, ALL, '只读有权学生最近5条有效诊断和当前活动计划，正式数据为准，不执行诊断或写画像。', m.memory_student_get, False),
    'memory_teacher_get': (c.TeacherMemory, c.TeacherMemoryResult, 1, TEACH, '只读当前教师已保存偏好，无配置如实返回，不从聊天创建偏好。', m.memory_teacher_get, False),
    'generate_parent_report': (c.Weekly, c.ReportResult, 5, TEACH, '生成单个任教学生家长可读报告预览，鼓励通俗，只用有权正式事实，不发送或发布通知。', lambda ctx, a: m.preview(ctx, a, 'parent_report'), False),
    'weekly_digest': (c.Weekly, c.ReportResult, 2, ('Teacher', 'Student', 'Parent'), '上一完整北京时间周的单生正式学习摘要，最多400字，按角色投影，不自动推送。', m.preview, False),
}


def teacher_group(Tool):
    return {name: Tool(schema, output, limit, desc, handler, personas=roles, requires_confirmation=confirm)
            for name, (schema, output, limit, roles, desc, handler, confirm) in TOOLS.items()}


def student_group(Tool):
    def adapt(handler, output):
        def call(db, user, args, current, model):
            return output.model_validate(handler(student_context(db, user, current, model), args)).model_dump(mode='json')
        return call
    return {name: Tool(c.TutorInput if name == 'chemistry_tutor' else schema, TITLES[name], desc, adapt(handler, output))
            for name, (schema, output, limit, roles, desc, handler, confirm) in TOOLS.items() if 'Student' in roles}


def visible(ctx, name, value):
    if name not in TOOLS or not value:
        return value
    try:
        ctx.guard()
        source = value.get('source', {})
        if isinstance(source, dict) and source.get('target_student_id'):
            from .management_access import teacher_student
            teacher_student(ctx.db, ctx.user, source['target_student_id'])
        if ctx.user.role == 'student' and isinstance(source, dict) and source.get('reference'):
            from ..context import resolve
            resolve(ctx.db, ctx.user, source['reference'])
        if value.get('summary_id'):
            m.read_summary(ctx, value['summary_id'])
        if value.get('preview_id'):
            m.read_preview(ctx, value['preview_id'])
        if value.get('batch_id'):
            batch = o.batch(ctx, value['batch_id'])
            if value.get('revision') is not None and batch.revision != value['revision']:
                return None
        if value.get('page_id'):
            o.extract_formula(ctx, c.Formula(page_id=value['page_id'], expected_revision=value['revision'], limit=1))
        if value.get('student') and value['student'].get('student_id'):
            from .content_access import target
            _, _, error = target(ctx, c.Target(student_id=value['student']['student_id']))
            if error:
                raise HTTPException(404)
            if name == 'memory_student_get' and value.get('basis_hash'):
                args = c.Memory(student_id=value['student']['student_id'], memory_type=value.get('scope', {}).get('memory_type', 'all'))
                fresh = m.memory_student_get(ctx, args, synchronize=False)
                if fresh.get('basis_hash') != value['basis_hash']:
                    return None
        if value.get('tutoring_id'):
            from .tutoring import read_state
            read_state(ctx, value['tutoring_id'])
        return value
    except (HTTPException, InterruptedError):
        return None
