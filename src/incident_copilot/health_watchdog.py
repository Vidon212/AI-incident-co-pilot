"""Durable, opt-in heartbeat deadlines for the local safety latch."""

import json

from .events import timestamp
from .models import ValidationError
from .remediation import identifier, object_fields, positive_integer
from .rollout import fingerprint


class HealthWatchdog:
    """Detect silence at adapter ticks and change boundaries; never run a timer thread."""

    def __init__(self, db, safety):
        self.db = db
        self.safety = safety
        db.execute("CREATE TABLE IF NOT EXISTS health_watchdog (id INTEGER PRIMARY KEY, body TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS watchdog_receipts "
                   "(id TEXT PRIMARY KEY, hash TEXT, body TEXT)")

    def state(self):
        """Return the immutable policy and durable clock, or None for legacy replay mode."""
        row = self.db.execute("SELECT body FROM health_watchdog WHERE id=1").fetchone()
        return json.loads(row[0]) if row else None

    def configure(self, config):
        """Enable once under independent review; enabling starts paused without a heartbeat."""
        object_fields(config, {"id", "principal", "at", "expectedRevision",
                               "maxHeartbeatAgeSeconds"}, "watchdog configuration")
        identifier(config["id"], "watchdog configuration ID")
        timestamp(config["at"])
        if config["principal"] != self.safety.principals["reviewer"]:
            raise ValidationError("watchdog configuration requires independent reviewer")
        positive_integer(config["maxHeartbeatAgeSeconds"], "heartbeat age")
        if not 10 <= config["maxHeartbeatAgeSeconds"] <= 300:
            raise ValidationError("heartbeat age must be between 10 and 300 seconds")
        revision = config["expectedRevision"]
        if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
            raise ValidationError("configuration revision must be a nonnegative integer")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            prior = self.state()
            if prior:
                if fingerprint(config) != fingerprint(prior["config"]):
                    raise ValidationError("watchdog configuration is immutable")
                return prior
            safety = self.safety.state()
            if revision != safety["revision"]:
                raise ValidationError("stale safety revision for watchdog configuration")
            if (safety["lastObservedAt"]
                    and timestamp(config["at"]) < timestamp(safety["lastObservedAt"])):
                raise ValidationError("watchdog configuration clock moved backwards")
            state = {"config": config, "lastCheckedAt": config["at"]}
            self.db.execute("INSERT INTO health_watchdog VALUES (1, ?)", (json.dumps(state),))
            safety["lastHealthyObservedAt"] = None
            self._stop(safety, "WatchdogHeartbeatMissing", config["at"])
            return state

    def reason(self, now):
        """Check heartbeat observation age and the durable receive-clock high-water mark."""
        clock = timestamp(now)
        watchdog = self.state()
        if watchdog is None:
            return None
        if clock < timestamp(watchdog["lastCheckedAt"]):
            raise ValidationError("watchdog clock moved backwards")
        observed = self.safety.state().get("lastHealthyObservedAt")
        if observed is None:
            return "WatchdogHeartbeatMissing"
        age = (clock - timestamp(observed)).total_seconds()
        if not 0 <= age <= watchdog["config"]["maxHeartbeatAgeSeconds"]:
            return "WatchdogHeartbeatExpired"
        return None

    def poll(self, now):
        """Commit timeout detection independently of any subsequently rejected operation."""
        timestamp(now)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            return self._check(now)

    def before_receipt(self, table, receipt_id, now):
        """Serialize duplicate detection with expiry; replay never renews or rewinds health."""
        query = {"receipts": "SELECT 1 FROM receipts WHERE id=?",
                 "safety_receipts": "SELECT 1 FROM safety_receipts WHERE id=?",
                 "delivery_receipts": "SELECT 1 FROM delivery_receipts WHERE id=?"}[table]
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            if not self.db.execute(query, (receipt_id,)).fetchone():
                self._check(now)

    def tick(self, frame):
        """Accept authenticated, deduplicated scheduler ticks for durable scenario replay."""
        object_fields(frame, {"id", "principal", "at"}, "watchdog tick")
        identifier(frame["id"], "watchdog tick ID")
        timestamp(frame["at"])
        if frame["principal"] != self.safety.principals["controller"]:
            raise ValidationError("watchdog tick requires controller principal")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            prior = self.db.execute("SELECT hash, body FROM watchdog_receipts WHERE id=?",
                                    (frame["id"],)).fetchone()
            if prior:
                if prior[0] != fingerprint(frame):
                    raise ValidationError("watchdog tick ID reused for different content")
                return {**json.loads(prior[1]), "duplicate": True}
            receipt = {"id": frame["id"], "safety": self._check(frame["at"]), "duplicate": False}
            self.db.execute("INSERT INTO watchdog_receipts VALUES (?, ?, ?)", (
                frame["id"], fingerprint(frame), json.dumps(receipt)))
            return receipt

    def _check(self, now):
        watchdog = self.state()
        if watchdog is None:
            return self.safety.state()
        reason = self.reason(now)
        safety = self.safety.state()
        if reason and (not safety["paused"] or reason not in safety["reasons"]):
            self._stop(safety, reason, now)
        watchdog["lastCheckedAt"] = now
        self.db.execute("UPDATE health_watchdog SET body=? WHERE id=1", (json.dumps(watchdog),))
        return self.safety.state()

    def _stop(self, safety, reason, now):
        safety.update(paused=True, revision=safety["revision"] + 1, epoch=safety["epoch"] + 1,
                      reasons=sorted(set(safety["reasons"] + [reason])), lastObservedAt=now)
        self.db.execute("UPDATE safety_state SET body=? WHERE id=1", (json.dumps(safety),))
