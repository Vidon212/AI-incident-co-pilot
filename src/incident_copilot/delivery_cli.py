"""Replay bounded change handoffs and uncertain deliveries without executing external work."""

import argparse
from copy import deepcopy
import json
import sqlite3
import sys

from .__main__ import load_json
from .models import ValidationError
from .reliability_controller import ReliabilityController
from .remediation import object_fields


def replay(store, seed, scenario, sources):
    """Bootstrap a synthetic reviewed operation, then replay durable worker receipts."""
    object_fields(seed, {"resources", "frames"}, "controller seed")
    object_fields(scenario, {"watchdogConfig", "initialHealth", "deliveryPolicy", "events"},
                  "delivery scenario")
    for items in (seed["resources"], seed["frames"], scenario["events"]):
        if not isinstance(items, list) or not 1 <= len(items) <= 1000:
            raise ValidationError("scenario resources, frames and events require 1..1000 entries")
    store.safety.watchdog.configure(scenario["watchdogConfig"])
    store.safety.apply(scenario["initialHealth"])
    store.delivery.configure(scenario["deliveryPolicy"])
    for resource in seed["resources"]:
        store.register(resource)
    for frame in seed["frames"]:
        frame = deepcopy(frame)
        if frame.get("event") == "review" and frame.get("payload") == {}:
            frame["payload"] = sources
        store.reconcile(frame)
    receipts = [store.delivery.apply(frame) for frame in scenario["events"]]
    deliveries = store.delivery.snapshot(scenario["events"][-1]["at"])
    return {"receipts": receipts, "deliveries": deliveries, "alerts": store.delivery.alerts(),
            "resources": store.resources(), "safety": store.safety.state(),
            "pending_work": store.pending_work(), "execution_authorized": False}


def main():
    """Consume finite local fixtures; persist policy, attempts, ownership, and alerts."""
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("platform", "seed", "scenario", "review-context", "capability-platform",
                 "replay", "state"):
        parser.add_argument(f"--{name}", required=True)
    args = parser.parse_args()
    store = None
    try:
        sources = {"context": load_json(args.review_context),
                   "capabilityPlatform": load_json(args.capability_platform),
                   "replay": load_json(args.replay)}
        seed, scenario = load_json(args.seed), load_json(args.scenario)
        store = ReliabilityController(args.state, load_json(args.platform))
        result = replay(store, seed, scenario, sources)
    except (OSError, ValueError, ValidationError, sqlite3.Error) as error:
        print(f"Delivery replay rejected: {error}", file=sys.stderr)
        return 2
    finally:
        if store:
            store.close()
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
