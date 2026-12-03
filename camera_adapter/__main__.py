"""Capture and analyze synthetic frames for a local Where backend."""

import argparse
import json
import math
import os
import sys
from pathlib import Path

from .client import UploadError, save_capture
from .sources import SimulatedSource
from .timing import MIN_PERIOD, MAX_PERIOD, parse_density


def _bounded_int(low, high):
    def parse(value):
        try:
            result = int(value)
        except ValueError:
            raise argparse.ArgumentTypeError(f"Enter an integer from {low} to {high}.") from None
        if not low <= result <= high:
            raise argparse.ArgumentTypeError(f"Enter an integer from {low} to {high}.")
        return result
    return parse


def _bounded_float(low, high, *, inclusive_low=True):
    def parse(value):
        try:
            result = float(value)
        except ValueError:
            raise argparse.ArgumentTypeError("Enter a finite number.") from None
        valid_low = result >= low if inclusive_low else result > low
        if not math.isfinite(result) or not valid_low or result > high:
            raise argparse.ArgumentTypeError(f"Enter a number {'at least' if inclusive_low else 'greater than'} {low} and at most {high}.")
        return result
    return parse


def _text(limit):
    def parse(value):
        value = value.strip()
        if not value or len(value) > limit:
            raise argparse.ArgumentTypeError(f"Enter nonempty text of at most {limit} characters.")
        return value
    return parse


def _density(value):
    try:
        return parse_density(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(str(exc)) from None


def build_parser():
    parser = argparse.ArgumentParser(
        description="Generate synthetic frames, analyze simulated motion, or drain the local capture queue."
    )
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="Local Where backend URL")
    parser.add_argument("--object-name", type=_text(200), help="Optional label or alias for the simulated object")
    parser.add_argument("--location", type=_text(1000), default="simulation")
    parser.add_argument("--camera-id", type=_text(200), default="simulated-camera")
    parser.add_argument("--attempts", type=_bounded_int(1, 8), default=4)
    parser.add_argument("--timeout", type=_bounded_float(0, 120, inclusive_low=False), default=10,
                        help="Connection and socket timeout in seconds (greater than 0, at most 120)")
    parser.add_argument("--retry-delay", type=_bounded_float(0, 8), default=0.5,
                        help="Initial retry delay in seconds (0 to 8; queued mode uses at least 0.25)")
    timing = parser.add_mutually_exclusive_group()
    timing.add_argument("--interval", type=_bounded_float(MIN_PERIOD, MAX_PERIOD),
                        help="Uniform interval in seconds (1/60 to 86400)")
    timing.add_argument("--density", type=_density,
                        help="Uniform sampling density, e.g. 20/s or 120/min (max 60/s)")
    parser.add_argument("--motion", action="store_true", help="Experimental synthetic-marker movement analysis")
    parser.add_argument("--detail-density", type=_density, help="Motion detail frames, e.g. 15/s (default: 15/s)")
    parser.add_argument("--zones", type=Path, help="UTF-8 JSON file with named camera zones (requires --motion)")
    parser.add_argument("--count", type=_bounded_int(1, 1000000),
                        help="Stop after this many frames, or check windows with --motion")
    parser.add_argument("--queue", help="Path to the local durable capture queue")
    parser.add_argument("--queue-max-items", type=_bounded_int(1, 100000))
    parser.add_argument("--queue-max-bytes", type=_bounded_int(1, 1024 * 1024 * 1024))
    parser.add_argument("--drain", action="store_true", help="Upload queued captures without collecting")
    parser.add_argument("--retry-failed", action="store_true", help="Explicitly requeue failed captures (requires --drain)")
    parser.add_argument("--queue-status", action="store_true", help="Print queue counts without accessing camera or network")
    return parser


def default_queue_path():
    configured = os.environ.get("WHERE_DATA_DIR")
    if configured is not None and configured.strip():
        data_dir = Path(configured).expanduser()
        if not data_dir.is_absolute():
            raise ValueError("WHERE_DATA_DIR must be an absolute path (or start with ~).")
    else:
        data_dir = Path(__file__).resolve().parent.parent / "backend"
    return data_dir / "storage" / "camera-queue.sqlite3"


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    period = args.interval if args.interval is not None else args.density
    if args.count is not None and period is None:
        parser.error("--count requires --interval or --density")
    if args.motion and period is None:
        parser.error("--motion requires --interval or --density for the check cadence")
    if args.detail_density is not None and not args.motion:
        parser.error("--detail-density requires --motion")
    if args.zones is not None and not args.motion:
        parser.error("--zones requires --motion")
    detail_period = args.detail_density if args.detail_density is not None else 1 / 15
    if args.motion and (detail_period * 2 > period + 1e-12):
        parser.error("--motion needs a detail density at least twice the check density")
    if args.motion and math.ceil(period / detail_period) + 2 > 256:
        parser.error("Motion window exceeds the 256-frame buffer. Shorten the interval or lower the detail density")
    if args.drain and (period is not None or args.count is not None or args.motion):
        parser.error("--drain cannot be combined with collection")
    if args.retry_failed and not args.drain:
        parser.error("--retry-failed requires --drain")
    if args.queue_status and (period is not None or args.drain or args.retry_failed or args.motion):
        parser.error("--queue-status cannot be combined with collection or --drain")
    if args.queue and period is None and not args.drain and not args.queue_status:
        parser.error("--queue requires a sampling cadence, --drain, or --queue-status")
    zones = ()
    if args.zones is not None:
        from .zones import load_zones
        try:
            zones = load_zones(args.zones.expanduser())
        except (RuntimeError, ValueError) as exc:
            parser.error(str(exc))
    observation = {
        "object_name": args.object_name or "simulated object",
        "location_hint": args.location,
        "camera_id": args.camera_id,
        "confidence": 0.5,
        "notes": "Simulated capture; no physical camera was used.",
    }

    if period is not None or args.drain or args.queue_status:
        from .client import canonical_base_url
        from .outbox import CaptureOutbox, OutboxError
        from .runner import drain, run_motion, run_scheduled
        try:
            queue_path = Path(args.queue).expanduser() if args.queue else default_queue_path()
            # Reporting an absent queue must not create files or contact a server.
            if args.queue_status and not queue_path.exists():
                print(json.dumps({"pending": 0, "leased": 0, "failed": 0, "total": 0, "bytes": 0,
                                  "max_items": args.queue_max_items or 1000, "max_bytes": args.queue_max_bytes or 64 * 1024 * 1024}))
                return 0
            base_url = canonical_base_url(args.url)
            outbox = CaptureOutbox(queue_path, base_url, max_items=args.queue_max_items, max_bytes=args.queue_max_bytes)
            if args.queue_status:
                print(json.dumps(outbox.counts()))
                return 0
            if args.retry_failed:
                count = outbox.retry_all_failed()
                print(f"Requeued {count} failed capture(s).", file=sys.stderr)
            if args.drain:
                result = drain(outbox, base_url, attempts=args.attempts, timeout=args.timeout, retry_delay=args.retry_delay)
            elif args.motion:
                result = run_motion(outbox, base_url, observation, interval=period, detail_interval=detail_period,
                                    count=args.count, object_alias=args.object_name, zones=zones,
                                    attempts=args.attempts, timeout=args.timeout, retry_delay=args.retry_delay)
            else:
                result = run_scheduled(outbox, base_url, observation, interval=period, count=args.count,
                                       attempts=args.attempts, timeout=args.timeout, retry_delay=args.retry_delay)
            print(json.dumps(result))
            if result["interrupted"]:
                return 130
            if result.get("blocked") or result["queue"]["failed"]:
                return 1
            return 0
        except (OutboxError, ValueError) as exc:
            print(f"Queue operation could not be completed: {exc}", file=sys.stderr)
            return 1
        except KeyboardInterrupt:
            print("Interrupted. Persisted captures remain in the queue for a later drain.", file=sys.stderr)
            return 130

    capture = SimulatedSource().capture()
    observation["observed_at"] = capture.observed_at

    def on_retry(failed_attempt, max_attempts, delay_seconds):
        print(f"Attempt {failed_attempt}/{max_attempts} failed. Retrying in {delay_seconds:g}s with the same capture ID.", file=sys.stderr, flush=True)

    try:
        result = save_capture(
            args.url, observation, capture.image, capture.content_type, capture.request_id,
            attempts=args.attempts, timeout=args.timeout, retry_delay=args.retry_delay,
            on_retry=on_retry,
        )
    except KeyboardInterrupt:
        print("Capture interrupted. Check the records before retrying because the server may have saved it.", file=sys.stderr)
        return 130
    except UploadError as exc:
        print(f"Capture could not be confirmed: {exc}", file=sys.stderr)
        print(f"Capture request ID: {capture.request_id}. Check the record before retrying.", file=sys.stderr)
        return 1

    print(json.dumps(result))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
