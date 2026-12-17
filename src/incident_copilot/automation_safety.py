"""Durable automation stop latch; snapshots are independent adapter attestations."""

import json

from .events import timestamp
from .health_watchdog import HealthWatchdog
from .models import ValidationError
from .remediation import identifier, object_fields
from .rollout import fingerprint


HEALTH_CHECKS = {"modelAvailable", "telemetryFresh", "policyAvailable", "gitopsAvailable",
                 "independentMonitoring", "independentPaging", "failureBudgetAvailable"}


class SafetyPaused(ValidationError):
    """No new change request may be queued until independent recovery review."""


def validate_control(frame, principals):
    """Reject forged authority and classify unhealthy or uncertain dependency snapshots."""
    object_fields(frame, {"id", "expectedRevision", "principal", "at", "action",
                          "observedAt", "checks", "operatorStop"}, "safety frame")
    identifier(frame["id"], "safety receipt ID")
    if frame["action"] not in ("observe", "resume"):
        raise ValidationError("unsupported safety action")
    role = "reviewer" if frame["action"] == "resume" else "controller"
    if frame["principal"] != principals[role]:
        raise ValidationError("safety action requires its independent producer role")
    object_fields(frame["checks"], HEALTH_CHECKS, "dependency health checks")
    if any(not isinstance(value, bool) for value in [*frame["checks"].values(),
                                                    frame["operatorStop"]]):
        raise ValidationError("health checks and operatorStop must be booleans")
    revision = frame["expectedRevision"]
    if not isinstance(revision, int) or isinstance(revision, bool) or revision < 0:
        raise ValidationError("safety revision must be a nonnegative integer")
    now, observed = timestamp(frame["at"]), timestamp(frame["observedAt"])
    reasons = sorted(key for key, healthy in frame["checks"].items() if not healthy)
    if not 0 <= (now - observed).total_seconds() <= 60:
        reasons.append("HealthSnapshotNotFresh")
    if frame["operatorStop"]:
        reasons.append("OperatorStop")
    return reasons


class AutomationSafety:
    """Share the controller transaction and persist a manually reset stop latch."""

    def __init__(self, db, principals):
        self.db = db
        self.principals = principals
        db.executescript("""
            CREATE TABLE IF NOT EXISTS safety_state (id INTEGER PRIMARY KEY, body TEXT);
            CREATE TABLE IF NOT EXISTS safety_receipts
                (id TEXT PRIMARY KEY, hash TEXT, body TEXT);
        """)
        db.execute("INSERT OR IGNORE INTO safety_state VALUES (1, ?)", (json.dumps({
            "paused": False, "revision": 0, "epoch": 0,
            "lastObservedAt": None, "reasons": []}),))
        self.watchdog = HealthWatchdog(db, self)

    def state(self):
        """Return durable latch state; active alone never grants execution authority."""
        return json.loads(self.db.execute("SELECT body FROM safety_state WHERE id=1").fetchone()[0])

    def require_active(self, now):
        """Gate both forward and reversal work without erasing in-flight ownership."""
        state = self.state()
        if state["paused"]:
            raise SafetyPaused("automation paused; independent recovery review required")
        if state["lastObservedAt"] and timestamp(now) < timestamp(state["lastObservedAt"]):
            raise ValidationError("change request precedes latest safety control")
        if self.watchdog.reason(now):
            raise SafetyPaused("automation requires a fresh watchdog heartbeat")

    def apply(self, frame):
        """Observe failures or explicitly resume with a fresh, all-healthy reviewer receipt."""
        reasons = validate_control(frame, self.principals)
        # A late healthy message must not conceal an unobserved silence interval.
        # Duplicate receipts retain their original semantics and do not renew health.
        self.watchdog.before_receipt("safety_receipts", frame["id"], frame["at"])
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            prior = self.db.execute("SELECT hash, body FROM safety_receipts WHERE id=?",
                                    (frame["id"],)).fetchone()
            if prior:
                if prior[0] != fingerprint(frame):
                    raise ValidationError("safety receipt ID reused for different content")
                return {**json.loads(prior[1]), "duplicate": True}
            state = self.state()
            if state["revision"] != frame["expectedRevision"]:
                raise ValidationError("stale safety revision; reload before retrying")
            if (state["lastObservedAt"]
                    and timestamp(frame["at"]) < timestamp(state["lastObservedAt"])):
                raise ValidationError("safety clock moved backwards")
            watchdog = self.watchdog.state()
            if watchdog:
                observed = timestamp(frame["observedAt"])
                if (observed < timestamp(watchdog["config"]["at"])
                        or (timestamp(frame["at"]) - observed).total_seconds()
                        > watchdog["config"]["maxHeartbeatAgeSeconds"]):
                    reasons.append("HealthSnapshotNotFresh")
            if frame["action"] == "resume":
                if reasons:
                    raise ValidationError("recovery requires fresh healthy dependencies, no stop")
                state.update(paused=False, reasons=[])
            elif reasons:
                state.update(paused=True, epoch=state["epoch"] + 1,
                             reasons=sorted(set(state["reasons"] + reasons)))
            if not reasons:
                state["lastHealthyObservedAt"] = frame["observedAt"]
            state.update(revision=frame["expectedRevision"] + 1, lastObservedAt=frame["at"])
            self.db.execute("UPDATE safety_state SET body=? WHERE id=1", (json.dumps(state),))
            receipt = {**state, "id": frame["id"], "duplicate": False}
            self.db.execute("INSERT INTO safety_receipts VALUES (?, ?, ?)", (
                frame["id"], fingerprint(frame), json.dumps(receipt)))
            return receipt
