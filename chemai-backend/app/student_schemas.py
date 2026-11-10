from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

ID = Annotated[int, Field(strict=True, gt=0, le=2**63-1)]
Key = Annotated[str, Field(min_length=8, max_length=100)]


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Version(Strict):
    expected_revision: int = Field(ge=0, strict=True)


class Password(Strict):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=12, max_length=128)
    confirmation: str = Field(min_length=12, max_length=128)


class Redeem(Strict):
    code: str = Field(min_length=6, max_length=6)
    relation: Literal['father', 'mother', 'other'] = 'other'
    request_key: Key


class Title(Strict):
    title: str = Field(min_length=1, max_length=100)


class LearningContext(Strict):
    mode: Literal['adaptive', 'review', 'reinforcement']
    session_id: ID
    item_id: ID
    draft: str = Field(default='', max_length=8000)
    expected_revision: int | None = Field(default=None, ge=0, strict=True)


class Send(Strict):
    text: str = Field(min_length=1, max_length=8000)
    request_key: Key
    attachment_id: ID | None = None
    learning_context: LearningContext | None = None
    tool_intent: Literal['summarize_session'] | None = None


class AttachmentEdit(Version):
    text: str = Field(min_length=1, max_length=15000)
    confirmed: bool = Field(strict=True)


class PlanCreate(Strict):
    teacher_id: ID
    knowledge_points: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(min_length=1, max_length=20)
    request_key: Key


class Activate(Version):
    replace_current: bool = Field(default=False, strict=True)


class DailyTask(Strict):
    day: int = Field(ge=1, le=7, strict=True)
    knowledge_point: str = Field(min_length=1, max_length=100)
    count: int = Field(ge=1, le=10, strict=True)
    mode: Literal['adaptive', 'review', 'reinforcement', 'assignment'] = 'adaptive'
    source_id: ID | None = None


class PlanContent(Strict):
    title: str = Field(min_length=1, max_length=100)
    tasks: list[DailyTask] = Field(min_length=1, max_length=7)

    @field_validator('tasks')
    @classmethod
    def days(cls, tasks):
        if sorted(t.day for t in tasks) != list(range(1, 8)):
            raise ValueError('计划必须覆盖七天，每天一项任务')
        return tasks
