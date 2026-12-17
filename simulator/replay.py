"""Replay recorded hourly demand through the meter API with optional labelled changes."""

import argparse
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from ml.data_loader import load_historical_data


def replay_points(values, end_time, change_at=None, change_factor=1.0, spike_at=None):
    """Yield hourly timestamps and demands; modifiers affect only replayed values."""
    start = end_time - timedelta(hours=len(values) - 1)
    for index, value in enumerate(values):
        demand = float(value)
        if change_at is not None and index >= change_at:
            demand *= change_factor
        if spike_at is not None and index == spike_at:
            demand *= 1.8
        yield start + timedelta(hours=index), round(demand, 2)


def main():
    parser = argparse.ArgumentParser(description="Replay PJM hourly readings into the grid API")
    parser.add_argument("--url", default="http://127.0.0.1:8000/api/v1/energy/consumption")
    parser.add_argument("--zone", default="ZONE_REPLAY_01", help="Use a dedicated zone to keep hourly history separate")
    parser.add_argument("--hours", type=int, default=192)
    parser.add_argument("--interval", type=float, default=0.1, help="Seconds between delivered hourly readings")
    parser.add_argument("--change-at", type=int, default=168, help="Index where a sustained change begins")
    parser.add_argument("--change-factor", type=float, default=1.15, help="Multiplier after change-at")
    parser.add_argument("--spike-at", type=int, default=None, help="Optional one-hour spike index")
    args = parser.parse_args()
    if args.hours < 168 or args.interval < 0 or args.change_factor <= 0:
        parser.error("hours must be at least 168; interval must be nonnegative; factor must be positive")
    if args.change_at is not None and not 0 <= args.change_at < args.hours:
        parser.error("change-at must be within the replay")
    if args.spike_at is not None and not 0 <= args.spike_at < args.hours:
        parser.error("spike-at must be within the replay")

    data = load_historical_data()
    if args.hours > len(data):
        parser.error("hours exceeds available dataset rows")
    values = data["consumption_kw"].iloc[-args.hours:].tolist()
    end_time = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
    print("Source: recorded PJM hourly demand, scaled for this demo.")
    print("Any demand change or spike is simulated; delivery is accelerated.")
    with httpx.Client(timeout=10.0) as client:
        for index, (timestamp, demand) in enumerate(
            replay_points(values, end_time, args.change_at, args.change_factor, args.spike_at)
        ):
            payload = {
                "zone_id": args.zone,
                "timestamp": timestamp.isoformat(),
                "consumption_kw": demand,
                "is_simulated": True,
            }
            response = client.post(args.url, json=payload)
            response.raise_for_status()
            if index % 24 == 0 or index == args.hours - 1:
                print(f"{index + 1}/{args.hours}: {timestamp.isoformat()}  {demand:.1f} kW")
            if index < args.hours - 1:
                time.sleep(args.interval)
    print(f"Replay complete for {args.zone}.")


if __name__ == "__main__":
    main()
