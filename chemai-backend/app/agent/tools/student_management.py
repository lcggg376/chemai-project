"""29 §3.3 registry; only the seven requested tools are added."""
from . import management_contracts as c
from . import diagnostics, practice_tools, plan_tools

LIMITS = {'diagnose_barrier': 2, 'show_diagnosis': 1, 'show_students': 1, 'weekly_report': 2,
          'assign_adaptive_practice': 1, 'generate_learning_plan': 5, 'send_learning_plan': 2}


def registry(Tool):
    shared = ('Teacher', 'Parent')
    teacher = ('Teacher',)
    return {
        'diagnose_barrier': Tool(c.Diagnose, c.DiagnosisResult, 2, '读取有权学生或班级的有效正式障碍诊断。学生与班级同时给出时班级限制学生范围。同名返回候选；家长只可读当前绑定孩子的安全汇总。不重算、不改成绩。', diagnostics.diagnose_barrier, personas=shared),
        'show_diagnosis': Tool(c.Diagnose, c.DiagnosisPanel, 1, '展示指定学生或班级的诊断面板及原页面入口，不创建诊断任务或修改数据。', diagnostics.show_diagnosis, personas=teacher),
        'show_students': Tool(c.Students, c.StudentsResult, 1, '无班级时列出本人任教化学班级；指定班级列学生；可按显式画像schema筛选障碍。分页不代表全班，未知不当作确诊。', diagnostics.show_students, personas=teacher),
        'weekly_report': Tool(c.Weekly, c.WeeklyResult, 2, '为一名有权学生生成不超过200字周报，默认上一完整北京时间自然周。班级仅辅助定位；家长仅自己的当前孩子。真实证据不足或模型不可用时如实说明，不推送家长报告。', diagnostics.weekly_report, personas=shared),
        'assign_adaptive_practice': Tool(c.Assign, c.AssignmentResult, 1, '为任教整班或明确学生子集准备逐生ZPD练习预览，返回审批动作或持久预览进度。仅教师确认后发布，不自动生成全部题目。', practice_tools.assign_adaptive_practice, personas=teacher, requires_confirmation=True),
        'generate_learning_plan': Tool(c.GeneratePlan, c.PlanResult, 5, '根据有权诊断和明确目标生成一名学生的七日计划草稿，可编辑核对。只生成，不推送、不启用、不布置作业。', plan_tools.generate_learning_plan, personas=teacher),
        'send_learning_plan': Tool(c.SendPlan, c.SendResult, 2, '在教师明确要求发送时，将本人已核对计划草稿当前版本推送给指定学生。持久化待启用计划并通知，学生确认后才生效；同版本重复发送复用原回执。不要因仅生成计划而自动调用。', plan_tools.send_learning_plan, personas=teacher),
    }


def validate_observation(ctx, value):
    """Replays must not reveal students/classes/exams whose permissions were revoked."""
    from fastapi import HTTPException
    from sqlalchemy import select
    from ...models import Account, ExamPaper
    from ...auth import managed_exams
    from ...student_models import StudentPlan
    from .management_access import classes, teacher_student
    from ...services.parent_access import binding
    if not value or value.get('tool') not in LIMITS:
        return value
    allowed_classes = {c.class_id for c in classes(ctx.db, ctx.user)} if ctx.user.role == 'teacher' else None
    def walk(data):
        if isinstance(data, dict):
            if data.get('student_id'):
                if ctx.user.role == 'teacher':
                    teacher_student(ctx.db, ctx.user, data['student_id'])
                else:
                    b = binding(ctx.db, ctx.user, data['student_id'])
                    run = ctx.current(allow_expired=True) if hasattr(ctx, 'current') else ctx.guard()
                    if run.scope and run.scope['student_id'] != data['student_id']:
                        raise HTTPException(404, '孩子范围已变化')
            if allowed_classes is not None and data.get('class_id') and data['class_id'] not in allowed_classes:
                raise HTTPException(404, '班级权限已失效')
            if ctx.user.role == 'teacher' and data.get('paper_id') and ctx.db.scalar(managed_exams(ctx.user).where(ExamPaper.paper_id == data['paper_id'])) is None:
                raise HTTPException(404, '考试权限已失效')
            for child in data.values():
                walk(child)
        elif isinstance(data, list):
            for child in data:
                walk(child)
    try:
        ctx.current(allow_expired=True) if hasattr(ctx, 'current') else ctx.guard()
        walk(value.get('data', {}))
        if value.get('tool') == 'assign_adaptive_practice' and value.get('data', {}).get('preview_id'):
            practice_tools.own_preview(ctx, value['data']['preview_id'])
        if value.get('tool') == 'send_learning_plan' and value.get('data', {}).get('plan_id'):
            plan = ctx.db.get(StudentPlan, value['data']['plan_id'])
            if plan is None or plan.created_by_teacher_id != ctx.user.profile_id:
                raise HTTPException(404)
            account = ctx.db.get(Account, plan.account_id)
            teacher_student(ctx.db, ctx.user, account.student_id)
        return value
    except HTTPException:
        return {'status': 'not_found', 'tool': value['tool'], 'data': {}, 'error': '原结果的授权范围已变化，请重新选择'}
