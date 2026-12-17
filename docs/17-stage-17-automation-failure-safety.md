# Stage 17: automation-failure safety

[Back to README](../README.md)

Session 17 adds a persistent stop latch to the Stage 16 local reconciliation core.
Dependency failures can stop new changes without discarding uncertain execution,
releasing target ownership, or preventing independent recovery observations. The
core records work and review artifacts; it never executes infrastructure changes.

## Run the failure and recovery replay

```bash
make safety-stop PYTHON=.venv/bin/python
make safety-resume PYTHON=.venv/bin/python
```

Run these in order with the same `SAFETY_STATE` SQLite path. Use a new path for a
fresh experiment. The first command replays an eligible HPA change through its
queued Git workflow, then applies a synthetic model outage. The output has
`safety.paused: true`, one historical `request_git_workflow`, and empty
`change_work`. The second applies a fresh, independently reviewed recovery
receipt. It clears the stop but leaves `change_work` empty: earlier queued work
was invalidated by the failure. The proposal remains `Executing` and retains its
target lock because an external worker might already have acted.

Both commands exit zero when valid receipts were processed. Inspect `safety` and
resource phases for the result; exit zero never authorizes execution. Repeated
identical receipts are idempotent, including across process restarts. Running
`safety-resume` without the preceding stop fails its expected safety revision.
The fixture clock is November 2, matching the Stage 10/15 synthetic approvals.

`controller_cli --safety-controls FILE` applies a JSON list of controls **after**
the scenario frames. To interleave controls and reconciliation, an adapter calls
`store.safety.apply(control)` and `store.reconcile(frame)` in the desired order.
The tests exercise stops before dispatch, during execution, and before rollback.

## Dependency and operator controls

Every safety receipt has an ID, expected safety revision, producer principal,
trusted receive time, observation time, action, exact boolean health checks, and
`operatorStop`. The safety revision is separate from each resource's revision.

| Check | Failure represented by `false` |
| --- | --- |
| `modelAvailable` | Model timeout or outage |
| `telemetryFresh` | Missing or stale operational evidence |
| `policyAvailable` | Policy review service unavailable |
| `gitopsAvailable` | GitOps service unavailable or stalled |
| `independentMonitoring` | Existing monitoring cannot operate independently |
| `independentPaging` | Existing human paging cannot operate independently |
| `failureBudgetAvailable` | External retry/failure budget exhausted |

An `observe` receipt comes from the platform's controller principal. Any false
check, `operatorStop: true`, or snapshot outside the preceding 60 seconds trips
the latch. Future observations also trip it. Reasons accumulate until recovery;
healthy observations cannot silently resume automation. Each failure advances a
durable safety epoch. Receipt IDs cannot be reused for different content, clocks
cannot move backwards, and stale safety revisions are rejected atomically.

Only the distinct reviewer principal can issue `resume`. Every check must be
true, the stop must be clear, and the observation must be fresh. Recovery clears
the latch but preserves the epoch. An authorization made before the failure
returns to `AwaitingApproval` on the next dispatch tick, requiring a new policy
review against fresh evidence. It cannot reuse its old eligibility after recovery.

## Work and in-flight invariants

While paused, policy review, new forward dispatch, and rollback dispatch reject
with `SafetyPaused`. Their transaction cannot leave behind a status transition,
receipt, work item, or target lock. Read-only investigation, lifecycle timeout
escalation, and independent GitOps/verification receipts can continue. A failed
verification still requests independent rollback review; the stop prevents that
review from queuing a reversal until recovery. No outage causes an automatic
rollback, retry loop, or claimed service recovery.

`pending_work()` is the historical outbox. It contains requests that may be
expired, completed, or invalidated. **It must never be dispatched blindly.**
`change_work(now)` filters forward/reversal requests against the current latch,
safety epoch, active operation ID, resource phase, authorization expiry, and
one-hour lifecycle deadline. It also rejects a selection clock earlier than the
latest safety control or operation. Each returned item still has
`executionAuthorized: false`.

Selection takes a consistent local SQLite transaction. A stop cannot recall an
already delivered request or establish whether an external operation occurred.
Workers must recheck current safety and authorization at the side-effect boundary,
along with identity, current target state, Git head, policy, and revocation. A
production worker needs an authenticated fencing protocol and idempotent execution;
the returned list is neither a credential nor an atomic external execution lease.

Invalidated in-flight proposals retain their lock and operation ID. Independent
convergence and SLO receipts can resolve them; successful verification releases
ownership through the existing lifecycle. If the operation never ran or its result
is unknown, human resolution remains an external integration. The reference has
no automatic lock cleanup or manual unlock API. Resetting safety alone must not
hide this uncertainty or enqueue another PR.

## Integration boundary and verification

The latch starts active for compatibility with existing finite replays. This is
an explicit stop control, not a dependency heartbeat watchdog. Missing safety
receipts alone do not trip it. External adapters must detect timeouts, supply
fresh authenticated observations, enforce query/retry budgets, schedule deadlines,
and keep monitoring/paging available without the model or controller. The health
booleans and principal strings are synthetic attestations, not live probes or
authentication. No production failover or availability guarantee is implemented.

[Stage 18](18-stage-18-health-watchdog.md) adds an opt-in durable heartbeat
deadline. It detects missing reports at trusted ticks and change boundaries;
the explicit-stop mode described above remains the default without configuration.

The fault tests drive the real controller and SQLite store. They cover every
dependency failure, manual stops, restart persistence, healthy observations that
cannot reset the latch, independent recovery, stale/future inputs, role spoofing,
revision conflicts, duplicate delivery, fenced queued work, in-flight verification,
and blocked reversals with preserved target ownership. The complete earlier-stage
test suite also runs to check lifecycle compatibility.

Continue with [local and Kubernetes deployment](19-local-and-kubernetes.md).
