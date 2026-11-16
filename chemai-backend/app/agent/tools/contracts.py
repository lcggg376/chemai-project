"""Teacher input and output contracts; identity/approval never comes from the LLM."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from ...question_contracts import QuestionData

ID = Annotated[int, Field(strict=True, gt=0, le=2**63-1)]
Tag = Annotated[str, Field(min_length=1, max_length=100)]
Difficulty = Literal['easy', 'medium', 'hard']
Kind = Literal['choice', 'fill_blank', 'calculation', 'experiment']
Ref = Annotated[str, Field(min_length=1, max_length=36)]


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Search(Strict):
    keyword: str = Field(default='', max_length=200)
    knowledge_points: list[Tag] = Field(default_factory=list, max_length=20)
    difficulty: Literal['easy', 'medium', 'hard', 'competition'] | None = None
    question_type: Kind | None = None
    year: int | None = Field(default=None, ge=1900, le=2100, strict=True)
    count: int = Field(default=5, ge=1, le=20, strict=True)

    @model_validator(mode='after')
    def prerequisites(self):
        if self.keyword and len(self.keyword) <= 2:
            raise ValueError('keyword须超过2个字符')
        return self


class Generate(Strict):
    knowledge_points: list[Tag] = Field(min_length=1, max_length=20)
    difficulty: Difficulty = 'medium'
    question_type: Kind = 'choice'
    count: int = Field(default=1, ge=1, le=10, strict=True)
    variant_qid: ID | None = None


class DraftRef(Strict):
    draft_id: Ref
    revision: int = Field(ge=1, strict=True)


class Save(Strict):
    drafts: list[DraftRef] = Field(default_factory=list, max_length=10)
    question_ids: list[ID] = Field(default_factory=list, max_length=20)
    bank_id: ID | None = None
    bank_name: str | None = Field(default=None, min_length=1, max_length=200)
    create_bank: bool = Field(default=False, strict=True)
    description: str = Field(default='', max_length=5000)

    @model_validator(mode='after')
    def target(self):
        if not self.drafts and not self.question_ids:
            raise ValueError('至少选择一道本人草稿或题目')
        if (self.bank_id is None) == (self.bank_name is None):
            raise ValueError('bank_id或bank_name必须且只能提供一个')
        if self.create_bank and not self.bank_name:
            raise ValueError('新建题库须明确名称')
        if len({d.draft_id for d in self.drafts}) != len(self.drafts):
            raise ValueError('草稿引用不可重复')
        self.question_ids = list(dict.fromkeys(self.question_ids))
        return self


class Workbench(Strict):
    bank_id: ID | None = None
    bank_name: str | None = Field(default=None, min_length=1, max_length=200)
    question_id: ID | None = None
    draft_id: Ref | None = None
    knowledge_points: list[Tag] = Field(default_factory=list, max_length=20)
    difficulty: Difficulty = 'medium'
    question_type: Kind = 'choice'
    variant_qid: ID | None = None


class ListBanks(Strict):
    offset: int = Field(default=0, ge=0, le=2**31-1, strict=True)
    limit: int = Field(default=20, ge=1, le=100, strict=True)


class DeleteBank(Strict):
    bank_id: ID


class WebSearch(Strict):
    query: str = Field(min_length=3, max_length=1000)


class QuestionView(QuestionData):
    question_id: int
    source: str
    readonly: bool
    match: Literal['keyword', 'vector']
    exam_year: int | None = None
    audit_status: str | None = None


class Resource(Strict):
    title: str
    url: str
    snippet: str


class WebResult(Strict):
    query: str
    items: list[Resource]
    retrieved_at: str | None = None
    summary: str = Field(default='', max_length=400)
    summary_status: Literal['ok', 'unavailable', 'empty']
    candidate_only: bool = True
    providers: dict[str, str] = Field(default_factory=dict)


class SearchResult(Strict):
    items: list[QuestionView]
    external: WebResult | None = None
    tiers: dict[str, str]
    year_note: str
    truncated: bool = False


class DraftView(Strict):
    draft_id: str
    revision: int
    question: QuestionData
    audit_report: dict
    content_hash: str
    saved_question_id: int | None = None


class GenerateResult(Strict):
    drafts: list[DraftView]
    failures: list[dict]
    reference_ids: list[int]
    component: Literal['exam_workbench'] = 'exam_workbench'


class BankView(Strict):
    bank_id: int
    name: str
    question_count: int
    created_at: str
    is_system: bool


class BanksResult(Strict):
    items: list[BankView]
    total: int
    offset: int
    limit: int
    next_offset: int | None


class ActionResult(Strict):
    action_id: str | None = None
    state: Literal['pending', 'needs_selection', 'succeeded', 'cancelled']
    preview: dict = Field(default_factory=dict)
    candidates: list[BankView] = Field(default_factory=list)
    receipt: dict | None = None
    expires_at: str | None = None


class WorkbenchResult(Strict):
    component: Literal['exam_workbench'] = 'exam_workbench'
    path: Literal['/workbench'] = '/workbench'
    state: dict
    prefill: dict
    candidates: list[BankView] = Field(default_factory=list)
    browser_unsaved_state: Literal['unknown'] = 'unknown'
    automatic_generation: bool = False
    automatic_save: bool = False


class GuardInfo(Strict):
    code: str
    executed: bool
    recoverable: bool = True
    replay_of: str | None = None
    action_id: str | None = None


class Result(Strict):
    status: Literal['ok', 'partial', 'not_found', 'pending_approval', 'needs_selection',
                    'invalid_arguments', 'limit_exceeded', 'in_progress', 'unavailable', 'error']
    tool: str
    data: dict = Field(default_factory=dict)
    error: str | None = None
    guard: GuardInfo | None = None
    legacy_unreviewed: bool = False


class NewRun(Strict):
    persona: Literal['Teacher', 'Tutor', 'Parent'] | None = None


class Call(Strict):
    call_id: str = Field(min_length=1, max_length=100, pattern=r'^[a-zA-Z0-9_-]+$')
    tool: str = Field(min_length=1, max_length=80)
    arguments: dict


class Confirm(Strict):
    approve: bool = Field(strict=True)
    reviewed_warning: bool = Field(default=False, strict=True)


class EditDraft(Strict):
    revision: int = Field(ge=1, strict=True)
    question: QuestionData
