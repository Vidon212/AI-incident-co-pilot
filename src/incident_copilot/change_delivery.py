"""Durable local handoff claims and acknowledgments; no external work is executed."""

from datetime import timedelta
import json

from .events import timestamp
from .models import ValidationError
from .remediation import identifier, object_fields, positive_integer
from .rollout import fingerprint


class ChangeDelivery:
    """Serialize change handoffs; retry only an independently attested non-start."""

    def __init__(self, controller, select_work):
        self.controller = controller
        self.db = controller.db
        self.select_work = select_work
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS delivery_policy (id INTEGER PRIMARY KEY, body TEXT);
            CREATE TABLE IF NOT EXISTS change_deliveries (id TEXT PRIMARY KEY, body TEXT);
            CREATE TABLE IF NOT EXISTS delivery_receipts (id TEXT PRIMARY KEY, hash TEXT, body TEXT);
            CREATE TABLE IF NOT EXISTS delivery_alerts (id TEXT PRIMARY KEY, body TEXT);
        """)

    def policy(self):
        """Return immutable bounds and the delivery receive-clock watermark."""
        row = self.db.execute("SELECT body FROM delivery_policy WHERE id=1").fetchone()
        return json.loads(row[0]) if row else None

    def configure(self, config):
        """Require independent policy ownership and an enabled Stage 18 watchdog."""
        object_fields(config, {"id", "principal", "at", "maxAttempts", "leaseSeconds",
                               "retryDelaySeconds"}, "delivery policy")
        identifier(config["id"], "delivery policy ID")
        timestamp(config["at"])
        if config["principal"] != self.controller.platform["principals"]["reviewer"]:
            raise ValidationError("delivery policy requires independent reviewer")
        for key, maximum in (("maxAttempts", 5), ("leaseSeconds", 60), ("retryDelaySeconds", 300)):
            positive_integer(config[key], key)
            if config[key] > maximum:
                raise ValidationError(f"{key} exceeds delivery policy bound")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            prior = self.policy()
            if prior:
                if fingerprint(prior["config"]) != fingerprint(config):
                    raise ValidationError("delivery policy is immutable")
                return prior
            watchdog = self.controller.safety.watchdog.state()
            if watchdog is None:
                raise ValidationError("change delivery requires an enabled health watchdog")
            if timestamp(config["at"]) < timestamp(watchdog["lastCheckedAt"]):
                raise ValidationError("delivery policy clock precedes current watchdog clock")
            policy = {"config": config, "lastReceivedAt": config["at"]}
            self.db.execute("INSERT INTO delivery_policy VALUES (1, ?)", (json.dumps(policy),))
            return policy

    def delivery(self, work_id):
        """Return recorded handoff state without implying execution or recovery."""
        row = self.db.execute("SELECT body FROM change_deliveries WHERE id=?",
                              (work_id,)).fetchone()
        return json.loads(row[0]) if row else None

    def alerts(self):
        """Return stable escalation requests; a separate integration must page humans."""
        return [json.loads(row[0]) for row in self.db.execute(
            "SELECT body FROM delivery_alerts ORDER BY id")]

    def apply(self, frame):
        """Atomically claim, record a worker outcome, or check a delivery deadline."""
        self._validate(frame)
        self.controller.safety.watchdog.before_receipt(
            "delivery_receipts", frame["id"], frame["at"])
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            prior = self.db.execute("SELECT hash, body FROM delivery_receipts WHERE id=?",
                                    (frame["id"],)).fetchone()
            if prior:
                if prior[0] != fingerprint(frame):
                    raise ValidationError("delivery receipt ID reused for different content")
                return {**json.loads(prior[1]), "duplicate": True}
            policy = self._clock(frame["at"])
            state = self.delivery(frame["workId"])
            if state:
                self._expire(state, frame["at"])
            if frame["event"] == "claim":
                state, reason = self._claim(frame, state, policy["config"])
            elif frame["event"] == "report":
                state, reason = self._report(frame, state, policy["config"])
            else:
                if state is None:
                    raise ValidationError("tick references an unknown delivery")
                reason = state["phase"]
            if state:
                self._save(state)
            receipt = {"id": frame["id"], "at": frame["at"], "event": frame["event"],
                       "delivery": state, "reason": reason,
                       "claimed": reason == "Claimed", "duplicate": False,
                       "executionAuthorized": False}
            self.db.execute("INSERT INTO delivery_receipts VALUES (?, ?, ?)", (
                frame["id"], fingerprint(frame), json.dumps(receipt)))
            return receipt

    def snapshot(self, now):
        """Persist expired leases, then return current ledger state for inspection."""
        self.controller.safety.watchdog.poll(now)
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            self._clock(now)
            states = [json.loads(row[0]) for row in self.db.execute(
                "SELECT body FROM change_deliveries ORDER BY id")]
            for state in states:
                self._expire(state, now)
                self._save(state)
            return states

    def _validate(self, frame):
        object_fields(frame, {"id", "principal", "at", "event", "workId", "payload"},
                      "delivery frame")
        for key in ("id", "workId"):
            identifier(frame[key], key)
        timestamp(frame["at"])
        if frame["event"] not in ("claim", "report", "tick"):
            raise ValidationError("unsupported delivery event")
        role = "controller" if frame["event"] == "tick" else "gitops"
        if frame["principal"] != self.controller.platform["principals"][role]:
            raise ValidationError("delivery event requires its independent producer role")
        required = {"holder"} if frame["event"] == "claim" else (
            {"holder", "attempt", "outcome"} if frame["event"] == "report" else set())
        object_fields(frame["payload"], required, "delivery payload")
        if "holder" in required:
            identifier(frame["payload"]["holder"], "worker instance")
        if frame["event"] == "report":
            positive_integer(frame["payload"]["attempt"], "attempt token")
            if frame["payload"]["outcome"] not in ("accepted", "not_started", "unknown"):
                raise ValidationError("unsupported worker outcome")

    def _clock(self, now):
        policy = self.policy()
        if policy is None:
            raise ValidationError("delivery policy is not configured")
        if timestamp(now) < timestamp(policy["lastReceivedAt"]):
            raise ValidationError("delivery clock moved backwards")
        policy["lastReceivedAt"] = now
        self.db.execute("UPDATE delivery_policy SET body=? WHERE id=1", (json.dumps(policy),))
        return policy

    def _claim(self, frame, state, config):
        if state and state["phase"] != "RetryWaiting":
            return state, state["phase"]
        if state and timestamp(frame["at"]) < timestamp(state["nextAttemptAt"]):
            return state, "Backoff"
        work = next((work for work in self.select_work(frame["at"])
                     if work["id"] == frame["workId"]), None)
        if work is None:
            return state, "ChangeNotEligible"
        watchdog = self.controller.safety.watchdog.state()
        safety = self.controller.safety.state()
        deadline = min(timestamp(frame["at"]) + timedelta(seconds=config["leaseSeconds"]),
                       timestamp(work["payload"]["authorizationExpiresAt"]),
                       timestamp(self.controller.resource(work["resourceUid"])["metadata"][
                           "creationTimestamp"]) + timedelta(seconds=3600),
                       timestamp(safety["lastHealthyObservedAt"]) + timedelta(
                           seconds=watchdog["config"]["maxHeartbeatAgeSeconds"]))
        if deadline <= timestamp(frame["at"]):
            return state, "LeaseWindowClosed"
        claim = {"workId": work["id"], "resourceUid": work["resourceUid"],
                 "workSha256": fingerprint(work), "safetyEpoch": safety["epoch"],
                 "attempt": state["attempt"] + 1 if state else 1,
                 "holder": frame["payload"]["holder"], "phase": "Leased",
                 "leaseExpiresAt": deadline.isoformat(), "lastTransitionAt": frame["at"]}
        return claim, "Claimed"

    @staticmethod
    def _report(frame, state, config):
        payload = frame["payload"]
        if state is None or any(payload[key] != state[key] for key in ("holder", "attempt")):
            raise ValidationError("worker report does not bind the current holder and attempt")
        if state["phase"] == "Uncertain":
            state["lateOutcome"] = payload["outcome"]
            return state, "LateOutcomeRequiresHumanReview"
        if state["phase"] != "Leased":
            raise ValidationError("delivery is not awaiting a worker report")
        outcome = payload["outcome"]
        if outcome == "accepted":
            state["phase"] = "Acknowledged"
        elif outcome == "unknown":
            state["phase"] = "Uncertain"
        elif state["attempt"] >= config["maxAttempts"]:
            state["phase"] = "Exhausted"
        else:
            next_attempt = timestamp(frame["at"]) + timedelta(seconds=config["retryDelaySeconds"])
            state.update(phase="RetryWaiting", nextAttemptAt=next_attempt.isoformat())
        state["lastTransitionAt"] = frame["at"]
        return state, state["phase"]

    @staticmethod
    def _expire(state, now):
        if state["phase"] == "Leased" and timestamp(now) >= timestamp(state["leaseExpiresAt"]):
            state.update(phase="Uncertain", lastTransitionAt=now)

    def _save(self, state):
        self.db.execute("INSERT OR REPLACE INTO change_deliveries VALUES (?, ?)", (
            state["workId"], json.dumps(state)))
        if state["phase"] in {"Uncertain", "Exhausted"}:
            alert = {"workId": state["workId"], "resourceUid": state["resourceUid"],
                     "phase": state["phase"], "attempt": state["attempt"],
                     "executionAuthorized": False}
            self.db.execute("INSERT OR IGNORE INTO delivery_alerts VALUES (?, ?)", (
                fingerprint(alert), json.dumps(alert)))
