"""Local operator diagnostics. Never generates AI or upgrades a database."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys

backend = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(backend))
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--database', required=True, type=Path)
parser.add_argument('--retry-delivery', type=int)
parser.add_argument('--reason', choices=['storage_recovered', 'temporary_error_resolved'])
args = parser.parse_args()
path = args.database.resolve()
if not path.is_file() or path.suffix != '.db':
    parser.error('必须显式指定已有 .db，不创建或迁移数据库')
if args.retry_delivery is None:
    with sqlite3.connect(path.as_uri()+'?mode=ro', uri=True) as db:
        result = {table: dict(db.execute(f'SELECT state,count(*) FROM {table} GROUP BY state')) for table in (
            'parent_report_versions', 'parent_runs', 'learning_notification_deliveries')}
        result['recent_failed_deliveries'] = [dict(zip(('delivery_id','event_id','scope','attempts','error'), row))
            for row in db.execute("SELECT delivery_id,event_id,scope_key,attempts,error FROM learning_notification_deliveries WHERE state='failed' ORDER BY delivery_id DESC LIMIT 20")]
    print(json.dumps(result, ensure_ascii=False, indent=2))
else:
    if args.retry_delivery < 1 or not args.reason:
        parser.error('重试必须指定正整数 --retry-delivery 和固定类别 --reason')
    from app.database import make_engine, make_session_factory, utcnow
    from app.parent_models import Delivery, NotificationEvent, PublicState
    from app.models import Account
    from app.services.diagnosis import write_transaction
    from app.services.learning_notifications import authorized
    engine = make_engine('sqlite:///'+path.as_posix())
    audit_path = path.with_suffix('.parent-ops.jsonl')
    def audit(phase, **detail):
        with audit_path.open('a', encoding='utf-8') as f:
            f.write(json.dumps({'time':datetime.now(timezone.utc).isoformat(), 'actor':'local_operator',
                'delivery_id':args.retry_delivery, 'reason':args.reason, 'phase':phase, **detail})+'\n')
    audit('requested')
    try:
        with make_session_factory(engine)() as db, write_transaction(db):
            obj = db.get(Delivery, args.retry_delivery)
            if obj is None or obj.state != 'failed':
                raise ValueError('只允许重试已最终失败的投递')
            previous_attempts = obj.attempts
            event = db.get(NotificationEvent, obj.event_id)
            source = db.get(PublicState, event.logical_key)
            if not authorized(db, db.get(Account, obj.account_id), event.student_id,
                    obj.binding_id, obj.access_epoch, event.payload) or source is None or source.revision != event.source_revision:
                obj.state, obj.error = 'cancelled', 'authorization_or_source_changed'
            else:
                obj.state, obj.attempts, obj.next_attempt, obj.error = 'queued', 0, utcnow(), 'operator_retry'
            result = {'state':obj.state, 'event_id':obj.event_id, 'scope':obj.scope_key, 'previous_attempts':previous_attempts}
        audit('committed', **result)
        print(json.dumps(result))
    except Exception as exc:
        audit('failed', category=type(exc).__name__)
        raise SystemExit('操作未完成：'+type(exc).__name__) from None
    finally:
        engine.dispose()
