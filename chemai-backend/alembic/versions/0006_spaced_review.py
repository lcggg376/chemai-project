"""Persistent spaced review and reinforcement; retain legacy plan history.

Revision ID: 0006
Revises: 0005
"""
from alembic import op
import sqlalchemy as sa
from datetime import datetime, timezone
import json

revision = '0006'
down_revision = '0005'
branch_labels = depends_on = None


def upgrade():
    for column in [sa.Column('revision', sa.Integer(), nullable=False, server_default='0'),
                   sa.Column('cycle', sa.Integer(), nullable=False, server_default='0'),
                   sa.Column('mastery_source', sa.String(30)), sa.Column('mastery_source_id', sa.String(100)),
                   sa.Column('baseline', sa.JSON(), nullable=False, server_default='{}')]:
        op.add_column('review_plans', column)
    op.add_column('practice_sessions', sa.Column('mode', sa.String(20), nullable=False, server_default='adaptive'))
    with op.batch_alter_table('practice_sessions') as batch:
        batch.create_check_constraint('practice_mode',"mode IN ('adaptive','review','reinforcement')")
    op.create_table('review_events',
        sa.Column('event_id', sa.Integer(), primary_key=True),
        sa.Column('plan_id', sa.Integer(), sa.ForeignKey('review_plans.plan_id'), nullable=False),
        sa.Column('source_key', sa.String(100), nullable=False),
        sa.Column('source_revision', sa.Integer(), nullable=False), sa.Column('kind', sa.String(30), nullable=False),
        sa.Column('payload', sa.JSON(), nullable=False), sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.UniqueConstraint('plan_id', 'source_key', 'source_revision', name='uq_review_event_source'))
    op.create_index('ix_review_events_plan_id', 'review_events', ['plan_id'])
    op.create_table('review_links',
        sa.Column('link_id', sa.Integer(), primary_key=True),
        sa.Column('plan_id', sa.Integer(), sa.ForeignKey('review_plans.plan_id'), nullable=False),
        sa.Column('session_id', sa.Integer(), sa.ForeignKey('practice_sessions.session_id'), nullable=False, unique=True),
        sa.Column('cycle', sa.Integer(), nullable=False), sa.Column('plan_revision', sa.Integer(), nullable=False),
        sa.Column('start_sequence', sa.Integer(), nullable=False), sa.Column('active', sa.Boolean(), nullable=False),
        sa.Column('due_at', sa.DateTime(), nullable=False), sa.CheckConstraint('cycle >= 0', name='review_link_cycle'))
    op.create_index('uq_review_active_plan', 'review_links', ['plan_id'], unique=True, sqlite_where=sa.text('active = 1'))
    op.create_table('reinforcement_links',
        sa.Column('link_id', sa.Integer(), primary_key=True),
        sa.Column('session_id', sa.Integer(), sa.ForeignKey('practice_sessions.session_id'), nullable=False, unique=True),
        sa.Column('plan_id', sa.Integer(), sa.ForeignKey('review_plans.plan_id'), nullable=False),
        sa.Column('cycle', sa.Integer(), nullable=False), sa.Column('snapshot', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False))
    op.create_index('ix_reinforcement_links_plan_id', 'reinforcement_links', ['plan_id'])
    op.create_table('review_exam_contributions',
        sa.Column('answer_id',sa.Integer(),sa.ForeignKey('student_answers.answer_id'),primary_key=True),
        sa.Column('wrong_id',sa.Integer(),sa.ForeignKey('wrong_books.wrong_id')),
        sa.Column('active',sa.Boolean(),nullable=False),sa.Column('fingerprint',sa.String(64),nullable=False))
    connection = op.get_bind()
    now = datetime.now(timezone.utc).replace(tzinfo=None).isoformat(' ')
    exam_rows=connection.execute(sa.text('''SELECT a.answer_id, a.score, a.student_answer,
        r.student_id, s.school_id, i.question_id, i.max_score FROM student_answers a
        JOIN exam_records r ON r.record_id=a.record_id JOIN students s ON s.student_id=r.student_id JOIN exam_paper_questions i ON i.item_id=a.item_id
        WHERE r.completed_at IS NOT NULL''')).mappings().all()
    groups={}
    for row in exam_rows:
        if row['score']<row['max_score']:
            groups.setdefault((row['student_id'],row['question_id']),[]).append(row)
    for (student_id,question_id), rows in groups.items():
        old=connection.execute(sa.text('SELECT wrong_id,historical_error_count,error_count FROM wrong_books WHERE student_id=:s AND question_id=:q'),{'s':student_id,'q':question_id}).mappings().first()
        if old:
            # Legacy counts are already evidence; only fill missing known errors.
            current=old['historical_error_count'] if old['historical_error_count'] is not None else old['error_count']
            extra=max(0,len(rows)-current)
            connection.execute(sa.text('UPDATE wrong_books SET historical_error_count=:h,error_count=error_count+:e WHERE wrong_id=:w'),{'h':current+extra,'e':extra,'w':old['wrong_id']})
        else:
            connection.execute(sa.text('''INSERT INTO wrong_books
                (school_id,student_id,question_id,first_answer_id,error_count,historical_error_count,is_mastered,created_at,updated_at)
                VALUES (:school,:student,:question,:answer,:count,:count,0,:now,:now)'''),
                {'school':rows[0]['school_id'],'student':student_id,'question':question_id,'answer':rows[0]['answer_id'],'count':len(rows),'now':now})
    import hashlib
    from decimal import Decimal
    for row in exam_rows:
        wrong_id=connection.scalar(sa.text('SELECT wrong_id FROM wrong_books WHERE student_id=:s AND question_id=:q'),{'s':row['student_id'],'q':row['question_id']})
        # Match runtime digest string format for migration idempotency.
        fingerprint=hashlib.sha256(json.dumps([str(Decimal(str(row['score'])).quantize(Decimal('.01'))),row['student_answer']],sort_keys=True,ensure_ascii=False).encode()).hexdigest()
        connection.execute(sa.text('INSERT INTO review_exam_contributions(answer_id,wrong_id,active,fingerprint) VALUES (:a,:w,:active,:f)'),
            {'a':row['answer_id'],'w':wrong_id,'active':row['score']<row['max_score'],'f':fingerprint})
    # Existing counts and dates remain authoritative migration baselines.
    connection.execute(sa.text("""INSERT INTO review_plans
        (wrong_id,review_level,status,first_review_at,next_review_at,completed_at,consecutive_correct,
         consecutive_errors,history,created_at,updated_at,revision,cycle,baseline,mastery_source)
        SELECT w.wrong_id, CASE WHEN w.is_mastered THEN 5 ELSE 0 END,
         CASE WHEN w.is_mastered THEN 'done' ELSE 'pending' END,:now,
         CASE WHEN w.is_mastered THEN NULL ELSE :now END,CASE WHEN w.is_mastered THEN :now ELSE NULL END,
         0,0,'[]',:now,:now,0,0,'{}',CASE WHEN w.is_mastered THEN 'legacy' ELSE NULL END
        FROM wrong_books w WHERE NOT EXISTS (SELECT 1 FROM review_plans p WHERE p.wrong_id=w.wrong_id)"""), {'now': now})
    for row in connection.execute(sa.text('SELECT * FROM review_plans')).mappings().all():
        baseline = {key: row[key] for key in ('review_level','status','next_review_at','completed_at','consecutive_correct','consecutive_errors')}
        baseline['started'] = bool(row['history'] and json.loads(row['history']))
        baseline['cycle'] = 0
        connection.execute(sa.text('UPDATE review_plans SET baseline=:b, mastery_source=:s WHERE plan_id=:p'),
            {'b': json.dumps(baseline), 's': 'legacy' if row['status']=='done' else None, 'p': row['plan_id']})


def downgrade():
    connection=op.get_bind()
    if connection.scalar(sa.text('SELECT COUNT(*) FROM review_events')) or connection.scalar(
        sa.text("SELECT COUNT(*) FROM practice_sessions WHERE mode != 'adaptive'")):
        raise RuntimeError('已有复习或强化练习历史，不能无损降级；请先备份并导出记录')
    op.drop_table('review_exam_contributions')
    op.drop_table('reinforcement_links')
    op.drop_table('review_links')
    op.drop_table('review_events')
    with op.batch_alter_table('practice_sessions') as batch:
        batch.drop_constraint('practice_mode',type_='check')
        batch.drop_column('mode')
    with op.batch_alter_table('review_plans') as batch:
        for name in ('baseline','mastery_source_id','mastery_source','cycle','revision'):
            batch.drop_column(name)
