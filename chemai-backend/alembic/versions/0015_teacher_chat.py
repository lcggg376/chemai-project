"""Durable teacher chat; preserve existing business tables."""
from alembic import op
import sqlalchemy as sa
revision='0015'
down_revision='0014'
branch_labels=None
depends_on=None

def upgrade():
    op.create_table('teacher_chat_conversations',sa.Column('conversation_id',sa.Integer(),primary_key=True),sa.Column('account_id',sa.Integer(),sa.ForeignKey('accounts.account_id'),nullable=False),sa.Column('request_key',sa.String(100),nullable=False),sa.Column('title',sa.String(100),nullable=False),sa.Column('created_at',sa.DateTime(),nullable=False),sa.UniqueConstraint('account_id','request_key'))
    op.create_table('teacher_chat_messages',sa.Column('message_id',sa.Integer(),primary_key=True),sa.Column('conversation_id',sa.Integer(),sa.ForeignKey('teacher_chat_conversations.conversation_id'),nullable=False),sa.Column('role',sa.String(20),nullable=False),sa.Column('text',sa.Text(),nullable=False))
    op.create_table('teacher_chat_runs',sa.Column('run_id',sa.Integer(),primary_key=True),sa.Column('account_id',sa.Integer(),sa.ForeignKey('accounts.account_id'),nullable=False),sa.Column('conversation_id',sa.Integer(),sa.ForeignKey('teacher_chat_conversations.conversation_id'),nullable=False),sa.Column('question_id',sa.Integer(),sa.ForeignKey('teacher_chat_messages.message_id'),nullable=False),sa.Column('answer_id',sa.Integer(),sa.ForeignKey('teacher_chat_messages.message_id'),nullable=False,unique=True),sa.Column('request_key',sa.String(100),nullable=False),sa.Column('fingerprint',sa.String(64),nullable=False),sa.Column('state',sa.String(20),nullable=False),sa.Column('auth_version',sa.Integer(),nullable=False),sa.Column('token',sa.String(64)),sa.Column('lease_until',sa.DateTime()),sa.Column('error',sa.String(200)),sa.Column('created_at',sa.DateTime(),nullable=False),sa.UniqueConstraint('account_id','request_key'))
    op.create_index('uq_teacher_chat_active','teacher_chat_runs',['conversation_id'],unique=True,sqlite_where=sa.text("state IN ('queued','running')"))
    op.create_table('teacher_chat_events',sa.Column('event_id',sa.Integer(),primary_key=True),sa.Column('run_id',sa.Integer(),sa.ForeignKey('teacher_chat_runs.run_id'),nullable=False),sa.Column('sequence',sa.Integer(),nullable=False),sa.Column('kind',sa.String(30),nullable=False),sa.Column('data',sa.JSON(),nullable=False),sa.UniqueConstraint('run_id','sequence'))
    for table,col in [('teacher_chat_conversations','account_id'),('teacher_chat_messages','conversation_id'),('teacher_chat_events','run_id')]:
        op.create_index('ix_'+table+'_'+col,table,[col])

def downgrade():
    if op.get_bind().scalar(sa.text('SELECT count(*) FROM teacher_chat_conversations')):
        raise RuntimeError('教师会话已有数据，拒绝有损降级；请保留表或恢复完整备份')
    for name in ('teacher_chat_events','teacher_chat_runs','teacher_chat_messages','teacher_chat_conversations'):op.drop_table(name)
