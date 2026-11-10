"""Derived content tools and recoverable OCR actions; formal records unchanged."""
from alembic import op
import sqlalchemy as sa

revision = '0014'
down_revision = '0013'
branch_labels = depends_on = None


def upgrade():
    op.create_table('agent_tutoring_states',
        sa.Column('tutoring_id', sa.String(36), primary_key=True),
        sa.Column('account_id', sa.Integer(), sa.ForeignKey('accounts.account_id'), nullable=False),
        sa.Column('conversation_id', sa.Integer(), sa.ForeignKey('student_conversations.conversation_id'), nullable=False),
        sa.Column('material_hash', sa.String(64), nullable=False), sa.Column('subject', sa.String(30), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False), sa.Column('step', sa.Integer(), nullable=False),
        sa.Column('last_message_id', sa.Integer(), sa.ForeignKey('student_messages.message_id'), nullable=False),
        sa.Column('data', sa.JSON(), nullable=False), sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('account_id', 'conversation_id', 'material_hash', 'subject', name='uq_agent_tutoring_material'))
    op.create_index('ix_agent_tutoring_states_account_id', 'agent_tutoring_states', ['account_id'])
    for name, constraint in (('agent_session_summaries', 'uq_agent_summary_basis'), ('agent_content_previews', 'uq_agent_content_basis')):
        op.create_table(name,
            sa.Column('content_id', sa.String(36), primary_key=True),
            sa.Column('account_id', sa.Integer(), sa.ForeignKey('accounts.account_id'), nullable=False),
            sa.Column('student_id', sa.Integer(), sa.ForeignKey('students.student_id')),
            sa.Column('kind', sa.String(30), nullable=False), sa.Column('basis_hash', sa.String(64), nullable=False),
            sa.Column('source', sa.JSON(), nullable=False), sa.Column('data', sa.JSON(), nullable=False),
            sa.Column('revision', sa.Integer(), nullable=False), sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.UniqueConstraint('account_id', 'kind', 'basis_hash', name=constraint))
        op.create_index('ix_'+name+'_account_id', name, ['account_id'])
    op.add_column('ocr_actions', sa.Column('lease_until', sa.DateTime()))
    op.add_column('ocr_actions', sa.Column('lease_token', sa.String(64)))


def downgrade():
    for name in ('agent_tutoring_states', 'agent_session_summaries', 'agent_content_previews'):
        if op.get_bind().scalar(sa.text('SELECT COUNT(*) FROM '+name)):
            raise RuntimeError('已有辅导内容，请保全数据并恢复匹配备份，不执行有损降级')
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM ocr_actions WHERE lease_token IS NOT NULL OR json_extract(scope, '$.schema_version')=2")):
        raise RuntimeError('已有新OCR动作，请恢复匹配备份')
    op.drop_column('ocr_actions', 'lease_token')
    op.drop_column('ocr_actions', 'lease_until')
    for name in ('agent_content_previews', 'agent_session_summaries', 'agent_tutoring_states'):
        op.drop_table(name)
