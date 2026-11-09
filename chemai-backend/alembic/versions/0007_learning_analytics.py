"""Teacher learning warnings and persistent daily checks.

Revision ID: 0007
Revises: 0006
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.schema import CreateTable, CreateIndex

revision = '0007'
down_revision = '0006'
branch_labels = depends_on = None


def rename_practice_constraints(upgrading):
    # Frozen mappings. Preserve both same-named constraints, as in 0002.
    if op.get_context().as_sql:
        raise RuntimeError('0007需要在线连接；请先停服备份数据库')
    bind = op.get_bind()
    metadata = sa.MetaData()
    original = sa.Table('practice_items', metadata, autoload_with=bind)
    replacement = original.to_metadata(metadata, name='_chemai_0007_practice_items')
    for constraint in replacement.constraints:
        if isinstance(constraint, sa.UniqueConstraint):
            columns = tuple(c.name for c in constraint.columns)
            if columns in (('session_id', 'position'), ('session_id', 'question_id')):
                suffix = '_'.join(columns) if upgrading else 'session_id'
                constraint.name = f'uq_practice_items_{suffix}'
    bind.execute(CreateTable(replacement))
    names = [c.name for c in original.columns]
    bind.execute(replacement.insert().from_select(names, sa.select(*original.c)))
    op.drop_table('practice_items')
    op.rename_table(replacement.name, 'practice_items')
    for index in original.indexes:
        bind.execute(CreateIndex(index))


def upgrade():
    rename_practice_constraints(True)
    op.create_table('warning_logs',
        sa.Column('warning_id', sa.Integer(), primary_key=True),
        sa.Column('school_id', sa.Integer(), nullable=False),
        sa.Column('teacher_id', sa.Integer(), nullable=False),
        sa.Column('class_id', sa.Integer(), nullable=False),
        sa.Column('student_id', sa.Integer(), nullable=False),
        sa.Column('type', sa.String(40), nullable=False),
        sa.Column('level', sa.String(20), nullable=False),
        sa.Column('status', sa.String(20), nullable=False),
        sa.Column('original_evidence', sa.JSON(), nullable=False),
        sa.Column('current_evidence', sa.JSON(), nullable=False),
        sa.Column('condition_active', sa.Boolean(), nullable=False),
        sa.Column('first_detected_at', sa.DateTime(), nullable=False),
        sa.Column('last_checked_at', sa.DateTime(), nullable=False),
        sa.Column('processed_by', sa.Integer(), sa.ForeignKey('accounts.account_id')),
        sa.Column('processed_at', sa.DateTime()), sa.Column('note', sa.Text()),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.ForeignKeyConstraint(['teacher_id','school_id'], ['teachers.teacher_id','teachers.school_id']),
        sa.ForeignKeyConstraint(['student_id','school_id'], ['students.student_id','students.school_id']),
        sa.ForeignKeyConstraint(['class_id','school_id'], ['classes.class_id','classes.school_id']),
        sa.CheckConstraint("status IN ('pending','processed','ignored')", name='warning_status'),
        sa.CheckConstraint("level IN ('info','warning','critical')", name='warning_level'),
        sa.CheckConstraint("type IN ('no_login','score_drop','high_error_rate','consecutive_low_score')", name='warning_type'),
        sa.CheckConstraint('revision >= 0', name='warning_revision'))
    op.create_index('uq_warning_pending', 'warning_logs', ['teacher_id','student_id','type'], unique=True,
                    sqlite_where=sa.text("status = 'pending'"))
    op.create_index('ix_warning_scope', 'warning_logs', ['teacher_id','class_id','status'])
    op.create_table('warning_check_runs',
        sa.Column('run_id', sa.Integer(), primary_key=True),
        sa.Column('request_key', sa.String(250), nullable=False, unique=True),
        sa.Column('request_hash', sa.String(64), nullable=False),
        sa.Column('scope', sa.JSON(), nullable=False), sa.Column('origin', sa.String(10), nullable=False),
        sa.Column('teacher_id', sa.Integer(), nullable=False), sa.Column('school_id', sa.Integer(), nullable=False),
        sa.Column('class_id', sa.Integer(), nullable=False), sa.Column('state', sa.String(20), nullable=False),
        sa.Column('cursor', sa.Integer(), nullable=False), sa.Column('student_ids', sa.JSON()),
        sa.Column('token', sa.String(64)), sa.Column('lease_until', sa.DateTime()),
        sa.Column('attempts', sa.Integer(), nullable=False), sa.Column('error_code', sa.String(100)),
        sa.Column('created_at', sa.DateTime(), nullable=False), sa.Column('as_of', sa.DateTime()),
        sa.Column('finished_at', sa.DateTime()),
        sa.ForeignKeyConstraint(['teacher_id','school_id'], ['teachers.teacher_id','teachers.school_id']),
        sa.ForeignKeyConstraint(['class_id','school_id'], ['classes.class_id','classes.school_id']),
        sa.CheckConstraint("state IN ('queued','running','completed','failed','cancelled')", name='warning_run_state'),
        sa.CheckConstraint("origin IN ('daily','manual')", name='warning_run_origin'))
    op.create_index('ix_warning_run_queue', 'warning_check_runs', ['state','lease_until'])
    op.create_table('warning_check_results',
        sa.Column('result_id', sa.Integer(), primary_key=True),
        sa.Column('run_id', sa.Integer(), sa.ForeignKey('warning_check_runs.run_id'), nullable=False),
        sa.Column('student_id', sa.Integer(), sa.ForeignKey('students.student_id'), nullable=False),
        sa.Column('type', sa.String(40), nullable=False), sa.Column('outcome', sa.String(30), nullable=False),
        sa.Column('warning_id', sa.Integer(), sa.ForeignKey('warning_logs.warning_id')),
        sa.Column('evidence', sa.JSON(), nullable=False), sa.Column('checked_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('run_id','student_id','type',name='uq_warning_check_result'))
    op.create_index('ix_warning_check_results_run_id', 'warning_check_results', ['run_id'])
    op.create_table('warning_events',
        sa.Column('event_id', sa.Integer(), primary_key=True),
        sa.Column('warning_id', sa.Integer(), sa.ForeignKey('warning_logs.warning_id'), nullable=False),
        sa.Column('run_id', sa.Integer(), sa.ForeignKey('warning_check_runs.run_id')),
        sa.Column('actor_account_id', sa.Integer(), sa.ForeignKey('accounts.account_id')),
        sa.Column('request_key', sa.String(100)), sa.Column('request_hash', sa.String(64)),
        sa.Column('kind', sa.String(30), nullable=False), sa.Column('detail', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('actor_account_id','request_key',name='uq_warning_process_request'))
    op.create_index('ix_warning_events_warning_id', 'warning_events', ['warning_id'])


def downgrade():
    for name in ('warning_events','warning_check_results','warning_check_runs','warning_logs'):
        op.drop_table(name)
    rename_practice_constraints(False)
