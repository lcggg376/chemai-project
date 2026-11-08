"""Persistent review links and append-only revisioned review facts."""
from sqlalchemy import ForeignKey, Integer, JSON, String, UniqueConstraint, Index, event, CheckConstraint, Boolean, text
from sqlalchemy.orm import Mapped, mapped_column, Session
from .database import Base, UTCDateTime, utcnow


class ReviewEvent(Base):
    __tablename__ = 'review_events'
    __table_args__ = (UniqueConstraint('plan_id', 'source_key', 'source_revision',name='uq_review_event_source'),)
    event_id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey('review_plans.plan_id'), index=True)
    source_key: Mapped[str] = mapped_column(String(100))
    source_revision: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(30))
    payload: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)


class ReviewLink(Base):
    __tablename__ = 'review_links'
    __table_args__ = (UniqueConstraint('session_id'), CheckConstraint('cycle >= 0', name='review_link_cycle'),
        Index('uq_review_active_plan', 'plan_id', unique=True, sqlite_where=text('active = 1')))
    link_id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey('review_plans.plan_id'))
    session_id: Mapped[int] = mapped_column(ForeignKey('practice_sessions.session_id'))
    cycle: Mapped[int] = mapped_column(Integer)
    plan_revision: Mapped[int] = mapped_column(Integer)
    start_sequence: Mapped[int] = mapped_column(Integer)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    due_at: Mapped[object] = mapped_column(UTCDateTime())


class ReinforcementLink(Base):
    __tablename__ = 'reinforcement_links'
    link_id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[int] = mapped_column(ForeignKey('practice_sessions.session_id'), unique=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey('review_plans.plan_id'), index=True)
    cycle: Mapped[int] = mapped_column(Integer)
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[object] = mapped_column(UTCDateTime(), default=utcnow)


class ReviewExamContribution(Base):
    __tablename__ = 'review_exam_contributions'
    answer_id: Mapped[int] = mapped_column(ForeignKey('student_answers.answer_id'), primary_key=True)
    wrong_id: Mapped[int | None] = mapped_column(ForeignKey('wrong_books.wrong_id'))
    active: Mapped[bool] = mapped_column(Boolean)
    fingerprint: Mapped[str] = mapped_column(String(64))


@event.listens_for(Session, 'before_flush')
def validate_review(db, context, instances):
    from .models import ReviewPlan, WrongBook, Question
    from .practice_models import PracticeSession
    for obj in db.new.union(db.dirty).union(db.deleted):
        if isinstance(obj, ReviewEvent) and (obj in db.deleted or obj in db.dirty and db.is_modified(obj)):
            raise ValueError('复习事件只允许追加')
        if isinstance(obj, (ReviewLink, ReinforcementLink)) and obj not in db.deleted:
            plan = db.get(ReviewPlan, obj.plan_id)
            wrong = db.get(WrongBook, plan.wrong_id) if plan else None
            practice = db.get(PracticeSession, obj.session_id)
            if not wrong or not practice or wrong.student_id != practice.student_id or wrong.school_id != practice.school_id:
                raise ValueError('复习来源必须属于同一学生与学校')
            if db.get(Question,wrong.question_id).teacher_id != practice.teacher_id:
                raise ValueError('复习来源必须属于负责教师')
