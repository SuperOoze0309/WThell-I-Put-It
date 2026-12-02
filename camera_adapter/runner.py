"""On-demand synthetic capture and durable outbox draining.

Capture and network work run independently. There is no daemon or startup
hook: the caller explicitly starts this runner and may stop it at any time.
"""

import sys
import threading
import time

from .client import UploadError, canonical_base_url, save_capture
from .outbox import OutboxConflict, OutboxError, OutboxFull, OutboxInvalidError, OutboxOversized
from .sources import SimulatedSource


def _log(message):
    print(message, file=sys.stderr, flush=True)


class _Drainer:
    def __init__(self, outbox, base_url, *, attempts, timeout, retry_delay):
        self.outbox = outbox
        if canonical_base_url(base_url) != outbox.base_url:
            raise ValueError("Queue belongs to a different local backend.")
        self.base_url = outbox.base_url
        self.attempts = attempts
        self.timeout = timeout
        # Even if the one-shot client is configured for zero delay, queued
        # mode must avoid spinning through rapid retries during an outage.
        self.retry_delay = max(0.25, retry_delay)
        self.stop = threading.Event()
        self.wake = threading.Event()
        self.producer_done = threading.Event()
        self.stats = {"delivered": 0, "rejected": 0}
        self._lock = threading.Lock()
        self._inflight = None
        self.thread = threading.Thread(target=self._run, name="where-outbox", daemon=True)

    def start(self):
        self.thread.start()

    def _wait(self, seconds=1):
        self.wake.wait(seconds)
        self.wake.clear()

    def _run(self):
        failures = 0
        lease = max(30, self.timeout * self.attempts + 8 * (self.attempts - 1) + 10)
        while not self.stop.is_set():
            try:
                item = self.outbox.claim_ready(lease_seconds=lease)
                if item is None:
                    counts = self.outbox.counts()
                    if self.producer_done.is_set() and counts["pending"] == 0 and counts["leased"] == 0:
                        return
                    self._wait()
                    continue
                with self._lock:
                    self._inflight = (item.request_id, item.lease_token)
                if self.stop.is_set():
                    self.outbox.mark_retry(item.request_id, item.lease_token, 0, "Interrupted")
                    return

                def on_retry(failed_attempt, max_attempts, delay_seconds):
                    if self.stop.is_set():
                        raise RuntimeError("Stopped")
                    _log(f"Upload attempt {failed_attempt}/{max_attempts} failed; retrying in {delay_seconds:g}s.")

                try:
                    save_capture(
                        self.base_url, item.observation, item.image, item.content_type, item.request_id,
                        attempts=self.attempts, timeout=self.timeout, retry_delay=self.retry_delay,
                        on_retry=on_retry,
                    )
                except UploadError as exc:
                    if self.stop.is_set():
                        self.outbox.mark_retry(item.request_id, item.lease_token, 0, "Interrupted; outcome may be unknown")
                        return
                    if exc.retryable:
                        failures += 1
                        delay = min(60.0, max(1.0, self.retry_delay) * (2 ** min(failures - 1, 6)))
                        self.outbox.mark_retry(item.request_id, item.lease_token, delay, "Temporary upload failure")
                        _log(f"Upload unavailable. Capture remains queued; retrying in {delay:g}s.")
                        # Limit attempts across different queued frames during an outage.
                        self.stop.wait(delay)
                    else:
                        failures = 0
                        reason = f"HTTP {exc.status_code}" if exc.status_code is not None else "Permanent upload error"
                        if self.outbox.mark_failed(item.request_id, item.lease_token, reason):
                            self.stats["rejected"] += 1
                        _log("A capture was rejected and retained as failed; continuing with other queued captures.")
                else:
                    failures = 0
                    if self.outbox.ack(item.request_id, item.lease_token):
                        self.stats["delivered"] += 1
                finally:
                    with self._lock:
                        self._inflight = None
                    self.wake.set()
            except OutboxError:
                _log("The local queue is unavailable; retained captures will be retried.")
                self.stop.wait(5)
            except Exception:
                # Leave a claimed item recoverable by its lease if an unexpected
                # problem occurs. Avoid logging record content or image bytes.
                _log("The queue worker encountered an error; retained captures will be retried.")
                self.stop.wait(5)

    def close(self):
        self.stop.set()
        self.wake.set()
        # Release an in-flight lease even if an interrupted request is still
        # finishing. Replaying the same request ID is safe if it did commit.
        with self._lock:
            inflight = self._inflight
        if inflight:
            try:
                self.outbox.mark_retry(*inflight, 0, "Interrupted; outcome may be unknown")
            except OutboxError:
                _log("Could not release the queue lease; it will be retried after the lease expires.")
        self.thread.join(timeout=2)


def run_scheduled(outbox, base_url, observation, *, interval, count=None, attempts=4,
                  timeout=10, retry_delay=0.5, source=None):
    """Capture on a timer and wait for pending uploads after a finite run."""
    source = source or SimulatedSource()
    worker = _Drainer(outbox, base_url, attempts=attempts, timeout=timeout, retry_delay=retry_delay)
    captured = 0
    held = None
    blocked = False
    interrupted = False
    worker.start()
    try:
        next_capture = time.monotonic()
        while count is None or captured < count:
            delay = next_capture - time.monotonic()
            if delay > 0:
                worker.stop.wait(delay)
            # Avoid acquiring a frame when the queue is already known to be full.
            warned = False
            while not outbox.has_capacity():
                counts = outbox.counts()
                if counts["failed"] and counts["pending"] == 0 and counts["leased"] == 0:
                    _log("The queue is full of failed captures. Stop and inspect or explicitly retry them before collecting more.")
                    blocked = True
                    break
                if not warned:
                    _log("The queue is full. Capture is paused until space is available.")
                    warned = True
                worker.stop.wait(1)
            if blocked:
                break
            held = source.capture()
            entry = {**observation, "observed_at": held.observed_at}
            warned = False
            while True:
                try:
                    outbox.enqueue(held, entry)
                    break
                except OutboxOversized:
                    _log("The frame exceeds the queue's total byte limit and was not queued. It will be discarded when collection stops; use a new queue with a larger limit.")
                    blocked = True
                    break
                except (OutboxConflict, OutboxInvalidError):
                    _log("The capture could not be queued because its ID or data is invalid. This frame will be discarded when collection stops.")
                    blocked = True
                    break
                except OutboxFull:
                    if not warned:
                        _log("A captured frame is held in memory while the queue is full. Stopping now discards this unqueued frame.")
                        warned = True
                    worker.stop.wait(1)
                except OutboxError:
                    if not warned:
                        _log("A captured frame is held in memory while the queue is unavailable. Stopping now discards this unqueued frame.")
                        warned = True
                    worker.stop.wait(5)
            if blocked:
                break
            held = None
            captured += 1
            worker.wake.set()
            # Avoid a burst of catch-up frames after a long queue pause.
            next_capture = time.monotonic() + interval
        worker.producer_done.set()
        worker.wake.set()
        if not blocked:
            while worker.thread.is_alive():
                worker.thread.join(timeout=1)
    except KeyboardInterrupt:
        interrupted = True
        if held is not None:
            _log("Interrupted with a frame not yet queued; that one in-memory frame was discarded.")
        _log("Interrupted. Persisted captures remain in the queue for a later drain.")
    finally:
        worker.close()
    return {"captured": captured, **worker.stats, "queue": outbox.counts(), "interrupted": interrupted, "blocked": blocked}


def drain(outbox, base_url, *, attempts=4, timeout=10, retry_delay=0.5):
    """Wait for the queued uploads without producing any new capture."""
    worker = _Drainer(outbox, base_url, attempts=attempts, timeout=timeout, retry_delay=retry_delay)
    interrupted = False
    worker.producer_done.set()
    worker.start()
    try:
        while worker.thread.is_alive():
            worker.thread.join(timeout=1)
    except KeyboardInterrupt:
        interrupted = True
        _log("Interrupted. Persisted captures remain in the queue for a later drain.")
    finally:
        worker.close()
    return {**worker.stats, "queue": outbox.counts(), "interrupted": interrupted}
