"""Persistent adaptive sessions, model tasks and revisioned learning evidence."""
from sqlalchemy import Boolean, CheckConstraint, ForeignKey, Integer, JSON, Numeric, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from .database import Base, UTCDateTime, utcnow


class PracticeAssignment(Base):
    __tablename__ = 'practice_assignments'
    __table_args__ = (UniqueConstraint('teacher_id', 'request_key'),)
    assignment_id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey('schools.school_id'))
    teacher_id: Mapped[int] = mapped_column(ForeignKey('teachers.teacher_id'))
    request_key: Mapped[str] = mapped_column(String(100))
    request_hash: Mapped[str] = mapped_column(String(64))
    config: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)


class PracticeRecipient(Base):
    __tablename__ = 'practice_recipients'
    __table_args__ = (UniqueConstraint('assignment_id', 'student_id'),)
    recipient_id: Mapped[int] = mapped_column(primary_key=True)
    assignment_id: Mapped[int] = mapped_column(ForeignKey('practice_assignments.assignment_id'))
    student_id: Mapped[int] = mapped_column(ForeignKey('students.student_id'))


class PracticeSession(Base):
    __tablename__ = 'practice_sessions'
    __table_args__ = (UniqueConstraint('student_id', 'request_key'), UniqueConstraint('assignment_id', 'student_id'),
                     CheckConstraint('target_count BETWEEN 1 AND 20', name='practice_target'),
                     CheckConstraint("mode IN ('adaptive','review','reinforcement')",name='practice_mode'))
    session_id: Mapped[int] = mapped_column(primary_key=True)
    school_id: Mapped[int] = mapped_column(ForeignKey('schools.school_id'))
    student_id: Mapped[int] = mapped_column(ForeignKey('students.student_id'), index=True)
    teacher_id: Mapped[int] = mapped_column(ForeignKey('teachers.teacher_id'), index=True)
    assignment_id: Mapped[int | None] = mapped_column(ForeignKey('practice_assignments.assignment_id'))
    request_key: Mapped[str] = mapped_column(String(100))
    request_hash: Mapped[str] = mapped_column(String(64))
    config: Mapped[dict] = mapped_column(JSON)
    target_count: Mapped[int] = mapped_column(Integer)
    state: Mapped[str] = mapped_column(String(30), default='active')
    ended_reason: Mapped[str | None] = mapped_column(String(40))
    revision: Mapped[int] = mapped_column(Integer, default=0)
    counted: Mapped[bool] = mapped_column(Boolean, default=False)
    mode: Mapped[str] = mapped_column(String(20), default='adaptive')
    created_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)
    ended_at: Mapped[object | None] = mapped_column(UTCDateTime())


class PracticeItem(Base):
    __tablename__ = 'practice_items'
    __table_args__ = (UniqueConstraint('session_id', 'position', name='uq_practice_items_session_id_position'),
                     UniqueConstraint('session_id', 'question_id', name='uq_practice_items_session_id_question_id'))
    item_id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey('practice_sessions.session_id'), index=True)
    question_id: Mapped[int] = mapped_column(ForeignKey('questions.question_id', ondelete='RESTRICT'))
    position: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSON)
    reason: Mapped[dict] = mapped_column(JSON)
    state: Mapped[str] = mapped_column(String(20), default='available')


class PracticeAnswer(Base):
    __tablename__ = 'practice_answers'
    __table_args__ = (CheckConstraint('score IS NULL OR (score >= 0 AND score <= 10)', name='practice_score'),)
    answer_id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(ForeignKey('practice_items.item_id'), unique=True)
    draft: Mapped[dict] = mapped_column(JSON, default=dict)
    draft_revision: Mapped[int] = mapped_column(Integer, default=0)
    submitted: Mapped[dict | None] = mapped_column(JSON)
    submit_key: Mapped[str | None] = mapped_column(String(100))
    submit_hash: Mapped[str | None] = mapped_column(String(64))
    submitted_at: Mapped[object | None] = mapped_column(UTCDateTime())
    state: Mapped[str] = mapped_column(String(30), default='draft')
    ai_result: Mapped[dict | None] = mapped_column(JSON)
    score: Mapped[object | None] = mapped_column(Numeric(5, 2))
    feedback: Mapped[str | None] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(Integer, default=0)


class PracticeJob(Base):
    __tablename__ = 'practice_jobs'
    __table_args__ = (UniqueConstraint('session_id', 'kind', 'job_key'),)
    job_id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey('practice_sessions.session_id'), index=True)
    answer_id: Mapped[int | None] = mapped_column(ForeignKey('practice_answers.answer_id'))
    kind: Mapped[str] = mapped_column(String(20))
    job_key: Mapped[str] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(30), default='pending', index=True)
    payload: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict | None] = mapped_column(JSON)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    token: Mapped[str | None] = mapped_column(String(64))
    lease_until: Mapped[object | None] = mapped_column(UTCDateTime())
    next_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)
    error: Mapped[str | None] = mapped_column(String(150))
    created_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)


class PracticeReviewEvent(Base):
    __tablename__ = 'practice_review_events'
    event_id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int | None] = mapped_column(ForeignKey('practice_sessions.session_id'))
    answer_id: Mapped[int | None] = mapped_column(ForeignKey('practice_answers.answer_id'))
    teacher_id: Mapped[int] = mapped_column(ForeignKey('teachers.teacher_id'))
    detail: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)


class PracticeWrongContribution(Base):
    __tablename__ = 'practice_wrong_contributions'
    contribution_id: Mapped[int] = mapped_column(primary_key=True)
    answer_id: Mapped[int] = mapped_column(ForeignKey('practice_answers.answer_id'), unique=True)
    wrong_id: Mapped[int | None] = mapped_column(ForeignKey('wrong_books.wrong_id'))
    active: Mapped[bool] = mapped_column(Boolean)
    revision: Mapped[int] = mapped_column(Integer)


class KnowledgeMastery(Base):
    __tablename__ = 'knowledge_mastery'
    __table_args__ = (UniqueConstraint('student_id', 'teacher_id', 'knowledge_point'),)
    mastery_id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey('students.student_id'))
    teacher_id: Mapped[int] = mapped_column(ForeignKey('teachers.teacher_id'))
    knowledge_point: Mapped[str] = mapped_column(String(100))
    sample_count: Mapped[int] = mapped_column(Integer)
    correct_count: Mapped[int] = mapped_column(Integer)
    updated_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)


# Domain checks supplement FKs for direct ORM writes as well as HTTP routes.
from sqlalchemy import event
from sqlalchemy.orm import Session


@event.listens_for(Session, 'before_flush')
def validate_practice(db, context, instances):
    from sqlalchemy import inspect
    from .models import Student, Teacher, Question, WrongBook
    for obj in db.new.union(db.dirty):
        if obj in db.deleted:
            continue
        if isinstance(obj, (PracticeSession, PracticeAssignment)):
            teacher = db.get(Teacher, obj.teacher_id)
            if not teacher or teacher.school_id != obj.school_id:
                raise ValueError('练习教师必须属于同校')
        if isinstance(obj, PracticeSession):
            student = db.get(Student, obj.student_id)
            if not student or student.school_id != obj.school_id:
                raise ValueError('练习学生必须属于同校')
            if obj.assignment_id:
                assignment = db.get(PracticeAssignment, obj.assignment_id)
                if not assignment or assignment.teacher_id != obj.teacher_id or assignment.school_id != obj.school_id:
                    raise ValueError('练习布置来源不匹配')
        if isinstance(obj, PracticeRecipient):
            assignment = db.get(PracticeAssignment, obj.assignment_id)
            student = db.get(Student, obj.student_id)
            if not assignment or not student or assignment.school_id != student.school_id:
                raise ValueError('练习接收人必须属于同校')
        if isinstance(obj, PracticeJob) and obj.answer_id:
            answer = db.get(PracticeAnswer, obj.answer_id)
            item = db.get(PracticeItem, answer.item_id) if answer else None
            if not item or item.session_id != obj.session_id:
                raise ValueError('批改任务作答与会话不匹配')
        if isinstance(obj, PracticeReviewEvent) and obj in db.dirty and db.is_modified(obj):
            raise ValueError('复核审计只允许追加')
        if isinstance(obj, WrongBook) and obj.historical_error_count is not None and not db.info.get('practice_wrong_sync'):
            history = inspect(obj).attrs.error_count.history
            if history.added and history.deleted:
                obj.historical_error_count += history.added[0] - history.deleted[0]
                if obj.historical_error_count < 0:
                    raise ValueError('不能由考试写入撤销练习错题贡献')
        if isinstance(obj, PracticeItem):
            session = db.get(PracticeSession, obj.session_id)
            question = db.get(Question, obj.question_id)
            if not session or not question or question.teacher_id != session.teacher_id or question.school_id != session.school_id:
                raise ValueError('练习题目不属于负责教师')
        if isinstance(obj, WrongBook) and obj.first_practice_answer_id:
            answer = db.get(PracticeAnswer, obj.first_practice_answer_id)
            item = db.get(PracticeItem, answer.item_id) if answer else None
            session = db.get(PracticeSession, item.session_id) if item else None
            if not session or session.student_id != obj.student_id or item.question_id != obj.question_id or answer.score is None or answer.score >= 10:
                raise ValueError('练习错题来源必须为本人本题已确认错误')
