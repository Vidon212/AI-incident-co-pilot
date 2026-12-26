"""Fault-test bounded handoffs against the real controller, safety latch, and SQLite store."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import timedelta
import json
from pathlib import Path
import subprocess
import sys
import threading

from test_reliability_controller import ControllerHarness, fixture

from incident_copilot.models import ValidationError
from incident_copilot.events import timestamp
from incident_copilot.reliability_controller import ReliabilityController


class DeliveryHarness(ControllerHarness):
    """Delivery ownership never stands in for independent execution or recovery evidence."""

    def setUp(self):
        """Enable independently configured health and delivery bounds before queuing work."""
        super().setUp()
        self.bundle = fixture("retry-scenario", "delivery")
        self.store.safety.watchdog.configure(self.bundle["watchdogConfig"])
        self.store.safety.apply(self.bundle["initialHealth"])
        self.store.delivery.configure(self.bundle["deliveryPolicy"])
        self.replay(8)
        self.work_id = self.status()["operationId"]

    def event(self, kind, second, payload=None, receipt_id=None):
        """Supply independent role metadata and a deterministic trusted receive time."""
        return {"id": receipt_id or f"{kind}-{second}", "event": kind,
                "principal": self.platform["principals"][
                    "controller" if kind == "tick" else "gitops"],
                "at": f"2026-11-02T12:00:{second:02d}Z", "workId": self.work_id,
                "payload": payload if payload is not None else {"holder": "worker-a"}}

    def report(self, second, outcome, attempt=1, holder="worker-a"):
        """Bind an external worker outcome to the current holder and attempt token."""
        return self.event("report", second, {
            "holder": holder, "attempt": attempt, "outcome": outcome})


class ChangeDeliveryTests(DeliveryHarness):
    """Check claim concurrency, durable outcomes, retries, and ambiguous delivery failures."""

    def test_claim_is_exclusive_across_competing_process_connections(self):
        """Simultaneous claims acquire one local lease and consume one attempt total."""
        barrier = threading.Barrier(2)

        def compete(holder):
            store = ReliabilityController(self.path, self.platform)
            try:
                barrier.wait(timeout=5)
                return store.delivery.apply(self.event("claim", 11, {"holder": holder}, holder))
            finally:
                store.close()

        with ThreadPoolExecutor(max_workers=2) as workers:
            results = list(workers.map(compete, ("worker-a", "worker-b")))
        self.assertEqual(sum(result["claimed"] for result in results), 1)
        self.assertEqual(self.store.delivery.delivery(self.work_id)["attempt"], 1)
        self.assertEqual(len(self.store.change_work("2026-11-02T12:00:11Z")), 1)

    def test_confirmed_non_start_allows_bounded_retry_after_backoff(self):
        """No new Git request or resource transition is needed to retry delivery only."""
        before = self.store.pending_work()
        self.store.delivery.apply(self.event("claim", 11))
        self.store.delivery.apply(self.report(12, "not_started"))
        early = self.store.delivery.apply(self.event("claim", 13))
        self.assertFalse(early["claimed"])
        self.assertEqual(early["reason"], "Backoff")
        retry = self.store.delivery.apply(self.event("claim", 14, {"holder": "worker-b"}))
        self.assertTrue(retry["claimed"])
        self.assertEqual(retry["delivery"]["attempt"], 2)
        self.store.delivery.apply(self.report(15, "accepted", 2, "worker-b"))
        self.assertEqual(self.store.delivery.delivery(self.work_id)["phase"], "Acknowledged")
        self.assertEqual(self.status()["phase"], "Executing")
        self.assertEqual(self.store.pending_work(), before)
        self.assertEqual(self.store.delivery.alerts(), [])

    def test_acknowledgment_never_claims_success_or_releases_target_ownership(self):
        """Acceptance proves handoff only, leaving convergence and SLO verification separate."""
        self.store.delivery.apply(self.event("claim", 11))
        receipt = self.store.delivery.apply(self.report(12, "accepted"))
        self.assertFalse(receipt["executionAuthorized"])
        self.assertEqual(self.status()["phase"], "Executing")
        self.assertEqual(len(self.store.db.execute("SELECT * FROM flights").fetchall()), 1)
        self.assertFalse(self.store.delivery.apply(self.event("claim", 13))["claimed"])
        self.store.reconcile(self.frame(8))
        self.store.reconcile(self.frame(9))
        self.assertEqual(self.status()["phase"], "Succeeded")

    def test_worker_crash_blocks_retry_and_persists_one_escalation_after_restart(self):
        """An expired lease cannot establish that a worker never acted."""
        self.store.delivery.apply(self.event("claim", 11))
        self.store.close()
        self.store = ReliabilityController(self.path, self.platform)
        for second in (16, 17, 18):
            receipt = self.store.delivery.apply(self.event("claim", second, {"holder": "worker-b"}))
            self.assertFalse(receipt["claimed"])
            self.assertEqual(receipt["delivery"]["phase"], "Uncertain")
            self.assertEqual(receipt["delivery"]["attempt"], 1)
        self.assertEqual(len(self.store.delivery.alerts()), 1)
        self.assertEqual(len(self.store.db.execute("SELECT * FROM flights").fetchall()), 1)

    def test_unknown_outcome_escalates_without_an_automatic_retry(self):
        """A worker timeout has the same conservative semantics as a lost acknowledgment."""
        self.store.delivery.apply(self.event("claim", 11))
        self.store.delivery.apply(self.report(12, "unknown"))
        receipt = self.store.delivery.apply(self.event("claim", 13))
        self.assertFalse(receipt["claimed"])
        self.assertEqual(receipt["reason"], "Uncertain")
        self.assertEqual(len(self.store.delivery.alerts()), 1)

    def test_exhausted_attempts_escalate_even_when_every_attempt_never_started(self):
        """Confirmed failures do not allow unbounded redelivery."""
        self.store.delivery.apply(self.event("claim", 11))
        self.store.delivery.apply(self.report(12, "not_started"))
        self.store.delivery.apply(self.event("claim", 14))
        self.store.delivery.apply(self.report(15, "not_started", 2))
        receipt = self.store.delivery.apply(self.event("claim", 17))
        self.assertEqual(receipt["reason"], "Exhausted")
        self.assertFalse(receipt["claimed"])
        self.assertEqual(len(self.store.delivery.alerts()), 1)
        self.assertEqual(self.status()["phase"], "Executing")

    def test_late_non_start_cannot_resolve_uncertainty(self):
        """Even a later reassuring receipt requires independent resolution after lease expiry."""
        self.store.delivery.apply(self.event("claim", 11))
        receipt = self.store.delivery.apply(self.report(16, "not_started"))
        self.assertEqual(receipt["reason"], "LateOutcomeRequiresHumanReview")
        self.assertEqual(receipt["delivery"]["phase"], "Uncertain")
        self.assertEqual(receipt["delivery"]["lateOutcome"], "not_started")
        self.assertFalse(self.store.delivery.apply(self.event("claim", 17))["claimed"])

    def test_reports_bind_the_worker_instance_and_exact_attempt(self):
        """A stale worker cannot acknowledge or release another attempt's ownership."""
        self.store.delivery.apply(self.event("claim", 11))
        for payload in ({"holder": "other", "attempt": 1, "outcome": "not_started"},
                        {"holder": "worker-a", "attempt": 2, "outcome": "accepted"}):
            with self.assertRaises(ValidationError):
                self.store.delivery.apply(self.event("report", 12, payload))
        self.assertEqual(self.store.delivery.delivery(self.work_id)["phase"], "Leased")
        self.store.delivery.apply(self.report(12, "not_started"))
        self.store.delivery.apply(self.event("claim", 14, {"holder": "worker-b"}))
        with self.assertRaises(ValidationError):
            self.store.delivery.apply(self.report(15, "accepted"))
        self.assertEqual(self.store.delivery.delivery(self.work_id)["attempt"], 2)

    def test_duplicate_receipts_are_historical_and_never_grant_a_new_attempt(self):
        """Receipt replay cannot renew the lease or undo a later timeout."""
        claim = self.event("claim", 11)
        original = self.store.delivery.apply(claim)
        self.store.delivery.snapshot("2026-11-02T12:00:16Z")
        repeated = self.store.delivery.apply(claim)
        self.assertTrue(repeated["duplicate"])
        self.assertEqual(repeated["delivery"], original["delivery"])
        self.assertEqual(self.store.delivery.delivery(self.work_id)["phase"], "Uncertain")
        changed = deepcopy(claim)
        changed["payload"]["holder"] = "different-worker"
        with self.assertRaises(ValidationError):
            self.store.delivery.apply(changed)

    def test_lease_cannot_outlive_the_last_healthy_heartbeat(self):
        """A recent claim cannot extend the watchdog's absolute evidence deadline."""
        receipt = self.store.delivery.apply(self.event("claim", 20))
        self.assertTrue(receipt["claimed"])
        self.assertEqual(receipt["delivery"]["leaseExpiresAt"], "2026-11-02T12:00:21+00:00")
        self.store.delivery.apply(self.event("tick", 21, {}))
        self.assertEqual(self.store.delivery.delivery(self.work_id)["phase"], "Uncertain")
        self.assertFalse(self.store.safety.state()["paused"])

    def test_missing_health_blocks_claim_and_preserves_durable_timeout(self):
        """Work selection cannot hide silence inside a rejected or blocked claim."""
        receipt = self.store.delivery.apply(self.event("claim", 22))
        self.assertFalse(receipt["claimed"])
        self.assertEqual(receipt["reason"], "ChangeNotEligible")
        self.assertIsNone(receipt["delivery"])
        self.assertTrue(self.store.safety.state()["paused"])
        self.assertEqual(self.store.safety.state()["epoch"], 2)

    def test_stop_and_resume_between_attempts_never_release_old_work(self):
        """A retry still has to pass the current safety epoch and reviewed operation gates."""
        self.store.delivery.apply(self.event("claim", 11))
        self.store.delivery.apply(self.report(12, "not_started"))
        stop = deepcopy(self.bundle["initialHealth"])
        stop.update(id="stop-delivery", expectedRevision=2, action="observe",
                    principal="controller-principal", operatorStop=True,
                    at="2026-11-02T12:00:13Z", observedAt="2026-11-02T12:00:13Z")
        self.store.safety.apply(stop)
        self.assertFalse(self.store.delivery.apply(self.event("claim", 14))["claimed"])
        resume = {**stop, "id": "resume-delivery", "expectedRevision": 3, "action": "resume",
                  "principal": "reviewer-principal", "operatorStop": False,
                  "at": "2026-11-02T12:00:15Z", "observedAt": "2026-11-02T12:00:15Z"}
        self.store.safety.apply(resume)
        self.assertFalse(self.store.delivery.apply(self.event("claim", 16))["claimed"])
        self.assertEqual(self.store.delivery.delivery(self.work_id)["attempt"], 1)


class DeliveryPolicyTests(DeliveryHarness):
    """Check operation eligibility, independent policy, and the runnable local examples."""

    def test_only_active_change_work_can_be_claimed(self):
        """Unknown IDs and read-only investigation work cannot use this delivery profile."""
        for index, work_id in enumerate(("unknown", next(item["id"] for item in
                self.store.pending_work() if item["kind"] == "collect_telemetry"))):
            frame = self.event("claim", 11 + index)
            frame["workId"] = work_id
            result = self.store.delivery.apply(frame)
            self.assertFalse(result["claimed"])
            self.assertIsNone(result["delivery"])

    def test_independent_role_policy_bounds_and_immutability(self):
        """Workers cannot loosen their own retry count, lease, or backoff."""
        config = self.bundle["deliveryPolicy"]
        before = self.store.delivery.policy()
        self.assertEqual(self.store.delivery.configure(config), before)
        for field, value in (("maxAttempts", 3), ("leaseSeconds", 61), ("retryDelaySeconds", 301),
                             ("maxAttempts", True), ("retryDelaySeconds", 0),
                             ("principal", "gitops-principal")):
            with self.subTest(field=field), self.assertRaises(ValidationError):
                self.store.delivery.configure({**config, field: value})
        frame = self.event("claim", 11)
        for principal in ("investigator-principal", "controller-principal", "reviewer-principal"):
            with self.subTest(principal=principal), self.assertRaises(ValidationError):
                self.store.delivery.apply({**frame, "principal": principal})
        self.assertEqual(self.store.delivery.policy(), before)

    def test_delivery_requires_configured_watchdog(self):
        """Legacy replay mode cannot accidentally enable handoff leases with unknown health."""
        other = ReliabilityController(":memory:", self.platform)
        try:
            with self.assertRaises(ValidationError):
                other.delivery.configure(self.bundle["deliveryPolicy"])
        finally:
            other.close()

    def test_new_backdated_delivery_events_are_rejected(self):
        """Replay deduplication does not permit new events to rewind the receive clock."""
        self.store.delivery.apply(self.event("claim", 11))
        self.store.delivery.apply(self.report(12, "accepted"))
        with self.assertRaises(ValidationError):
            self.store.delivery.apply(self.event("claim", 10))
        self.assertEqual(self.store.delivery.delivery(self.work_id)["phase"], "Acknowledged")

    def test_claim_after_convergence_cannot_redeliver_completed_work(self):
        """Current lifecycle state is checked inside the claim transaction."""
        heartbeat = deepcopy(self.bundle["initialHealth"])
        heartbeat.update(id="health-before-convergence", expectedRevision=2, action="observe",
                         principal="controller-principal", at="2026-11-02T12:00:20Z",
                         observedAt="2026-11-02T12:00:20Z")
        self.store.safety.apply(heartbeat)
        self.store.reconcile(self.frame(8))
        claim = self.event("claim", 11)
        claim["at"] = "2026-11-02T12:01:01Z"
        receipt = self.store.delivery.apply(claim)
        self.assertFalse(receipt["claimed"])
        self.assertEqual(receipt["reason"], "ChangeNotEligible")

    def test_lease_cannot_outlive_authorization_with_fresh_heartbeats(self):
        """Healthy dependencies cannot extend the independent action approval window."""
        expires = timestamp(self.status()["authorizationExpiresAt"])
        at = timestamp("2026-11-02T12:00:20Z")
        while at < expires:
            heartbeat = deepcopy(self.bundle["initialHealth"])
            heartbeat.update(id=f"health-{int(at.timestamp())}",
                             expectedRevision=self.store.safety.state()["revision"],
                             action="observe", principal="controller-principal",
                             at=at.isoformat(), observedAt=at.isoformat())
            self.store.safety.apply(heartbeat)
            at += timedelta(seconds=30)
        claim = self.event("claim", 11)
        claim["at"] = (expires - timedelta(seconds=1)).isoformat()
        receipt = self.store.delivery.apply(claim)
        self.assertTrue(receipt["claimed"])
        self.assertEqual(timestamp(receipt["delivery"]["leaseExpiresAt"]), expires)

    def test_independently_reviewed_rollback_has_its_own_delivery(self):
        """A forward handoff does not authorize or deduplicate a separate reviewed reversal."""
        self.store.delivery.apply(self.event("claim", 11))
        self.store.delivery.apply(self.report(12, "accepted"))
        scenario = fixture("rollback-scenario")
        self.store.reconcile(self.frame(8, scenario))
        self.store.reconcile(self.frame(9, scenario))
        resume = deepcopy(self.bundle["initialHealth"])
        resume.update(id="rollback-health", expectedRevision=3,
                      at="2026-11-02T12:11:59Z", observedAt="2026-11-02T12:11:59Z")
        self.store.safety.apply(resume)
        self.store.reconcile(self.frame(10, scenario))
        rollback_id = self.status()["rollbackOperationId"]
        claim = self.event("claim", 11)
        claim.update(id="claim-rollback", workId=rollback_id, at="2026-11-02T12:12:01Z")
        receipt = self.store.delivery.apply(claim)
        self.assertTrue(receipt["claimed"])
        self.assertNotEqual(rollback_id, self.work_id)
        self.assertEqual(self.store.delivery.delivery(self.work_id)["phase"], "Acknowledged")

    def test_cli_retry_and_uncertainty_replay_across_restarts(self):
        """Published local examples keep claims, acknowledgments, and alerts durable."""
        root = Path(__file__).resolve().parents[1]
        command = [sys.executable, "-m", "incident_copilot.delivery_cli", "--platform",
                   "examples/controller/platform.json", "--seed",
                   "examples/automation-safety/interrupted-scenario.json", "--review-context",
                   "examples/autonomy/hpa-context.json", "--capability-platform",
                   "examples/rollout/capability-platform.json", "--replay",
                   "examples/rollout/replay.json"]
        for scenario, phase, attempt, alerts in (("retry", "Acknowledged", 2, 0),
                                                  ("uncertain", "Uncertain", 1, 1)):
            for _ in range(2):
                result = subprocess.run(command + ["--scenario",
                    f"examples/delivery/{scenario}-scenario.json", "--state",
                    str(Path(self.directory.name) / f"cli-{scenario}.sqlite3")],
                    cwd=root, capture_output=True, text=True, check=False)
                self.assertEqual(result.returncode, 0, result.stderr)
                report = json.loads(result.stdout)
                self.assertEqual(report["deliveries"][0]["phase"], phase)
                self.assertEqual(report["deliveries"][0]["attempt"], attempt)
                self.assertEqual(len(report["alerts"]), alerts)
                self.assertFalse(report["execution_authorized"])
                self.assertEqual(sum(item["kind"] == "request_git_workflow"
                                     for item in report["pending_work"]), 1)
