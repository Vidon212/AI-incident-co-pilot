"""Exercise durable heartbeat expiry at actual controller and work-selection boundaries."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

from test_reliability_controller import ControllerHarness, fixture

from incident_copilot.automation_safety import HEALTH_CHECKS, SafetyPaused
from incident_copilot.models import ValidationError
from incident_copilot.reliability_controller import ReliabilityController


class HealthWatchdogTests(ControllerHarness):
    """Silence fences work, survives failed transactions, and cannot reset itself."""

    def config(self):
        """Bind a one-minute watchdog before the existing synthetic incident begins."""
        return {"id": "watchdog-policy-1", "principal": self.platform["principals"]["reviewer"],
                "at": "2026-11-02T11:59:20Z", "expectedRevision": 0,
                "maxHeartbeatAgeSeconds": 60}

    def control(self, at, action="observe", observed=None):
        """Create fresh all-healthy evidence with the current safety revision."""
        revision = self.store.safety.state()["revision"]
        return {"id": f"heartbeat-{revision}", "expectedRevision": revision, "at": at,
                "principal": self.platform["principals"][
                    "reviewer" if action == "resume" else "controller"],
                "action": action, "observedAt": observed or at,
                "checks": {key: True for key in HEALTH_CHECKS}, "operatorStop": False}

    def enable(self):
        """Enable in fail-closed mode, then independently approve initial healthy operation."""
        self.store.safety.watchdog.configure(self.config())
        self.store.safety.apply(self.control("2026-11-02T11:59:21Z", "resume"))

    def test_configuration_is_independent_immutable_and_idempotent(self):
        """An enabled watchdog cannot be silently disabled or given a larger deadline."""
        config = self.config()
        for field, value in (("principal", "controller-principal"),
                             ("maxHeartbeatAgeSeconds", True),
                             ("maxHeartbeatAgeSeconds", 0),
                             ("maxHeartbeatAgeSeconds", 301), ("expectedRevision", True),
                             ("expectedRevision", 1)):
            bad = {**config, field: value}
            with self.subTest(field=field, value=value), self.assertRaises(ValidationError):
                self.store.safety.watchdog.configure(bad)
        self.store.safety.watchdog.configure(config)
        before = self.store.safety.state()
        self.store.safety.watchdog.configure(config)
        self.assertEqual(self.store.safety.state(), before)
        with self.assertRaises(ValidationError):
            self.store.safety.watchdog.configure({**config, "maxHeartbeatAgeSeconds": 120})
        self.assertTrue(before["paused"])
        self.assertEqual(before["epoch"], 1)
        self.assertIn("WatchdogHeartbeatMissing", before["reasons"])

    def test_no_initial_heartbeat_blocks_review_without_queuing_changes(self):
        """Enabling requires fresh independent recovery before any new eligibility review."""
        self.store.safety.watchdog.configure(self.config())
        self.replay(4)
        before = self.store.pending_work()
        with self.assertRaises(SafetyPaused):
            self.store.reconcile(self.frame(4))
        self.assertEqual(self.store.pending_work(), before)
        self.assertEqual(self.status()["phase"], "Validating")

    def test_healthy_heartbeat_extends_deadline_without_advancing_epoch(self):
        """Fresh controller observations can maintain an active watchdog without a new grant."""
        self.enable()
        self.replay(4)
        self.store.safety.apply(self.control("2026-11-02T11:59:50Z"))
        self.store.reconcile(self.frame(4))
        self.store.safety.watchdog.poll("2026-11-02T12:00:50Z")
        self.assertFalse(self.store.safety.state()["paused"])
        self.assertEqual(self.store.safety.state()["epoch"], 1)
        self.store.safety.watchdog.poll("2026-11-02T12:00:51Z")
        self.assertTrue(self.store.safety.state()["paused"])

    def test_rejected_dispatch_cannot_roll_back_timeout_latch(self):
        """Detection commits before the resource transaction rejects unsafe dispatch."""
        self.enable()
        self.replay(5)
        frame = self.frame(5)
        frame["at"] = "2026-11-02T12:00:22Z"
        before = self.store.pending_work()
        revision = self.store.resource("proposal-uid")["revision"]
        with self.assertRaises(SafetyPaused):
            self.store.reconcile(frame)
        self.assertEqual(self.store.pending_work(), before)
        self.assertEqual(self.store.resource("proposal-uid")["revision"], revision)
        self.assertEqual(self.store.safety.state()["revision"], 3)
        self.assertIn("WatchdogHeartbeatExpired", self.store.safety.state()["reasons"])
        self.store.close()
        self.store = ReliabilityController(self.path, self.platform)
        self.assertTrue(self.store.safety.state()["paused"])
        self.assertEqual(self.store.safety.watchdog.state()["config"], self.config())

    def test_work_selection_detects_silence_without_scheduler(self):
        """Queued work is fenced even when no explicit watchdog tick was delivered."""
        self.enable()
        self.replay(8)
        self.assertEqual(len(self.store.change_work("2026-11-02T12:00:20Z")), 1)
        self.assertEqual(self.store.change_work("2026-11-02T12:00:22Z"), [])
        self.assertEqual(len(self.store.db.execute("SELECT * FROM flights").fetchall()), 1)
        self.store.safety.apply(self.control("2026-11-02T12:00:23Z", "resume"))
        self.assertEqual(self.store.change_work("2026-11-02T12:00:24Z"), [])
        self.assertEqual(self.status()["phase"], "Executing")

    def test_late_healthy_message_cannot_hide_a_missed_interval(self):
        """The first late heartbeat trips the latch and must reload its safety revision."""
        self.enable()
        late = self.control("2026-11-02T12:00:22Z")
        with self.assertRaises(ValidationError):
            self.store.safety.apply(late)
        self.assertTrue(self.store.safety.state()["paused"])
        self.store.safety.apply(self.control("2026-11-02T12:00:22Z"))
        self.assertTrue(self.store.safety.state()["paused"])
        self.store.safety.apply(self.control("2026-11-02T12:00:23Z", "resume"))
        self.assertFalse(self.store.safety.state()["paused"])

    def test_age_uses_observation_time_and_rejects_preconfiguration_evidence(self):
        """Recent receipt time cannot make older dependency evidence fresh."""
        self.enable()
        self.store.safety.apply(self.control("2026-11-02T12:00:00Z",
                                            observed="2026-11-02T11:59:30Z"))
        self.store.safety.watchdog.poll("2026-11-02T12:00:31Z")
        self.assertTrue(self.store.safety.state()["paused"])
        old = self.control("2026-11-02T12:00:31Z", "resume", "2026-11-02T11:59:19Z")
        with self.assertRaises(ValidationError):
            self.store.safety.apply(old)

    def test_shorter_watchdog_ttl_applies_to_recovery_evidence(self):
        """Stage 17's 60-second snapshot limit cannot relax a stricter watchdog policy."""
        self.store.safety.watchdog.configure({**self.config(), "maxHeartbeatAgeSeconds": 10})
        old = self.control("2026-11-02T11:59:40Z", "resume", "2026-11-02T11:59:20Z")
        with self.assertRaises(ValidationError):
            self.store.safety.apply(old)
        self.assertTrue(self.store.safety.state()["paused"])

    def test_initial_recovery_rejects_preconfiguration_and_future_observations(self):
        """Evidence close in age still cannot precede policy activation or come from the future."""
        self.store.safety.watchdog.configure(self.config())
        for observed in ("2026-11-02T11:59:19Z", "2026-11-02T11:59:22Z"):
            control = self.control("2026-11-02T11:59:21Z", "resume", observed)
            with self.subTest(observed=observed), self.assertRaises(ValidationError):
                self.store.safety.apply(control)
        self.assertIsNone(self.store.safety.state().get("lastHealthyObservedAt"))
        self.store.safety.apply(self.control("2026-11-02T11:59:21Z", "resume"))
        self.assertFalse(self.store.safety.state()["paused"])

    def test_tick_deduplication_roles_and_clock_rollback(self):
        """Replay cannot renew health or bypass the durable trusted-clock watermark."""
        self.enable()
        tick = {"id": "tick-expired", "principal": "controller-principal",
                "at": "2026-11-02T12:00:22Z"}
        self.store.safety.watchdog.tick(tick)
        revision = self.store.safety.state()["revision"]
        self.store.safety.watchdog.poll("2026-11-02T12:00:23Z")
        self.assertEqual(self.store.safety.state()["revision"], revision)
        self.assertTrue(self.store.safety.watchdog.tick(tick)["duplicate"])
        for bad in ({**tick, "at": "2026-11-02T12:00:24Z"},
                    {**tick, "principal": "investigator-principal"}):
            with self.assertRaises(ValidationError):
                self.store.safety.watchdog.tick(bad)
        with self.assertRaises(ValidationError):
            self.store.safety.watchdog.poll("2026-11-02T12:00:20Z")
        with self.assertRaises(ValidationError):
            self.store.safety.apply(self.control("2026-11-02T12:00:21Z", "resume"))

    def test_duplicate_heartbeat_does_not_renew_health_after_restart(self):
        """A retransmitted healthy receipt retains its original observation deadline."""
        self.enable()
        heartbeat = self.control("2026-11-02T11:59:50Z")
        self.store.safety.apply(heartbeat)
        self.store.close()
        self.store = ReliabilityController(self.path, self.platform)
        self.assertTrue(self.store.safety.apply(heartbeat)["duplicate"])
        self.store.safety.watchdog.poll("2026-11-02T12:00:51Z")
        self.assertTrue(self.store.safety.state()["paused"])

    def test_independent_recovery_receipts_continue_after_expiry(self):
        """A watchdog timeout cannot discard externally verified convergence or recovery."""
        self.enable()
        self.replay(8)
        self.store.reconcile(self.frame(8))
        self.assertTrue(self.store.safety.state()["paused"])
        self.store.reconcile(self.frame(9))
        self.assertEqual(self.status()["phase"], "Succeeded")
        self.assertEqual(self.store.db.execute("SELECT * FROM flights").fetchall(), [])

    def test_watchdog_timeout_blocks_rollback_with_uncertain_lock_preserved(self):
        """A missed heartbeat cannot authorize reversal of an externally applied change."""
        self.enable()
        scenario = fixture("rollback-scenario")
        self.replay(10, scenario)
        with self.assertRaises(SafetyPaused):
            self.store.reconcile(self.frame(10, scenario))
        self.assertEqual(self.status()["phase"], "Failed")
        self.assertEqual(len(self.store.db.execute("SELECT * FROM flights").fetchall()), 1)
        self.assertNotIn("request_reviewed_git_revert", {
            item["kind"] for item in self.store.pending_work()})

    def test_second_connection_observes_timeout_and_fences_prior_authorization(self):
        """Every controller instance uses the same persistent policy, clock, and epoch."""
        self.enable()
        self.replay(5)
        other = ReliabilityController(self.path, self.platform)
        try:
            other.safety.watchdog.poll("2026-11-02T12:00:22Z")
            self.assertTrue(self.store.safety.state()["paused"])
            self.store.safety.apply(self.control("2026-11-02T12:00:23Z", "resume"))
            self.assertFalse(other.safety.state()["paused"])
            frame = self.frame(5)
            frame["at"] = "2026-11-02T12:00:24Z"
            other.reconcile(frame)
            self.assertEqual(self.status()["phase"], "AwaitingApproval")
            self.assertNotIn("request_git_workflow", {
                item["kind"] for item in self.store.pending_work()})
        finally:
            other.close()

    def test_cli_replay_restart_and_recovery_are_idempotent(self):
        """Documented examples retain the latch across separate CLI invocations."""
        root = Path(__file__).resolve().parents[1]
        command = [sys.executable, "-m", "incident_copilot.watchdog_cli", "--platform",
                   "examples/controller/platform.json", "--state",
                   str(Path(self.directory.name) / "watchdog-cli.sqlite3"), "--scenario"]
        for scenario, paused in (("timeout", True), ("timeout", True),
                                 ("recovery", False), ("recovery", False)):
            result = subprocess.run(command + [f"examples/watchdog/{scenario}-scenario.json"],
                                    cwd=root, capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["safety"]["paused"], paused)
            self.assertFalse(report["execution_authorized"])
            self.assertEqual(report["safety"]["epoch"], 2)

    def test_changed_receipt_and_malformed_controls_cannot_update_watchdog(self):
        """Invalid producer data cannot advance the clock or extend health."""
        self.enable()
        control = self.control("2026-11-02T11:59:50Z")
        self.store.safety.apply(control)
        before = deepcopy(self.store.safety.watchdog.state())
        for change in ({"action": []}, {"principal": "investigator-principal"},
                       {"at": "2026-11-02T12:50:00Z"}):
            bad = {**control, **change}
            with self.assertRaises(ValidationError):
                self.store.safety.apply(bad)
        self.assertEqual(self.store.safety.watchdog.state(), before)
