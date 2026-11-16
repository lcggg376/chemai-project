"""Versioned OCR projections; immutable evidence is retained."""
from alembic import op
import sqlalchemy as sa

revision = '0016'
down_revision = '0015'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('ocr_pages', sa.Column('content_document', sa.JSON(), nullable=True))


def downgrade():
    if op.get_bind().scalar(sa.text('SELECT count(*) FROM ocr_pages WHERE content_document IS NOT NULL')):
        raise RuntimeError('已有派生图文内容，拒绝有损降级；请恢复完整备份')
    op.drop_column('ocr_pages', 'content_document')
