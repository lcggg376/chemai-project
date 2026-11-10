"""Student Agent public tool invocations, backwards-compatible runs."""
from alembic import op
import sqlalchemy as sa

revision = '0011'
down_revision = '0010'
branch_labels = depends_on = None


def upgrade():
    op.add_column('student_runs', sa.Column('protocol_version', sa.Integer(), nullable=False, server_default='1'))
    op.create_table('student_tool_invocations',
        sa.Column('invocation_id', sa.Integer(), primary_key=True),
        sa.Column('run_id', sa.Integer(), sa.ForeignKey('student_runs.run_id'), nullable=False),
        sa.Column('tool_call_id', sa.String(100), nullable=False),
        sa.Column('step', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(80), nullable=False),
        sa.Column('args_hash', sa.String(64), nullable=False),
        sa.Column('arguments', sa.JSON(), nullable=False),
        sa.Column('state', sa.String(20), nullable=False),
        sa.Column('result', sa.JSON()),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('ended_at', sa.DateTime()),
        sa.UniqueConstraint('run_id', 'tool_call_id', name='uq_student_tool_run_call'))
    op.create_index('ix_student_tool_invocations_run_id', 'student_tool_invocations', ['run_id'])


def downgrade():
    op.drop_table('student_tool_invocations')
    op.drop_column('student_runs', 'protocol_version')
