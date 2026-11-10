"""Isolated teacher tool runs, drafts and approvals; existing data unchanged."""
from alembic import op
import sqlalchemy as sa

revision = '0012'
down_revision = '0011'
branch_labels = depends_on = None


def upgrade():
    op.create_table('agent_tool_runs',
        sa.Column('run_id', sa.String(36), primary_key=True),
        sa.Column('account_id', sa.Integer(), sa.ForeignKey('accounts.account_id'), nullable=False),
        sa.Column('auth_version', sa.Integer(), nullable=False),
        sa.Column('persona', sa.String(20), nullable=False),
        sa.Column('calls', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('expires_at', sa.DateTime(), nullable=False))
    op.create_table('agent_tool_drafts',
        sa.Column('draft_id', sa.String(36), primary_key=True),
        sa.Column('account_id', sa.Integer(), sa.ForeignKey('accounts.account_id'), nullable=False),
        sa.Column('run_id', sa.String(36), sa.ForeignKey('agent_tool_runs.run_id'), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('data', sa.JSON(), nullable=False),
        sa.Column('audit', sa.JSON(), nullable=False),
        sa.Column('content_hash', sa.String(64), nullable=False),
        sa.Column('question_id', sa.Integer(), sa.ForeignKey('questions.question_id', ondelete='SET NULL')),
        sa.Column('created_at', sa.DateTime(), nullable=False))
    op.create_table('agent_tool_actions',
        sa.Column('action_id', sa.String(36), primary_key=True),
        sa.Column('account_id', sa.Integer(), sa.ForeignKey('accounts.account_id'), nullable=False),
        sa.Column('run_id', sa.String(36), sa.ForeignKey('agent_tool_runs.run_id'), nullable=False),
        sa.Column('kind', sa.String(30), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False),
        sa.Column('fingerprint', sa.String(64), nullable=False),
        sa.Column('state', sa.String(20), nullable=False),
        sa.Column('receipt', sa.JSON()),
        sa.Column('expires_at', sa.DateTime(), nullable=False))
    for table in ('agent_tool_runs', 'agent_tool_drafts', 'agent_tool_actions'):
        op.create_index('ix_'+table+'_account_id', table, ['account_id'])


def downgrade():
    for table in ('agent_tool_actions', 'agent_tool_drafts', 'agent_tool_runs'):
        op.drop_table(table)
