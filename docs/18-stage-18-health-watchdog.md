# Stage 18: health heartbeat watchdog

[Back to README](../README.md)

Stage 17 pauses automation when an adapter reports a failure. Session 18 also
detects missing reports: an independently configured heartbeat deadline drives
the same durable stop latch. Timeout detection runs at scheduler ticks,
reconciliation, incoming health controls, and change-work selection. The code
remains a local replay core; it runs no background timer or production worker.

## Run the timeout and recovery examples

```bash
make watchdog-timeout PYTHON=.venv/bin/python
make watchdog-recovery PYTHON=.venv/bin/python
```

`WATCHDOG_STATE` selects the SQLite path. Run the commands against the same path
to see restart persistence. Each command is also a complete standalone replay
against a fresh store. Exact configuration, control, and tick replays are
idempotent. The fixture clock is November 2, matching the prior synthetic inputs.

The timeout example enables a 60-second watchdog, records independent initial
health approval at `12:00:01Z`, then receives a healthy controller heartbeat at
`12:00:20Z`. The next scheduler tick is `12:01:21Z`: the observation is 61 seconds
old, so the output has `safety.paused: true`, reason `WatchdogHeartbeatExpired`,
and safety epoch 2. A heartbeat exactly 60 seconds old remains within the bound.

The recovery example replays that prefix, records restored health, and obtains
an independent reviewer receipt at `12:01:23Z`. The latch clears while epoch 2
remains. Restored controller health alone cannot resume automation, and earlier
queued work cannot become eligible again. Exit zero means the replay was accepted;
`execution_authorized` remains false in every result.

## Policy and trust

`store.safety.watchdog.configure(config)` accepts exactly:

| Field | Meaning |
| --- | --- |
| `id` | Named configuration identity |
| `principal` | Platform's distinct reviewer principal |
| `at` | Trusted configuration receive time |
| `expectedRevision` | Current Stage 17 safety revision |
| `maxHeartbeatAgeSeconds` | Integer from 10 through 300 |

Configuration is immutable in the state file. Replaying identical configuration
does nothing; replacement, disabling, or loosening the deadline is rejected.
Policy migration is outside this stage. The platform binding from Stage 16 still
prevents another namespace, principal mapping, or target catalog from reopening
the same state as its own.

Enabling immediately pauses with `WatchdogHeartbeatMissing`, advances the safety
revision and epoch, and discards any earlier heartbeat as a basis for operation.
An independent initial `resume` must attest fresh, all-healthy dependencies. The
default remains Stage 17's explicit-stop mode until configuration is provided;
existing replay scenarios retain their behavior.

The watchdog uses the `observedAt` of the most recent accepted all-healthy
Stage 17 control, including independent recovery review. It does not renew health
from delivery time, resource events, scheduler ticks, duplicate controls, unhealthy
reports, or stale/future snapshots. Incoming controls retain the Stage 17
60-second evidence limit; a shorter watchdog deadline tightens that limit.
Observations predating configuration cannot establish initial or recovered health.

These checks concern a single aggregate health snapshot. An external trusted
collector must assess every Stage 17 dependency, including independent monitoring
and paging, and authenticate its provenance. Principal strings in fixtures model
isolated roles; they are not an authentication implementation.

## Detection, transactions, and recovery

`watchdog.tick({id, principal, at})` accepts controller-owned scheduler events.
Tick IDs bind exact content and survive restart. `watchdog.poll(now)` supplies the
same deadline check for local trusted adapters. Neither API creates a timer;
callers must schedule ticks and supply a current, trusted receive clock.

Deadline checks also run before a new reconciliation receipt, before a new health
control, and whenever `change_work(now)` selects external change candidates. A
missed scheduler tick therefore cannot leave queued work eligible when selection
or reconciliation resumes with the current clock. A stopped process cannot detect
expiry until it runs again. Independent monitoring and paging must continue to
operate outside this process.

Detection commits in its own SQLite transaction before the requested resource or
health-control transaction runs. If dispatch is then rejected with `SafetyPaused`,
the timeout latch, epoch, and clock survive that rejection. Existing resource
status, outbox history, and target ownership remain intact. Repeated checks of the
same timeout do not repeatedly advance safety revision or epoch.

A late healthy message first discovers any missed interval. That stop advances
the safety revision, so a control prepared against the previous revision fails
and must reload current state. A new healthy controller report can then update
health but leaves automation paused. Only a fresh independent `resume` can clear
the latch. An earlier authorization returns to `AwaitingApproval` before forward
dispatch; earlier queued requests remain fenced by their old safety epoch.

The watchdog persists a receive-clock high-water mark. New events and selection
calls with an earlier clock are rejected. Exact duplicate receipts retain their
recorded result without rewinding the clock or renewing health. A replay can thus
return an old receipt alongside the current overall safety snapshot; the latter
is authoritative for the current latch.

Independent GitOps and SLO receipts can still establish convergence and recovery
while paused. A timeout cannot authorize an automatic reversal, lose an uncertain
target lock, or claim that an external operation never ran. External workers must
recheck current safety and authorization at the side-effect boundary and provide
their own authenticated fencing and idempotency. Work selection grants no
execution lease or credentials.

## Verification and remaining integration

The tests exercise real SQLite controller stores: missing initial health, exact
deadline boundaries, observation age, late reports, stale/future evidence, duplicate
delivery, malformed controls, role separation, immutable policy, clock rollback,
restart and two-connection visibility, persistence after rejected dispatch,
queued-work fencing, blocked rollback, and independent recovery verification.
CLI tests replay timeout and recovery across separate processes. Container CI
also includes the isolated timeout example; Docker was not run locally.

Live probes, authenticated transports, scheduler availability, clock trust,
per-dependency leases, delivery acknowledgments, and distributed execution fencing
remain external integrations. This stage does not claim production failover or
continuous availability while the controller itself is down.

[Stage 19](19-stage-19-change-delivery.md) adds local change-handoff claims,
acknowledgments, bounded non-start retries, and durable uncertainty escalation.
External delivery transport and side-effect fencing remain integrations.

Continue with [local and Kubernetes deployment](20-local-and-kubernetes.md).
