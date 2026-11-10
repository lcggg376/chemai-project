"""Small bounded parent pool; inbox delivery never waits for model completion."""
import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from . import parent_reports, parent_assistant, learning_notifications

from .parent_runtime import capacity

log = logging.getLogger(__name__)


class ParentWorker:
    def __init__(self, factory):
        self.factory, self.stop_event = factory, threading.Event()
        self.thread = None
        self.capacity = capacity()
        self.pool = ThreadPoolExecutor(max_workers=self.capacity, thread_name_prefix='parent-ai')

    def start(self):
        self.thread = threading.Thread(target=self.loop, name='parent-lms', daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=3)
        self.pool.shutdown(wait=False, cancel_futures=True)

    def loop(self):
        futures, last_tick, cursor, choice = [], 0, 0, 0
        while not self.stop_event.is_set():
            try:
                for f in futures:
                    if f.done():
                        f.result()
                futures = [f for f in futures if not f.done()]
                for _ in range(30):
                    if not learning_notifications.process_one(self.factory):
                        break
                if time.monotonic()-last_tick >= 60:
                    parent_reports.schedule(self.factory)
                    learning_notifications.enqueue_reviews(self.factory)
                    cursor = parent_reports.reconcile(self.factory, cursor)
                    last_tick = time.monotonic()
                while len(futures) < self.capacity:
                    runner = parent_assistant.process_one if choice % 2 else parent_reports.process_one
                    choice += 1
                    futures.append(self.pool.submit(runner, self.factory))
            except Exception as exc:
                # IDs/states live in durable tables; never log raw request/provider text.
                log.warning('parent_worker_failure category=%s', type(exc).__name__)
                futures = [f for f in futures if not f.done()]
            self.stop_event.wait(1)
