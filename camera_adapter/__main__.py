"""Send one synthetic capture to a running local Where backend."""

import argparse
import json
import math
import sys

from .client import UploadError, save_capture
from .sources import SimulatedSource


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


def build_parser():
    parser = argparse.ArgumentParser(
        description="Send one synthetic test capture to a local Where backend; no physical camera is accessed."
    )
    parser.add_argument("--url", default="http://127.0.0.1:8000", help="Local Where backend URL")
    parser.add_argument("--object-name", type=_text(200), default="simulated object")
    parser.add_argument("--location", type=_text(1000), default="simulation")
    parser.add_argument("--camera-id", type=_text(200), default="simulated-camera")
    parser.add_argument("--attempts", type=_bounded_int(1, 8), default=4)
    parser.add_argument("--timeout", type=_bounded_float(0, 120, inclusive_low=False), default=10,
                        help="Connection and socket timeout in seconds (greater than 0, at most 120)")
    parser.add_argument("--retry-delay", type=_bounded_float(0, 8), default=0.5,
                        help="Initial retry delay in seconds (0 to 8)")
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    capture = SimulatedSource().capture()
    observation = {
        "object_name": args.object_name,
        "location_hint": args.location,
        "camera_id": args.camera_id,
        "confidence": 0.5,
        "notes": "Simulated capture; no physical camera was used.",
        "observed_at": capture.observed_at,
    }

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
