"""Independent immutable illustrations and optional question metadata."""
from alembic import op
import sqlalchemy as sa

revision = '0017'
down_revision = '0016'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('questions', sa.Column('visual_content', sa.JSON(), nullable=False, server_default='{"blocks": []}'))
    op.create_table('question_assets',
        sa.Column('asset_id', sa.String(32), primary_key=True),
        sa.Column('teacher_id', sa.Integer(), sa.ForeignKey('teachers.teacher_id'), nullable=False),
        sa.Column('page_id', sa.Integer(), sa.ForeignKey('ocr_pages.page_id'), nullable=False),
        sa.Column('storage_key', sa.String(100), unique=True, nullable=False),
        sa.Column('digest', sa.String(64), nullable=False),
        sa.Column('evidence_id', sa.Integer(), sa.ForeignKey('ocr_evidence.evidence_id')),
        sa.Column('source_geometry', sa.JSON(), nullable=False))
    op.create_index('ix_question_assets_teacher_id', 'question_assets', ['teacher_id'])


def downgrade():
    if op.get_bind().scalar(sa.text('SELECT count(*) FROM question_assets')):
        raise RuntimeError('已有插图，拒绝有损降级；请恢复完整备份')
    op.drop_table('question_assets')
    op.drop_column('questions', 'visual_content')
