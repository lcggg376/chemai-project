"""Strict public contracts for content tools. Actors and approvals are never model input."""
from typing import Literal
from pydantic import Field, model_validator
from .contracts import Strict, ID, Ref
from .management_contracts import Target, QueryResult, Weekly
from ...student_schemas import LearningContext
from ...ocr_schemas import SheetSelection, PublishItem

Level = Literal['junior', 'senior', 'default']


class TutorInput(Strict):
    query: str = Field(default='', max_length=300)
    limit: int = Field(default=5, ge=1, le=5, strict=True)
    problem: str = Field(default='', max_length=8000)
    student_input: str = Field(default='', max_length=8000)
    level: Level = 'default'
    learning_context: LearningContext | None = None


class TeacherTutorInput(TutorInput):
    target_student_id: ID | None = None


class Concept(Strict):
    concept: str = Field(min_length=1, max_length=300)
    question: str = Field(default='', max_length=300)
    level: Level = 'default'
    learning_context: LearningContext | None = None


class Experiment(Strict):
    experiment_name: str = Field(default='', max_length=300)
    query: str = Field(default='', max_length=300)
    limit: int = Field(default=5, ge=1, le=5, strict=True)
    conditions: str = Field(default='', max_length=1000)

    @model_validator(mode='after')
    def alias(self):
        if self.query and self.experiment_name and self.query != self.experiment_name:
            raise ValueError('实验名称与旧query冲突')
        self.experiment_name = self.experiment_name or self.query
        self.query = self.experiment_name
        return self


class Equation(Strict):
    equation: str = Field(min_length=1, max_length=500)


class Molecule(Strict):
    name: str = Field(default='', max_length=100)
    formula: str = Field(default='', max_length=100)
    structure: str = Field(default='', max_length=1000)

    @model_validator(mode='after')
    def required(self):
        if not self.name and not self.formula:
            raise ValueError('请提供分子名称或分子式')
        return self


SUBJECTS = Literal['ionic_equation', 'stoichiometry', 'redox', 'equilibrium', 'periodic_law', 'organic', 'general']


class Step(TutorInput):
    equation: str = Field(default='', max_length=500)
    subject: SUBJECTS = 'general'
    tutoring_id: Ref | None = None
    expected_revision: int | None = Field(default=None, ge=1, strict=True)


class Scan(Strict):
    batch_id: ID
    operation: Literal['status', 'start'] = 'status'
    expected_revision: int | None = Field(default=None, ge=0, strict=True)

    @model_validator(mode='after')
    def version(self):
        if self.operation == 'start' and self.expected_revision is None:
            raise ValueError('发起识别需要当前批次版本')
        return self


class Grade(Scan):
    operation: Literal['status', 'prepare'] = 'status'
    sheets: list[SheetSelection] = Field(default_factory=list, max_length=100)

    @model_validator(mode='after')
    def selected(self):
        if self.operation == 'prepare' and (not self.sheets or self.expected_revision is None):
            raise ValueError('请明确所选作答及批次版本')
        if len({s.sheet_id for s in self.sheets}) != len(self.sheets):
            raise ValueError('作答不能重复')
        return self


class SaveGrades(Strict):
    batch_id: ID
    expected_revision: int = Field(ge=0, strict=True)
    sheets: list[PublishItem] = Field(min_length=1, max_length=100)

    @model_validator(mode='after')
    def unique(self):
        if len({s.sheet_id for s in self.sheets}) != len(self.sheets):
            raise ValueError('作答不能重复')
        return self


class Formula(Strict):
    page_id: ID
    expected_revision: int = Field(ge=0, strict=True)
    offset: int = Field(default=0, ge=0, le=2**31-1, strict=True)
    limit: int = Field(default=20, ge=1, le=100, strict=True)


class Summary(Strict):
    source_kind: Literal['student_conversation', 'tool_run']
    source_id: str = Field(min_length=1, max_length=100)
    target_student_id: ID | None = None


class Memory(Target):
    memory_type: Literal['all', 'diagnoses', 'learning_plan'] = 'all'


class TeacherMemory(Strict):
    teacher_id: ID | None = None


class TextResult(QueryResult):
    text: str = Field(default='', max_length=800)
    next_question: str = Field(default='', max_length=500)
    mode: str = ''
    waiting_for_student: bool = False
    canonical_text: str = Field(default='', max_length=3000)
    source: dict = Field(default_factory=dict)
    warnings: list[str] = Field(default_factory=list, max_length=10)


class TutorReply(Strict):
    text: str = Field(min_length=1, max_length=800)
    next_question: str = Field(default='', max_length=500)


class ConceptReply(Strict):
    explanation: str = Field(min_length=1, max_length=500)
    examples: list[str] = Field(default_factory=list, max_length=2)
    check_question: str = Field(min_length=1, max_length=300)


class ConceptResult(TextResult):
    explanation: str = Field(default='', max_length=500)
    examples: list[str] = Field(default_factory=list, max_length=2)
    check_question: str = ''


class ExperimentReply(Strict):
    clarification: str = Field(default='', max_length=500)
    purpose: str = Field(default='', max_length=300)
    apparatus: list[str] = Field(default_factory=list, max_length=10)
    steps: list[str] = Field(default_factory=list, max_length=8)
    observations: list[str] = Field(default_factory=list, max_length=8)
    equations: list[str] = Field(default_factory=list, max_length=5)
    principle: str = Field(default='', max_length=500)
    safety: str = Field(default='', max_length=500)
    key_points: list[str] = Field(default_factory=list, max_length=5)

    @model_validator(mode='after')
    def complete_or_clarify(self):
        if not self.clarification and not all((self.purpose, self.apparatus, self.steps, self.observations, self.principle, self.safety, self.key_points)):
            raise ValueError('实验报告缺少必要字段')
        return self


class ExperimentResult(TextResult):
    clarification: str = ''
    purpose: str = ''
    apparatus: list[str] = Field(default_factory=list)
    steps: list[str] = Field(default_factory=list)
    observations: list[str] = Field(default_factory=list)
    equations: list[str] = Field(default_factory=list)
    principle: str = ''
    safety: str = ''
    key_points: list[str] = Field(default_factory=list)
    teaching_simulation: Literal[True] = True


class MoleculeReply(Strict):
    name: str = Field(max_length=100)
    formula: str = Field(max_length=100)
    description: str = Field(min_length=1, max_length=1000)
    ambiguities: list[str] = Field(default_factory=list, max_length=5)


class MoleculeResult(TextResult):
    representation: Literal['text'] = 'text'
    name: str = ''
    formula: str = ''
    description: str = ''
    ambiguities: list[str] = Field(default_factory=list)
    needs_review: bool = True


class EquationResult(QueryResult):
    coefficients: list[int] = Field(default_factory=list)
    balanced_equation: str = ''
    atom_counts: dict = Field(default_factory=dict)
    audit: dict = Field(default_factory=dict)
    coverage: str = '中性分子式元素守恒；条件/产物/复杂结构需人工复核'
    warnings: list[str] = Field(default_factory=list)


class StepReply(Strict):
    feedback: str = Field(max_length=600)
    next_question: str = Field(min_length=1, max_length=500)
    advance: bool = Field(strict=True)


class StepResult(TextResult):
    tutoring_id: str | None = None
    revision: int | None = None
    subject: str = 'general'
    step: int = 1
    title: str = ''
    feedback: str = ''
    informal: Literal[True] = True
    completed: bool = False


class OCRResult(QueryResult):
    batch_id: int | None = None
    revision: int | None = None
    batch_state: str = ''
    batch_status: str = ''
    counts: dict[str, int] = Field(default_factory=dict)
    jobs: list[dict] = Field(default_factory=list)
    pages_ready: int = 0
    suggestion_summary: dict = Field(default_factory=dict)
    action: dict | None = None
    frozen_scope: dict = Field(default_factory=dict)
    preview_only: bool = True
    ready_to_confirm: bool = False
    review_required: bool = True
    detail_path: str = ''
    component: Literal['ocr_action'] = 'ocr_action'


class FormulaResult(QueryResult):
    page_id: int
    revision: int
    formulas: list[dict] = Field(default_factory=list)
    needs_review: bool = True
    source: dict = Field(default_factory=dict)


class SummaryReply(Strict):
    summary: str = Field(min_length=1, max_length=200)
    topics: list[str] = Field(default_factory=list, max_length=5)
    unresolved: list[str] = Field(default_factory=list, max_length=5)


class SummaryResult(QueryResult):
    summary_id: str | None = None
    revision: int | None = None
    summary: str = ''
    topics: list[str] = Field(default_factory=list)
    unresolved: list[str] = Field(default_factory=list)
    source_range: dict = Field(default_factory=dict)
    basis_hash: str = ''
    truncated: bool = False
    canonical_text: str = ''
    legacy_unreviewed: bool = False


class MemoryResult(QueryResult):
    student: dict | None = None
    diagnoses: list[dict] = Field(default_factory=list, max_length=5)
    active_plan: dict | None = None
    profile: dict = Field(default_factory=dict)
    scope: dict = Field(default_factory=dict)
    basis_hash: str = ''
    cache_status: str = ''


class TeacherMemoryResult(QueryResult):
    configured: bool = False
    teaching_style: str | None = None
    difficulty_preference: str | None = None
    class_config: dict | None = None
    source: str = '已保存教师偏好'
    cache_status: str = ''


class ReportReply(Strict):
    summary: str = Field(min_length=1, max_length=400)
    detail: str = Field(default='', max_length=1200)
    suggestions: list[str] = Field(default_factory=list, max_length=3)


class ReportResult(QueryResult):
    preview_id: str | None = None
    revision: int | None = None
    student: dict | None = None
    period: dict = Field(default_factory=dict)
    facts: dict = Field(default_factory=dict)
    summary: str = ''
    detail: str = ''
    suggestions: list[str] = Field(default_factory=list)
    scope: dict = Field(default_factory=dict)
    basis_hash: str = ''
    preview_only: Literal[True] = True
    sent: Literal[False] = False
    ai_state: str = 'unavailable'
    component: Literal['parent_report_preview', 'weekly_digest'] = 'weekly_digest'
    legacy_unreviewed: bool = False
