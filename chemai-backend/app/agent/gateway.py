from datetime import timedelta
from fastapi import HTTPException
from ..database import utcnow
from ..student_models import StudentRateLimit
from ..services.student_evidence import identity


def consume(db, user):
    """Call only inside the message creation write transaction, after dedup."""
    identity(db, user)
    now = utcnow()
    key = f'agent:chat:{user.account_id}'
    row = db.get(StudentRateLimit, key)
    if row is None:
        row = StudentRateLimit(key=key, expires_at=now+timedelta(seconds=60), count=0)
        db.add(row)
    elif row.expires_at <= now:
        row.count, row.expires_at = 0, now+timedelta(seconds=60)
    if row.count >= 12:
        raise HTTPException(429, '提问较频繁，请稍后再试', headers={
            'Retry-After': str(max(1, int((row.expires_at-now).total_seconds())))})
    row.count += 1
