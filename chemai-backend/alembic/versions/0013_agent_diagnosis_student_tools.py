"""Teacher diagnosis tools and student-confirmed teacher plans."""
from alembic import op
import sqlalchemy as sa

revision = '0013'
down_revision = '0012'
branch_labels = depends_on = None


def upgrade():
    op.add_column('agent_tool_runs', sa.Column('scope', sa.JSON(), nullable=False, server_default='{}'))
    op.create_table('agent_plan_drafts',
        sa.Column('draft_id', sa.String(36), primary_key=True),
        sa.Column('account_id', sa.Integer(), sa.ForeignKey('accounts.account_id'), nullable=False),
        sa.Column('run_id', sa.String(36), sa.ForeignKey('agent_tool_runs.run_id'), nullable=False),
        sa.Column('teacher_id', sa.Integer(), sa.ForeignKey('teachers.teacher_id'), nullable=False),
        sa.Column('student_id', sa.Integer(), sa.ForeignKey('students.student_id'), nullable=False),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('data', sa.JSON(), nullable=False), sa.Column('basis', sa.JSON(), nullable=False),
        sa.Column('basis_hash', sa.String(64), nullable=False), sa.Column('content_hash', sa.String(64), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False))
    with op.batch_alter_table('student_plans') as batch:
        batch.alter_column('run_id', existing_type=sa.Integer(), nullable=True)
        batch.add_column(sa.Column('origin_kind', sa.String(20), nullable=False, server_default='personal'))
        batch.add_column(sa.Column('created_by_teacher_id', sa.Integer()))
        batch.add_column(sa.Column('source_draft_id', sa.String(36)))
        batch.add_column(sa.Column('source_revision', sa.Integer()))
        batch.create_foreign_key('fk_student_plans_created_by_teacher_id_teachers', 'teachers', ['created_by_teacher_id'], ['teacher_id'])
        batch.create_foreign_key('fk_student_plans_source_draft_id_agent_plan_drafts', 'agent_plan_drafts', ['source_draft_id'], ['draft_id'])
        batch.create_unique_constraint('uq_student_plan_teacher_version', ['source_draft_id', 'source_revision', 'account_id'])
        batch.create_check_constraint('plan_origin', "(origin_kind = 'personal' AND run_id IS NOT NULL AND source_draft_id IS NULL AND created_by_teacher_id IS NULL AND source_revision IS NULL) OR (origin_kind = 'teacher' AND run_id IS NULL AND source_draft_id IS NOT NULL AND created_by_teacher_id IS NOT NULL AND source_revision IS NOT NULL AND source_revision > 0)")
    op.create_table('agent_plan_deliveries',
        sa.Column('delivery_id', sa.String(36), primary_key=True),
        sa.Column('account_id', sa.Integer(), sa.ForeignKey('accounts.account_id'), nullable=False),
        sa.Column('draft_id', sa.String(36), sa.ForeignKey('agent_plan_drafts.draft_id'), nullable=False),
        sa.Column('source_revision', sa.Integer(), nullable=False),
        sa.Column('student_account_id', sa.Integer(), sa.ForeignKey('accounts.account_id'), nullable=False),
        sa.Column('plan_id', sa.Integer(), sa.ForeignKey('student_plans.plan_id'), nullable=False),
        sa.Column('event_id', sa.Integer(), sa.ForeignKey('learning_notification_events.event_id'), nullable=False),
        sa.Column('receipt', sa.JSON(), nullable=False),
        sa.UniqueConstraint('draft_id', 'source_revision', 'student_account_id', name='uq_agent_plan_delivery_version'))
    op.create_table('agent_practice_previews',
        sa.Column('preview_id', sa.String(36), primary_key=True),
        sa.Column('account_id', sa.Integer(), sa.ForeignKey('accounts.account_id'), nullable=False),
        sa.Column('run_id', sa.String(36), sa.ForeignKey('agent_tool_runs.run_id'), nullable=False),
        sa.Column('config', sa.JSON(), nullable=False),
        sa.Column('class_id', sa.Integer(), sa.ForeignKey('classes.class_id')),
        sa.Column('whole_class', sa.Integer(), nullable=False),
        sa.Column('state', sa.String(20), nullable=False),
        sa.Column('recipient_count', sa.Integer(), nullable=False),
        sa.Column('action_id', sa.String(36), sa.ForeignKey('agent_tool_actions.action_id')),
        sa.Column('token', sa.String(36)), sa.Column('lease_until', sa.DateTime()),
        sa.Column('error', sa.String(200)), sa.Column('created_at', sa.DateTime(), nullable=False))
    op.create_table('agent_preview_students',
        sa.Column('preview_id', sa.String(36), sa.ForeignKey('agent_practice_previews.preview_id'), primary_key=True),
        sa.Column('student_id', sa.Integer(), sa.ForeignKey('students.student_id'), primary_key=True),
        sa.Column('parameters', sa.JSON()), sa.Column('basis_hash', sa.String(64)))
    for table in ('agent_plan_drafts', 'agent_plan_deliveries', 'agent_practice_previews'):
        op.create_index('ix_'+table+'_account_id', table, ['account_id'])
    op.create_index('ix_agent_practice_previews_state', 'agent_practice_previews', ['state'])


def downgrade():
    # Keep rollback safe: teacher plans cannot be represented by the old schema.
    if op.get_bind().scalar(sa.text("SELECT COUNT(*) FROM student_plans WHERE origin_kind='teacher'")):
        raise RuntimeError('已有教师计划，请保全数据并恢复匹配备份，不执行有损降级')
    for table in ('agent_preview_students', 'agent_practice_previews', 'agent_plan_deliveries'):
        op.drop_table(table)
    with op.batch_alter_table('student_plans') as batch:
        batch.drop_constraint(op.f('ck_student_plans_plan_origin'), type_='check')
        batch.drop_constraint('uq_student_plan_teacher_version', type_='unique')
        batch.drop_constraint('fk_student_plans_source_draft_id_agent_plan_drafts', type_='foreignkey')
        batch.drop_constraint('fk_student_plans_created_by_teacher_id_teachers', type_='foreignkey')
        for column in ('source_revision', 'source_draft_id', 'created_by_teacher_id', 'origin_kind'):
            batch.drop_column(column)
        batch.alter_column('run_id', existing_type=sa.Integer(), nullable=False)
    op.drop_table('agent_plan_drafts')
    op.drop_column('agent_tool_runs', 'scope')
