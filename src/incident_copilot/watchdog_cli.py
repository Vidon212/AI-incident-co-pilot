"""Replay missing health heartbeats and independent recovery without live integrations."""

import argparse
import json
import sqlite3
import sys

from .__main__ import load_json
from .models import ValidationError
from .reliability_controller import ReliabilityController
from .remediation import object_fields


def main():
    """Configure a durable watchdog, then consume finite control and scheduler events."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("platform", "scenario", "state"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args()
    store = None
    try:
        scenario = load_json(args.scenario)
        object_fields(scenario, {"config", "events"}, "watchdog scenario")
        if not isinstance(scenario["events"], list) or len(scenario["events"]) > 1000:
            raise ValidationError("watchdog events must be a list of at most 1000 events")
        store = ReliabilityController(args.state, load_json(args.platform))
        store.safety.watchdog.configure(scenario["config"])
        receipts = []
        for event in scenario["events"]:
            object_fields(event, {"kind", "payload"}, "watchdog event")
            if event["kind"] == "control":
                receipts.append(store.safety.apply(event["payload"]))
            elif event["kind"] == "tick":
                receipts.append(store.safety.watchdog.tick(event["payload"]))
            else:
                raise ValidationError("unsupported watchdog event kind")
        result = {"watchdog": store.safety.watchdog.state(), "safety": store.safety.state(),
                  "receipts": receipts, "execution_authorized": False}
    except (OSError, ValueError, ValidationError, sqlite3.Error) as error:
        print(f"Watchdog replay rejected: {error}", file=sys.stderr)
        return 2
    finally:
        if store:
            store.close()
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
