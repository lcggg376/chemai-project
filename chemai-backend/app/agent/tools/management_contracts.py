"""Strict contracts for 29 §3.3; trusted actors and approval stay outside model args."""
from typing import Literal
from pydantic import Field, model_validator
from .contracts import Strict, ID, Tag, Ref
from ...student_schemas import PlanContent


class Page(Strict):
    offset: int = Field(default=0, ge=0, le=2**31-1, strict=True)
    limit: int = Field(default=20, ge=1, le=100, strict=True)


class Target(Page):
    student_id: ID | None = None
    student_name: str = Field(default='', max_length=100)
    class_id: ID | None = None
    class_name: str = Field(default='', max_length=100)


class Diagnose(Target):
    paper_id: ID | None = None


class Students(Target):
    query: str = Field(default='', max_length=100)
    profile_schema: Literal['legacy-three-v1', 'diagnosis-four-v1'] = 'diagnosis-four-v1'
    barrier_filter: Literal['concept', 'reading', 'expression', 'calculation', 'forgetting', 'unknown', 'mixed', 'stale'] | None = None

    @model_validator(mode='after')
    def dimension(self):
        if self.barrier_filter in ('calculation', 'forgetting') and self.profile_schema == 'legacy-three-v1':
            raise ValueError('四类错因不能放入旧三维过滤')
        if self.barrier_filter == 'expression' and self.profile_schema != 'legacy-three-v1':
            raise ValueError('expression仅属于旧三维')
        return self


class Weekly(Target):
    week_start: str | None = Field(default=None, pattern=r'^\d{4}-\d{2}-\d{2}$')


class Assign(Target):
    student_ids: list[ID] = Field(default_factory=list)
    knowledge_points: list[Tag] = Field(min_length=1, max_length=20)
    question_count: int = Field(default=10, ge=1, le=20, strict=True)
    question_types: list[Literal['choice', 'fill_blank', 'calculation', 'experiment']] = Field(default_factory=lambda: ['choice'], min_length=1, max_length=4)

    @model_validator(mode='after')
    def canonical(self):
        self.student_ids = sorted(set(self.student_ids))
        self.knowledge_points = list(dict.fromkeys(self.knowledge_points))
        self.question_types = list(dict.fromkeys(self.question_types))
        return self


class GeneratePlan(Target):
    knowledge_points: list[Tag] = Field(default_factory=list, max_length=20)


class SendPlan(Strict):
    student_id: ID
    plan_draft_id: Ref
    expected_revision: int = Field(ge=1, strict=True)


class EditPlan(Strict):
    expected_revision: int = Field(ge=1, strict=True)
    plan_data: PlanContent


class ClassView(Strict):
    class_id: int
    name: str
    grade_name: str = ''


class StudentView(Strict):
    student_id: int
    name: str
    class_id: int
    class_name: str


class QueryResult(Strict):
    state: Literal['ready', 'needs_selection', 'not_found', 'insufficient_evidence', 'unavailable', 'preparing', 'pending', 'draft', 'active', 'archived', 'failed'] = 'ready'
    code: str | None = None
    candidates: list[ClassView | StudentView] = Field(default_factory=list)
    total: int = 0
    offset: int = 0
    limit: int = 20
    next_offset: int | None = None


class DiagnosisData(Strict):
    student: StudentView
    profile_schema: Literal['diagnosis-four-v1'] = 'diagnosis-four-v1'
    profile: dict[str, float] | None = None
    legacy_profile: dict[str, float] | None = None
    legacy_schema: Literal['legacy-three-v1'] = 'legacy-three-v1'
    legacy_origin: str = '历史画像，不代表当前考试错因'
    dominant_reason: str | None = None
    weak_points: list[dict] = Field(default_factory=list)
    evidence_count: int = 0
    record_id: int | None = None
    paper_id: int | None = None
    as_of: str | None = None
    state: Literal['ready', 'unknown', 'mixed', 'stale', 'pending'] = 'unknown'
    basis_hash: str


class DiagnosisResult(QueryResult):
    mode: Literal['student', 'class'] | None = None
    report: DiagnosisData | None = None
    classroom: ClassView | None = None
    items: list[DiagnosisData] = Field(default_factory=list)
    coverage: dict[str, int] = Field(default_factory=dict)
    distributions: dict[str, dict[str, int]] = Field(default_factory=dict)
    basis: dict = Field(default_factory=dict)


class DiagnosisPanel(DiagnosisResult):
    component: Literal['diagnosis_panel'] = 'diagnosis_panel'
    path: Literal['/diagnosis'] = '/diagnosis'
    params: dict = Field(default_factory=dict)


class StudentSummary(StudentView):
    profile_schema: str = 'diagnosis-four-v1'
    dominant_reason: str | None = None
    evidence_state: str = 'unknown'


class StudentsResult(QueryResult):
    mode: Literal['classes', 'students', 'filtered'] = 'classes'
    items: list[ClassView | StudentSummary] = Field(default_factory=list)
    class_total: int = 0
    filtered_total: int = 0
    component: Literal['student_list'] = 'student_list'


class WeeklyResult(QueryResult):
    student: StudentView | None = None
    period: dict[str, str] = Field(default_factory=dict)
    facts: dict = Field(default_factory=dict)
    text: str = Field(default='', max_length=200)
    summary_status: Literal['ok', 'unavailable', 'insufficient_evidence'] = 'insufficient_evidence'
    basis_hash: str | None = None
    component: Literal['weekly_report'] = 'weekly_report'


class AssignmentResult(QueryResult):
    preview_id: str | None = None
    recipient_count: int = 0
    completed_count: int = 0
    students: list[dict] = Field(default_factory=list)
    config: dict = Field(default_factory=dict)
    action_id: str | None = None
    expires_at: str | None = None
    detail_path: str | None = None
    notice: str = '仅发布后才建立任务；实际开始按最新正式证据计算ZPD并审核题目。'


class PlanResult(QueryResult):
    plan_draft_id: str | None = None
    revision: int | None = None
    student: StudentView | None = None
    teacher_name: str = ''
    plan_text: str = Field(default='', max_length=5000)
    plan_data: PlanContent | None = None
    basis: dict = Field(default_factory=dict)
    basis_hash: str | None = None
    content_hash: str | None = None
    limitations: list[str] = Field(default_factory=list)
    component: Literal['learning_plan'] = 'learning_plan'


class SendResult(QueryResult):
    plan_id: int | None = None
    delivery_id: str | None = None
    source_revision: int | None = None
    plan_saved: bool = False
    activation_required: bool = True
    notification_state: Literal['queued', 'running', 'delivered', 'cancelled', 'failed'] | None = None
    path: str | None = None
