"""Inject automation failures into real durable reconciliation and recovery paths."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys

from test_reliability_controller import ControllerHarness, fixture

from incident_copilot.automation_safety import HEALTH_CHECKS, SafetyPaused
from incident_copilot.models import ValidationError
from incident_copilot.reliability_controller import ReliabilityController


class AutomationFailureTests(ControllerHarness):
    """Dependencies cannot release change work or lose uncertain target ownership."""

    def control(self, action="observe", checks=None, at="2026-11-02T12:00:09Z"):
        """Supply independently owned dependency health and a trusted receive clock."""
        revision = self.store.safety.state()["revision"]
        return {"id": f"safety-{revision}", "expectedRevision": revision,
                "principal": self.platform["principals"][
                    "reviewer" if action == "resume" else "controller"],
                "at": at, "action": action, "observedAt": at,
                "checks": {key: key not in (checks or []) for key in HEALTH_CHECKS},
                "operatorStop": False}

    def test_each_dependency_failure_blocks_new_change_atomically(self):
        """Every outage signal prevents work, status changes, and lock acquisition."""
        self.replay(5)
        for check in sorted(HEALTH_CHECKS):
            with self.subTest(check=check):
                self.store.safety.apply(self.control(checks=[check]))
                before = self.store.pending_work()
                status = self.status()
                with self.assertRaises(SafetyPaused):
                    self.store.reconcile(self.frame(5))
                self.assertEqual(self.status(), status)
                self.assertEqual(self.store.pending_work(), before)
                self.assertEqual(self.store.db.execute("SELECT * FROM flights").fetchall(), [])

    def test_latch_survives_restart_and_healthy_observation(self):
        """A recovered dependency cannot silently re-enable automation."""
        self.replay(5)
        self.store.safety.apply(self.control(checks=["modelAvailable"]))
        self.store.close()
        self.store = ReliabilityController(self.path, self.platform)
        self.store.safety.apply(self.control())
        self.assertTrue(self.store.safety.state()["paused"])
        self.assertIn("modelAvailable", self.store.safety.state()["reasons"])
        with self.assertRaises(SafetyPaused):
            self.store.reconcile(self.frame(5))

    def test_resume_requires_new_policy_review_before_dispatch(self):
        """Recovery cannot reuse eligibility computed before a failure."""
        self.replay(5)
        self.store.safety.apply(self.control(checks=["policyAvailable"]))
        self.store.safety.apply(self.control("resume"))
        expired = self.frame(5)
        expired["at"] = "2026-11-02T12:00:09Z"
        self.store.reconcile(expired)
        self.assertEqual(self.status()["phase"], "AwaitingApproval")
        self.assertNotIn("request_git_workflow", {item["kind"]
                                                 for item in self.store.pending_work()})
        review = self.frame(4)
        review.update(id="fresh-review", expectedRevision=3, at="2026-11-02T12:00:09Z")
        self.store.reconcile(review)
        dispatch = self.frame(5)
        dispatch.update(id="fresh-dispatch", expectedRevision=4, at="2026-11-02T12:00:10Z")
        self.store.reconcile(dispatch)
        self.assertEqual(len(self.store.change_work("2026-11-02T12:00:10Z")), 1)

    def test_queued_work_stays_invalid_after_resume_and_restart(self):
        """A stop fences previously queued work even when its approval has not expired."""
        self.replay(8)
        self.assertEqual(len(self.store.change_work("2026-11-02T12:00:10Z")), 1)
        self.store.safety.apply(self.control(checks=["gitopsAvailable"]))
        self.assertEqual(self.store.change_work("2026-11-02T12:00:10Z"), [])
        self.store.safety.apply(self.control("resume"))
        self.store.close()
        self.store = ReliabilityController(self.path, self.platform)
        self.assertEqual(self.store.change_work("2026-11-02T12:00:10Z"), [])
        self.assertEqual(self.status()["phase"], "Executing")
        self.assertEqual(len(self.store.db.execute("SELECT * FROM flights").fetchall()), 1)
        self.assertEqual(sum(item["kind"] == "request_git_workflow"
                             for item in self.store.pending_work()), 1)

    def test_inflight_receipts_can_verify_while_paused(self):
        """A stop cannot erase independently observed recovery or claim failure itself."""
        self.replay(8)
        self.store.safety.apply(self.control(checks=["modelAvailable"]))
        self.store.reconcile(self.frame(8))
        self.store.reconcile(self.frame(9))
        self.assertEqual(self.status()["phase"], "Succeeded")
        self.assertTrue(self.store.safety.state()["paused"])
        self.assertEqual(self.store.change_work("2026-11-02T12:11:00Z"), [])

    def test_pause_blocks_reversal_without_releasing_lock(self):
        """Failure plus a stop is never implicit permission for a rollback."""
        scenario = fixture("rollback-scenario")
        self.replay(10, scenario)
        self.store.safety.apply(self.control(checks=["failureBudgetAvailable"],
                                           at="2026-11-02T12:11:00Z"))
        with self.assertRaises(SafetyPaused):
            self.store.reconcile(self.frame(10, scenario))
        self.assertEqual(self.status()["phase"], "Failed")
        self.assertEqual(len(self.store.db.execute("SELECT * FROM flights").fetchall()), 1)

    def test_control_replay_conflicts_and_roles(self):
        """Reset is independently reviewed; duplicate and conflicting controls are atomic."""
        frame = self.control(checks=["telemetryFresh"])
        self.store.safety.apply(frame)
        self.assertTrue(self.store.safety.apply(frame)["duplicate"])
        changed = deepcopy(frame)
        changed["operatorStop"] = True
        with self.assertRaises(ValidationError):
            self.store.safety.apply(changed)
        stale = self.control("resume")
        stale["expectedRevision"] = 0
        with self.assertRaises(ValidationError):
            self.store.safety.apply(stale)
        for role in ("controller", "investigator", "gitops", "verifier", "collector"):
            reset = self.control("resume")
            reset["principal"] = self.platform["principals"][role]
            with self.subTest(role=role), self.assertRaises(ValidationError):
                self.store.safety.apply(reset)
        self.assertTrue(self.store.safety.state()["paused"])

    def test_unhealthy_stale_future_and_untyped_recovery_are_rejected(self):
        """Recovery needs exact booleans, fresh evidence, and a monotonic receive clock."""
        self.store.safety.apply(self.control(checks=["independentPaging"]))
        for mutation in ({"checks": {key: False for key in HEALTH_CHECKS}},
                         {"observedAt": "2026-11-02T11:00:00Z"},
                         {"observedAt": "2026-11-02T12:01:00Z"},
                         {"at": "2026-11-02T12:00:00Z"},
                         {"operatorStop": 1}, {"operatorStop": True}):
            reset = self.control("resume")
            reset.update(mutation)
            with self.subTest(mutation=mutation), self.assertRaises(ValidationError):
                self.store.safety.apply(reset)
        self.assertEqual(self.store.safety.state()["revision"], 1)

    def test_stale_health_and_operator_stop_trip_without_an_outage(self):
        """Unknown health fails closed and manual stop applies even to healthy systems."""
        stale = self.control()
        stale["observedAt"] = "2026-11-02T11:59:00Z"
        self.store.safety.apply(stale)
        self.assertIn("HealthSnapshotNotFresh", self.store.safety.state()["reasons"])
        self.store.safety.apply(self.control("resume"))
        stop = self.control()
        stop["operatorStop"] = True
        self.store.safety.apply(stop)
        self.assertTrue(self.store.safety.state()["paused"])

    def test_expired_and_completed_work_are_never_dispatch_candidates(self):
        """History must not become a retry queue after approval expiry or completion."""
        self.replay(8)
        self.assertEqual(self.store.change_work("2026-11-02T12:06:00Z"), [])
        self.assertEqual(self.store.change_work("2026-11-02T12:00:00Z"), [])
        self.store.reconcile(self.frame(8))
        self.assertEqual(self.store.change_work("2026-11-02T12:01:01Z"), [])

    def test_cli_stop_restart_and_resume_preserve_fenced_history(self):
        """The documented CLI workflow persists controls with clear machine-readable results."""
        root = Path(__file__).resolve().parents[1]
        path = str(Path(self.directory.name) / "cli.sqlite3")
        command = [sys.executable, "-m", "incident_copilot.controller_cli", "--state", path,
                   "--platform", "examples/controller/platform.json",
                   "--review-context", "examples/autonomy/hpa-context.json",
                   "--capability-platform", "examples/rollout/capability-platform.json",
                   "--replay", "examples/rollout/replay.json",
                   "--scenario", "examples/automation-safety/interrupted-scenario.json"]
        for name, paused in (("stop", True), ("stop", True), ("resume", False)):
            result = subprocess.run(command + ["--safety-controls",
                f"examples/automation-safety/{name}-controls.json"], cwd=root,
                capture_output=True, text=True, check=False)
            self.assertEqual(result.returncode, 0, result.stderr)
            report = json.loads(result.stdout)
            self.assertEqual(report["safety"]["paused"], paused)
            self.assertEqual(report["change_work"], [])
            self.assertFalse(report["execution_authorized"])
            self.assertEqual(sum(item["kind"] == "request_git_workflow"
                                 for item in report["pending_work"]), 1)
