"""Persist OCR retry timing and versioned question paper sources."""
from alembic import op
import sqlalchemy as sa

revision = '0018'
down_revision = '0017'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('ocr_batches', sa.Column('paper_groups', sa.JSON(), nullable=True))
    op.add_column('ocr_question_drafts', sa.Column('source_fingerprint', sa.String(64), nullable=True))
    op.add_column('ocr_question_drafts', sa.Column('paper_scope', sa.String(120), nullable=True))
    op.add_column('ocr_jobs', sa.Column('retry_at', sa.DateTime(), nullable=True))
    op.add_column('ocr_jobs', sa.Column('rate_retries', sa.Integer(), nullable=False, server_default='0'))
    op.create_index('ix_ocr_jobs_state_retry_at', 'ocr_jobs', ['state', 'retry_at'])
    op.execute(sa.text("""
        UPDATE ocr_jobs
        SET state = 'cancelled', token = NULL, lease_until = NULL, error_code = 'paper_extract_requires_request'
        WHERE kind = 'extract' AND state IN ('pending', 'running')
        AND batch_id IN (SELECT batch_id FROM ocr_batches WHERE purpose = 'question_paper')
    """))


def downgrade():
    database = op.get_bind()
    for table, predicate in (
        ('ocr_batches', 'paper_groups IS NOT NULL'),
        ('ocr_question_drafts', 'source_fingerprint IS NOT NULL OR paper_scope IS NOT NULL'),
        ('ocr_jobs', 'retry_at IS NOT NULL OR rate_retries > 0'),
    ):
        if database.scalar(sa.text(f'SELECT 1 FROM {table} WHERE {predicate} LIMIT 1')):
            raise RuntimeError('已有试卷来源或重试数据，拒绝有损降级；请恢复完整备份')
    op.drop_index('ix_ocr_jobs_state_retry_at', table_name='ocr_jobs')
    op.drop_column('ocr_jobs', 'rate_retries')
    op.drop_column('ocr_jobs', 'retry_at')
    op.drop_column('ocr_question_drafts', 'paper_scope')
    op.drop_column('ocr_question_drafts', 'source_fingerprint')
    op.drop_column('ocr_batches', 'paper_groups')
