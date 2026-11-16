"""JSON contracts from design 33, validated on assignment/flush, not AI algorithms.

Replace a JSON field with a new value when editing it (including nested values).
In-place mutations of an already loaded JSON object are deliberately unsupported.
"""

from typing import Annotated, Literal

from pydantic import (
    AwareDatetime, BaseModel, ConfigDict, Field, TypeAdapter, model_validator, model_serializer,
)
from sqlalchemy import JSON
from sqlalchemy.types import TypeDecorator
from .ocr_document import VisualContent

Probability = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]
NonNegativeInt = Annotated[int, Field(ge=0, strict=True)]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BarrierProfile(Schema):
    concept: Probability
    reading: Probability
    expression: Probability

    @model_validator(mode="after")
    def sum_to_one(self):
        if abs(self.concept + self.reading + self.expression - 1) > 1e-6:
            raise ValueError("障碍画像占比之和必须为 1")
        return self


class DiagnosisProfile(Schema):
    concept: Probability
    calculation: Probability
    reading: Probability
    forgetting: Probability

    @model_validator(mode="after")
    def normalized(self):
        if abs(sum((self.concept, self.calculation, self.reading, self.forgetting)) - 1) > 1e-6:
            raise ValueError("四类画像占比之和必须为1")
        return self


class Option(Schema):
    label: Literal["A", "B", "C", "D"]
    text: str


class QuestionError(Schema):
    question_number: Annotated[int, Field(ge=1)]
    error_count: NonNegativeInt
    error_rate: Probability
    knowledge_points: list[str]
    common_errors: list[str]


class WeakKnowledgePoint(Schema):
    name: str
    error_rate: Probability


class QuestionStats(Schema):
    questions: list[QuestionError]
    high_error_knowledge_points: list[WeakKnowledgePoint]
    average_score: Annotated[float, Field(ge=0, allow_inf_nan=False)]


class ReviewEntry(Schema):
    level: Annotated[int, Field(ge=0, le=5, strict=True)]
    reviewed_at: AwareDatetime
    is_correct: bool = Field(strict=True)


class AuditDimension(Schema):
    status: Literal["passed", "warning", "blocked"]
    detail: str


class AuditReport(Schema):
    coefficient: AuditDimension
    condition: AuditDimension
    product: AuditDimension
    structure: AuditDimension
    overall: Literal["passed", "warning", "blocked"]
    duration_ms: Annotated[float, Field(ge=0, allow_inf_nan=False)]


class DailyTask(Schema):
    day: Annotated[int, Field(ge=1, strict=True)]
    topic: str
    exercise_count: NonNegativeInt


class LearningPlan(Schema):
    title: str
    created_at: AwareDatetime
    daily_tasks: list[DailyTask]


class QuestionSnapshot(Schema):
    content: str
    visual_content: VisualContent = Field(default_factory=VisualContent)
    question_type: Literal["choice", "fill_blank", "calculation", "experiment"]
    options: list[Option] | None
    answer: str
    analysis: str | None
    knowledge_points: list[str]

    @model_serializer(mode='wrap')
    def preserve_legacy_snapshot_shape(self, handler):
        result = handler(self)
        if 'visual_content' not in self.model_fields_set:
            result.pop('visual_content', None)
        return result


class SchemaJSON(TypeDecorator):
    """JSON codec with a Pydantic contract, also usable for lists of schemas."""

    impl = JSON
    cache_ok = False

    def __init__(self, schema):
        super().__init__(none_as_null=True)
        self.schema = schema
        self.adapter = TypeAdapter(schema)

    def normalize(self, value):
        if value is None:
            return None
        return self.adapter.dump_python(self.adapter.validate_python(value), mode="json")

    def process_bind_param(self, value, dialect):
        return self.normalize(value)
