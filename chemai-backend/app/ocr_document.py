"""Bounded OCR content contracts, independent of HTTP and provider clients."""
from typing import Literal, Annotated

from pydantic import BaseModel, ConfigDict, Field, model_validator, field_validator


PROCESSOR_VERSION = '4'


class ContentModel(BaseModel):
    model_config = ConfigDict(extra='forbid')


class Rectangle(ContentModel):
    left: float = Field(ge=0, allow_inf_nan=False)
    top: float = Field(ge=0, allow_inf_nan=False)
    width: float = Field(gt=0, allow_inf_nan=False)
    height: float = Field(gt=0, allow_inf_nan=False)

    def fits(self, size):
        return self.left + self.width <= size[0] and self.top + self.height <= size[1]


class TableContent(ContentModel):
    rows: list[list[Annotated[str, Field(max_length=3000)]]] = Field(min_length=1, max_length=50)

    @model_validator(mode='after')
    def bounded_grid(self):
        width = len(self.rows[0])
        if not 1 <= width <= 20 or any(len(r) != width for r in self.rows):
            raise ValueError('表格必须有一致的列数')
        if len(self.rows) * width > 400 or sum(len(c) for r in self.rows for c in r) > 60000:
            raise ValueError('表格内容超限')
        return self


class Region(ContentModel):
    id: str = Field(min_length=1, max_length=80, pattern=r'^[a-zA-Z0-9_-]+$')
    rect: Rectangle
    question_label: str = Field(default='', max_length=50)
    slot: Literal['content', 'A', 'B', 'C', 'D'] = 'content'
    kind: Literal['image', 'table'] = 'image'
    confirmed: bool = False
    table: TableContent | None = None

    @field_validator('question_label')
    @classmethod
    def trim_label(cls, value):
        return value.strip()


class VisualBlock(ContentModel):
    """Public question metadata; never a private path or whole-page reference."""
    asset_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    slot: Literal['content', 'A', 'B', 'C', 'D'] = 'content'
    kind: Literal['image', 'table'] = 'image'
    caption: str = Field(default='', max_length=1000)
    table: TableContent | None = None
    after_line: int | None = Field(default=None, ge=-1, le=19999, strict=True, exclude_if=lambda value: value is None)


class VisualContent(ContentModel):
    blocks: list[VisualBlock] = Field(default_factory=list, max_length=20)

    @model_validator(mode='after')
    def aggregate_tables(self):
        tables = [b.table for b in self.blocks if b.table]
        if sum(sum(len(r) for r in t.rows) for t in tables) > 400 or sum(
                len(c) for t in tables for r in t.rows for c in r) > 60000:
            raise ValueError('图文表格总量超限')
        return self


class FormulaCandidate(ContentModel):
    id: str
    source: str = Field(max_length=20000)
    latex: str = Field(max_length=20000)
    location: Rectangle | None = None
    line_id: str | None = None
    status: Literal['complete', 'recovered', 'needs_review']
    reason: str = ''
    text_range: tuple[int, int] | None = None


class TextBlock(ContentModel):
    id: str
    source: str = Field(max_length=20000)
    text: str = Field(max_length=20000)
    location: Rectangle | None = None
    kind: Literal['text', 'answer_control'] = 'text'


class PDFTextCheck(ContentModel):
    block_id: str
    native_text: str = Field(min_length=1, max_length=512)
    location: Rectangle
    status: Literal['adopted', 'needs_review']


class TableCell(ContentModel):
    row: int = Field(ge=0, lt=50)
    column: int = Field(ge=0, lt=20)
    block_ids: list[str] = Field(default_factory=list, max_length=2000)


class TableLayout(ContentModel):
    rect: Rectangle
    rows: int = Field(gt=0, le=50)
    columns: int = Field(gt=0, le=20)
    cells: list[TableCell] = Field(default_factory=list, max_length=400)
    needs_review: Literal[True] = True


class ContentDocument(ContentModel):
    schema_version: Literal[1] = 1
    processor_version: Literal['1', '2', '3', '4'] = PROCESSOR_VERSION
    evidence_id: int | None = Field(default=None, gt=0)
    size: tuple[int, int]
    direction: int | None = None
    text_override: str | None = Field(default=None, max_length=60000)
    blocks: list[TextBlock] = Field(default_factory=list, max_length=2000)
    formulas: list[FormulaCandidate] = Field(default_factory=list, max_length=2000)
    regions: list[Region] = Field(default_factory=list, max_length=100)
    layouts: list[TableLayout] = Field(default_factory=list, max_length=20)
    pdf_text_checks: list[PDFTextCheck] = Field(default_factory=list, max_length=400)

    @model_validator(mode='after')
    def valid_geometry(self):
        if min(self.size) <= 0 or self.size[0] * self.size[1] > 25_000_000:
            raise ValueError('页面尺寸超限')
        ids = [x.id for x in self.blocks + self.formulas + self.regions]
        if len(ids) != len(set(ids)):
            raise ValueError('重复内容标识')
        for item in self.blocks + self.formulas + self.regions:
            rect = item.rect if isinstance(item, Region) else item.location
            if rect is not None and not rect.fits(self.size):
                raise ValueError('区域超出页面')
        if sum(len(x.text) for x in self.blocks) > 60000:
            raise ValueError('页面文字超限')
        if sum(len(f.source) + len(f.latex) for f in self.formulas) > 120000:
            raise ValueError('公式内容总量超限')
        if sum(len(c) for r in self.regions if r.table for row in r.table.rows for c in row) > 60000:
            raise ValueError('区域表格文字总量超限')
        if sum(len(t.cells) for t in self.layouts) + sum(
                sum(len(row) for row in r.table.rows) for r in self.regions if r.table) > 400:
            raise ValueError('表格单元格超限')
        block_ids = {b.id for b in self.blocks}
        if any(check.block_id not in block_ids or not check.location.fits(self.size)
               for check in self.pdf_text_checks):
            raise ValueError('PDF文字校核关联无效')
        by_id = {b.id: b for b in self.blocks}
        for formula in self.formulas:
            if formula.text_range is not None:
                start, end = formula.text_range
                block = by_id.get(formula.line_id)
                if block is None or not 0 <= start < end <= len(block.text):
                    raise ValueError('公式文字范围无效')
        for table in self.layouts:
            if not table.rect.fits(self.size):
                raise ValueError('表格超出页面')
            for cell in table.cells:
                if cell.row >= table.rows or cell.column >= table.columns or not set(cell.block_ids) <= block_ids:
                    raise ValueError('表格单元格关联无效')
        return self
