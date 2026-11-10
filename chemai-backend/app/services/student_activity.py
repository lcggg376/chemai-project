"""Server-timed foreground heartbeats; never infers historical study duration."""
from datetime import datetime, time, timedelta
from .parent_evidence import LOCAL
from sqlalchemy import select
from ..parent_models import ActivityClock, ActivityDay
from ..database import utcnow




def heartbeat(db, account_id, now=None, event='heartbeat'):
    now = now or utcnow()
    obj = db.get(ActivityClock, account_id)
    if obj is None:
        db.add(ActivityClock(account_id=account_id, last_seen=now, active=0 if event=='pause' else 1))
        start = now
    else:
        elapsed = (now-obj.last_seen).total_seconds()
        start = max(obj.last_seen, now-timedelta(seconds=30)) if event == 'heartbeat' and obj.active and 0 < elapsed <= 45 else now
        obj.active = 0 if event == 'pause' else 1
        if now > obj.last_seen:
            obj.last_seen = now
    cursor = start
    while cursor <= now:
        day = cursor.astimezone(LOCAL).date()
        boundary = datetime.combine(day+timedelta(days=1), time(), LOCAL)
        end = min(now, boundary)
        row = db.scalar(select(ActivityDay).where(ActivityDay.account_id == account_id, ActivityDay.day == day.isoformat()))
        if row is None:
            row = ActivityDay(account_id=account_id, day=day.isoformat(), seconds=0)
            db.add(row)
        row.seconds = min(86400, row.seconds+max(0, int((end-cursor).total_seconds())))
        if end >= now:
            break
        cursor = end
    return {'saved': True}
