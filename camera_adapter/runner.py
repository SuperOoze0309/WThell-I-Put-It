"""On-demand synthetic capture and durable outbox draining.

Capture and network work run independently. There is no daemon or startup
hook: the caller explicitly starts this runner and may stop it at any time.
"""

import sys
import math
import threading
import time

from .client import UploadError, canonical_base_url, save_capture
from .outbox import OutboxConflict, OutboxError, OutboxFull, OutboxInvalidError, OutboxOversized
from .sources import SimulatedSource
from .timing import Cadence, MIN_PERIOD, MAX_PERIOD


def _log(message):
    print(message, file=sys.stderr, flush=True)


def _terminal_full(outbox):
    counts = outbox.counts()
    return bool(counts["failed"] and counts["pending"] == 0 and counts["leased"] == 0)


def _wait_capacity(outbox, worker):
    """Wait before sampling when the queue is already known to be full."""
    paused = False
    while not outbox.has_capacity():
        if _terminal_full(outbox):
            _log("The queue is full of failed captures. Stop and inspect or explicitly retry them before collecting more.")
            return False, paused
        if not paused:
            _log("The queue is full. Capture is paused until space is available.")
        paused = True
        worker.stop.wait(1)
    return True, paused


def _enqueue_held(outbox, worker, capture, observation, *, label):
    """Retain a captured event in memory until queued or explicitly blocked."""
    waited = warned = False
    while True:
        try:
            outbox.enqueue(capture, observation)
            return True, waited
        except OutboxOversized:
            _log(f"The {label} exceeds the queue's total byte limit and was not queued. It will be discarded when collection stops. Use a new queue with a larger limit.")
            return False, waited
        except (OutboxConflict, OutboxInvalidError):
            _log(f"The {label} could not be queued because its ID or data is invalid. It will be discarded when collection stops.")
            return False, waited
        except OutboxFull:
            try:
                terminal = _terminal_full(outbox)
            except OutboxError:
                terminal = False
            if terminal:
                _log(f"The queue is full of failed captures. This {label} was not queued and will be discarded when collection stops. Inspect or explicitly retry failed captures.")
                return False, waited
            if not warned:
                _log(f"The {label} is held in memory while the queue is full. Stopping now discards this unqueued item.")
                warned = True
            waited = True
            worker.stop.wait(1)
        except OutboxError:
            if not warned:
                _log(f"The {label} is held in memory while the queue is unavailable. Stopping now discards this unqueued item.")
                warned = True
            waited = True
            worker.stop.wait(5)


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
    skipped_slots = 0
    worker.start()
    started_at = time.monotonic()
    try:
        cadence = Cadence(interval, now=started_at)
        while count is None or captured < count:
            skipped = cadence.wait(worker.stop)
            if skipped is None:
                break
            skipped_slots += skipped
            # Avoid acquiring a frame when the queue is already known to be full.
            ready, _ = _wait_capacity(outbox, worker)
            if not ready:
                blocked = True
                break
            skipped_slots += cadence.skip_overdue(time.monotonic())
            held = source.capture()
            skipped_slots += cadence.skip_overdue(time.monotonic())
            entry = {**observation, "observed_at": held.observed_at}
            queued, _ = _enqueue_held(outbox, worker, held, entry, label="captured frame")
            if not queued:
                blocked = True
                break
            held = None
            captured += 1
            worker.wake.set()
        sampling_seconds = time.monotonic() - started_at
        worker.producer_done.set()
        worker.wake.set()
        if not blocked:
            while worker.thread.is_alive():
                worker.thread.join(timeout=1)
    except KeyboardInterrupt:
        sampling_seconds = time.monotonic() - started_at
        interrupted = True
        if held is not None:
            _log("Interrupted while saving a frame. Check the queue. A frame not yet persisted was discarded.")
        _log("Interrupted. Persisted captures remain in the queue for a later drain.")
    finally:
        worker.close()
    return {"captured": captured, "skipped_slots": skipped_slots, "sampling_seconds": round(sampling_seconds, 3), **worker.stats, "queue": outbox.counts(), "interrupted": interrupted, "blocked": blocked}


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


def _frame_region(position):
    x, y = position
    horizontal = "left" if x < 1 / 3 else "center" if x < 2 / 3 else "right"
    vertical = "upper" if y < 1 / 3 else "middle" if y < 2 / 3 else "lower"
    return f"{horizontal}/{vertical} (x={x:.3f}, y={y:.3f})"


def run_motion(outbox, base_url, observation, *, interval, detail_interval=1 / 15,
               count=None, object_alias=None, attempts=4, timeout=10, retry_delay=0.5,
               source=None, sampler=None):
    """Analyze sampled simulated-marker changes; store only confirmed events.

    `count` counts completed check windows after the initial baseline. Detail
    frames are bounded in memory and are not individually sent to the queue.
    """
    from .motion import MotionSampler
    from .sources import MovingSimulation

    if (not math.isfinite(interval) or not math.isfinite(detail_interval)
            or not MIN_PERIOD <= interval <= MAX_PERIOD or not MIN_PERIOD <= detail_interval <= MAX_PERIOD
            or detail_interval * 2 > interval + 1e-12 or math.ceil(interval / detail_interval) + 2 > 256):
        raise ValueError("Invalid motion cadence or bounded-frame window.")
    if count is not None and (type(count) is not int or count < 1):
        raise ValueError("Count must be a positive integer.")
    source = source or MovingSimulation()
    sampler = sampler or MotionSampler(check_interval=interval, max_frames=256, max_bytes=48 * 1024 * 1024,
                                        max_frame_gap=detail_interval * 2.5)
    worker = _Drainer(outbox, base_url, attempts=attempts, timeout=timeout, retry_delay=retry_delay)
    detail_frames = windows = events = unchanged = indeterminate = skipped_slots = resets = 0
    held = None
    blocked = interrupted = False
    started_at = time.monotonic()
    worker.start()
    try:
        cadence = Cadence(detail_interval, now=started_at)
        ready, paused = _wait_capacity(outbox, worker)
        if not ready:
            blocked = True
        if paused:
            sampler.reset()
            resets += 1
        while not blocked and (count is None or windows < count):
            skipped = cadence.wait(worker.stop)
            if skipped is None:
                break
            skipped += cadence.skip_overdue(time.monotonic())
            frame = source.read()
            now = time.monotonic()
            skipped += cadence.skip_overdue(now)
            skipped_slots += skipped
            detail_frames += 1
            result = sampler.feed(frame, now, missed_frames=skipped)
            if result is None:
                continue
            windows += 1
            if result.status == "unchanged":
                # This means only that the sampled endpoints matched.
                unchanged += 1
                continue
            if result.status != "movement" or result.start is None or result.end is None or result.evidence is None:
                indeterminate += 1
                continue
            held = result.evidence
            entry = {
                **observation,
                "object_name": object_alias or result.label or "simulated red marker",
                "notes": (f"Simulated red marker movement within the camera view: {_frame_region(result.start)} "
                          f"to {_frame_region(result.end)}. {result.analyzed_frames} sampled frames analyzed. "
                          "Synthetic test only. Not real-object recognition."),
                "observed_at": held.observed_at,
            }
            queued, waited = _enqueue_held(outbox, worker, held, entry, label="movement evidence")
            if not queued:
                blocked = True
                break
            held = None
            events += 1
            worker.wake.set()
            if waited:
                sampler.reset()
                resets += 1
        sampling_seconds = time.monotonic() - started_at
        worker.producer_done.set()
        worker.wake.set()
        if not blocked:
            while worker.thread.is_alive():
                worker.thread.join(timeout=1)
    except KeyboardInterrupt:
        sampling_seconds = time.monotonic() - started_at
        interrupted = True
        if held is not None:
            _log("Interrupted while saving an event. Check the queue. An event not yet persisted was discarded.")
        _log("Interrupted. Persisted captures remain in the queue for a later drain.")
    finally:
        worker.close()
    return {"detail_frames": detail_frames, "check_windows": windows, "movement_events": events,
            "unchanged_endpoints": unchanged, "indeterminate_checks": indeterminate,
            "skipped_slots": skipped_slots, "buffer_resets": resets, "sampling_seconds": round(sampling_seconds, 3),
            **worker.stats, "queue": outbox.counts(), "interrupted": interrupted, "blocked": blocked}
