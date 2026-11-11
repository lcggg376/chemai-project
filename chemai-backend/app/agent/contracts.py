from typing import Literal
from pydantic import Field
from ..student_schemas import Strict, LearningContext


class Query(Strict):
    query: str = Field(default='', max_length=300)
    limit: int = Field(default=5, ge=1, le=5, strict=True)


class QuestionQuery(Query):
    context: LearningContext | None = None


class DiagnosisQuery(Strict):
    range: Literal['7d', '30d', 'all'] = '30d'


class Recommendation(Query):
    knowledge_point: str = Field(default='', max_length=100)
    difficulty: Literal['easy', 'medium', 'hard'] | None = None


class AnswerCheck(Strict):
    context: LearningContext | None = None
    problem: str = Field(default='', max_length=8000)
    answer: str = Field(min_length=1, max_length=8000)


class Feedback(Strict):
    feedback: str = Field(min_length=1, max_length=2000)
    error_location: str = Field(default='', max_length=500)
    next_hint: str = Field(min_length=1, max_length=1000)


class ToolResult(Strict):
    status: Literal['ok', 'not_found', 'insufficient_evidence', 'unavailable', 'invalid_arguments', 'forbidden', 'error']
    title: str = Field(max_length=100)
    guidance: str = Field(default='', max_length=3000)
    result: dict = Field(default_factory=dict)
    guard: dict | None = None
