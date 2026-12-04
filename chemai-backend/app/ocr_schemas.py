"""Bounded command inputs. No model output doubles as publication authority."""
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator
from .question_contracts import QuestionData

ID = Annotated[int, Field(strict=True, gt=0, le=2**63-1)]
Key = Annotated[str, Field(min_length=1, max_length=100)]


class Body(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Version(Body):
    revision: int = Field(ge=0, strict=True)


class Command(Version):
    request_key: Key


class PaperGroups(Version):
    groups: list[Annotated[list[ID], Field(min_length=2, max_length=10)]] = Field(max_length=5)


class PageEdit(Version):
    text: str = Field(max_length=60000)
    multiple_students: bool | None = None


class PaperItem(Body):
    label: str = Field(min_length=1, max_length=50)
    max_score: Decimal = Field(gt=0, le=999999, decimal_places=2, allow_inf_nan=False)
    question_id: ID | None = None
    question: QuestionData | None = None
    rubric: str = Field(default='', max_length=10000)
    confirm_review: bool = False


class PaperBody(Body):
    class_id: ID
    name: str = Field(min_length=1, max_length=200)
    type: Literal['monthly', 'practice', 'homework'] = 'monthly'
    items: list[PaperItem] = Field(min_length=1, max_length=100)


class GroupBody(Version):
    sheet_id: ID | None = None
    sheet_revision: int | None = Field(default=None, ge=0, strict=True)
    student_id: ID
    paper_id: ID
    page_ids: list[ID] = Field(min_length=1, max_length=100)
    taken_at: datetime
    grouping_confirmed: Literal[True]

    @field_validator('taken_at')
    @classmethod
    def aware(cls, value):
        if value.tzinfo is None:
            raise ValueError('考试时间需包含时区')
        return value


class AnswerEdit(Version):
    answer: str = Field(max_length=20000)
    blank_confirmed: bool = False
    final_score: Decimal | None = Field(default=None, ge=0, le=999999, decimal_places=2, allow_inf_nan=False)
    reason: str = Field(default='', max_length=4000)
    confirmed: bool = False


class SheetEdit(Version):
    issues_resolved: bool = False


class SheetSelection(Body):
    sheet_id: ID
    revision: int = Field(ge=0, strict=True)


class GradeBody(Command):
    sheets: list[SheetSelection] = Field(min_length=1, max_length=100)


class PublishItem(SheetSelection):
    mode: Literal['new', 'revise'] | None = None
    record_id: ID | None = None
    record_fingerprint: str | None = Field(default=None, max_length=64)
    reason: str = Field(default='', max_length=4000)


class PublishBody(Command):
    sheets: list[PublishItem] = Field(min_length=1, max_length=100)


class DraftEdit(Version):
    label: str = Field(default='', max_length=50)
    data: dict
    source_page_ids: list[ID] = Field(default_factory=list, max_length=100)
    replace_visuals_from_sources: bool = False


class ImportItem(Body):
    draft_id: ID
    revision: int = Field(ge=0, strict=True)
    bank_id: ID
    confirm_review: bool = False
    new_version: bool = False


class ImportBody(Command):
    drafts: list[ImportItem] = Field(min_length=1, max_length=100)


class ChatBody(Body):
    request_key: Key
    content: str = Field(min_length=1, max_length=4000)
    sheets: list[PublishItem] = Field(default_factory=list, max_length=100)
