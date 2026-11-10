"""Bounded best-effort JSONL audit. Never log student text or credentials."""
import json
import os
import queue
import threading
from pathlib import Path
from ..database import utcnow

SENSITIVE = ('password', 'phone', 'token', 'key', 'secret', 'authorization', 'answer', 'draft', 'problem', 'text', 'content')


def redact(value):
    if isinstance(value, dict):
        return {str(k): '***' if any(s in str(k).lower() for s in SENSITIVE) else redact(v)
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value[:20]]
    if isinstance(value, str):
        return value[:200]
    return value


class Audit:
    def __init__(self, path):
        self.path = Path(path)
        self.queue = queue.Queue(maxsize=100)
        self.dropped = 0
        self.thread = threading.Thread(target=self._write, daemon=True, name='agent-audit')
        self.thread.start()

    def emit(self, **entry):
        try:
            self.queue.put_nowait({'timestamp': utcnow().isoformat(), **redact(entry)})
        except queue.Full:
            self.dropped += 1

    def _write(self):
        while True:
            row = self.queue.get()
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open('a', encoding='utf-8') as f:
                    f.write(json.dumps(row, ensure_ascii=False)+'\n')
            except (OSError, ValueError, TypeError):
                self.dropped += 1
            finally:
                self.queue.task_done()


_instances = {}
_lock = threading.Lock()


def logger():
    from .storage import root
    path = str(root()/'audit/agent.jsonl')
    with _lock:
        if path not in _instances:
            _instances[path] = Audit(path)
        return _instances[path]
