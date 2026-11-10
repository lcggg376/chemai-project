from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator
from .student_schemas import Key
from .models import ParentRelation


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class Register(Strict):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=False)
    username: str = Field(min_length=3, max_length=100, pattern=r'^[a-zA-Z0-9_.@-]+$')
    password: str = Field(min_length=12, max_length=128)
    display_name: str = Field(min_length=1, max_length=80)
    code: str = Field(min_length=6, max_length=6, pattern=r'^[A-Za-z2-9]+$')
    relation: ParentRelation = ParentRelation.OTHER

    @field_validator('username', 'display_name', 'code', mode='before')
    @classmethod
    def trim_identity(cls, value):
        return value.strip() if isinstance(value, str) else value


class Generate(Strict):
    request_key: Key


class Read(Strict):
    expected_revision: int = Field(ge=1, strict=True)


class Activity(Strict):
    event: Literal['start', 'heartbeat', 'pause'] = 'heartbeat'


class Title(Strict):
    title: str = Field(default='孩子的学习近况', min_length=1, max_length=100)


class Send(Generate):
    text: str = Field(min_length=1, max_length=2000)


class Publish(Generate):
    title: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=2000)
    class_ids: list[int] = Field(min_length=1, max_length=30)
    audience: Literal['students', 'parents', 'both'] = 'both'

    @field_validator('class_ids')
    @classmethod
    def valid_classes(cls, value):
        if any(type(i) is not int or i < 1 or i > 2**63-1 for i in value):
            raise ValueError('班级无效')
        return sorted(set(value))


class Interpretation(Strict):
    summary: str = Field(min_length=1, max_length=60)
    detail: str = Field(max_length=120)
    advice: str = Field(max_length=80)
    no_data: bool = Field(strict=True)
