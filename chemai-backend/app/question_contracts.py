"""Shared question input contracts, independent of HTTP route registration."""
from difflib import SequenceMatcher
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .models import Difficulty, QuestionType
from .ocr_document import VisualContent

Text = Annotated[str, Field(min_length=1, max_length=20000)]
Tag = Annotated[str, Field(min_length=1, max_length=100)]


def rebase_visual_positions(visuals, before, after):
    """Keep positions on retained stem lines and preserve the assets if the line was removed."""
    if before == after or not visuals or not any('after_line' in block for block in visuals.get('blocks', [])):
        return visuals
    original = before.strip().splitlines() if isinstance(before, str) else []
    revised = after.strip().splitlines() if isinstance(after, str) else []
    matches = SequenceMatcher(None, original, revised, autojunk=False).get_matching_blocks()
    lines = {start + offset: target + offset
             for start, target, length in matches for offset in range(length)}
    blocks = []
    for block in visuals['blocks']:
        item = dict(block)
        position = item.pop('after_line', None)
        if position == -1 and 0 in lines:
            item['after_line'] = lines[0] - 1
        elif position in lines:
            item['after_line'] = lines[position]
        blocks.append(item)
    return {**visuals, 'blocks': blocks}


class QuestionData(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    content: Text
    visual_content: VisualContent = Field(default_factory=VisualContent)
    question_type: QuestionType = QuestionType.CHOICE
    options: list[Annotated[str, Field(min_length=1, max_length=3000)]] | None = None
    answer: Text
    analysis: str = Field(default="", max_length=20000)
    difficulty: Difficulty = Difficulty.MEDIUM
    knowledge_points: list[Tag] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def validate_choice(self):
        self.knowledge_points = list(dict.fromkeys(self.knowledge_points))
        if self.question_type == QuestionType.CHOICE:
            if not self.options or len(self.options) != 4 or self.answer not in "ABCD" or len(self.answer) != 1:
                raise ValueError("单选题须有四个选项，答案为 A/B/C/D")
        elif self.options:
            raise ValueError("非选择题不应包含选项")
        return self


class SaveData(QuestionData):
    bank_id: int = Field(gt=0, le=2**63 - 1)
    confirm_review: bool = False
    draft_token: str | None = Field(default=None, max_length=4096)


class GenerateData(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    knowledge_points: list[Tag] = Field(min_length=1, max_length=20)
    difficulty: Literal["easy", "medium", "hard"] = "medium"
    question_type: QuestionType = QuestionType.CHOICE

