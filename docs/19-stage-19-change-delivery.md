# Stage 19: bounded change delivery

[Back to README](../README.md)

Session 19 adds a durable delivery ledger for the forward Git workflow and
independently reviewed Git revert requests created in Stage 16. Claims serialize
local handoff ownership; worker receipts distinguish accepted delivery, a confirmed
non-start, and an unknown outcome. An expired lease cannot establish that a worker
never acted, so it requires human review rather than another automatic attempt.

The reference still executes no external tools, PR creation, merge, or cluster
changes. A handoff acknowledgment is separate from GitOps convergence and SLO
verification. No delivery result changes the remediation's phase or releases its
per-target lock.

## Run the local examples

```bash
make delivery-retry PYTHON=.venv/bin/python
make delivery-uncertain PYTHON=.venv/bin/python
```

The retry example uses `DELIVERY_STATE` for SQLite persistence. A worker claims
the queued workflow at `12:00:11Z`, reports that nothing started at `12:00:12Z`,
and relinquishes that attempt. After the two-second backoff, a second worker
claims attempt 2 and acknowledges the handoff. Output shows `Acknowledged`,
attempt 2, no delivery alerts, and a proposal still in `Executing`. Independent
GitOps and SLO receipts are still required to establish recovery.

The uncertainty example uses a separate in-memory store. A five-second lease
expires exactly at `12:00:16Z` without a worker receipt. The ledger records
`Uncertain`, attempt 1, and one durable human escalation request. A later claim
cannot obtain attempt 2. Neither lease expiry nor escalation releases target
ownership or authorizes a reversal.

Both examples use the prior synthetic November 2 review clock and bootstrap the
Stage 18 watchdog before registering and reviewing the seed scenario. Both exit
zero when valid receipts are processed; inspect the ledger and alerts for the
outcome. `execution_authorized` remains false. Use a fresh state path for a new
scenario. Exact configuration and receipt replays survive process restart;
replaying a different earlier timeline into a later store cannot rewind clocks.

## Independent policy and typed receipts

`store.delivery.configure(config)` requires a separately owned reviewer policy
and an enabled Stage 18 watchdog. Configuration includes `id`, `principal`, `at`,
and these immutable bounds:

| Bound | Supported range | Example |
| --- | --- | --- |
| `maxAttempts` | 1 through 5, including the first claim | 2 |
| `leaseSeconds` | 1 through 60 | 5 |
| `retryDelaySeconds` | 1 through 300 | 2 |

Identical policy replay does nothing. A worker cannot create, replace, relax, or
disable its own policy. Policy migration is outside this stage. Delivery remains
unused until configured; earlier-stage controller replays retain their behavior.

`store.delivery.apply(frame)` consumes exactly `id`, `principal`, `at`, `event`,
`workId`, and `payload`. The event role and payload are:

| Event | Producer role | Payload |
| --- | --- | --- |
| `claim` | GitOps worker | `holder`: worker instance identifier |
| `report` | GitOps worker | Exact `holder`, positive integer `attempt`, and typed `outcome` |
| `tick` | Controller scheduler | Empty object |

Worker roles remain separate from the investigator, policy reviewer, and verifier.
Principal and holder strings in fixtures model trusted adapter metadata; they do
not authenticate a transport or distinguish real worker identities by themselves.

Claims recheck current action eligibility inside the same `BEGIN IMMEDIATE`
transaction that acquires the delivery lease. The check includes the active
operation ID, resource phase, authorization expiry, lifecycle deadline, safety
epoch, and current watchdog health. Read-only collector requests and unknown work
IDs cannot use this delivery profile. Simultaneous connections can obtain only
one claim for the same work; competing claims do not consume another attempt.

A lease ends at the earliest of the configured duration, action authorization
expiry, one-hour proposal deadline, and the current heartbeat's absolute deadline.
It cannot renew itself, borrow time from a later heartbeat, or be claimed with an
empty remaining window. Attempt tokens increase only when a new claim succeeds.
Reports must bind the exact current worker instance and attempt.

## Outcomes, retries, and uncertainty

| Worker outcome | Result |
| --- | --- |
| `accepted` within the lease | Record `Acknowledged`; do not redeliver automatically |
| `not_started` within the lease | Wait for backoff, then recheck eligibility and attempt budget |
| `unknown` | Record `Uncertain` and request human review |
| No receipt before lease expiry | Record `Uncertain` when inspected, ticked, or claimed again |
| `not_started` on the last allowed attempt | Record `Exhausted` and request human review |

A `not_started` attestation must mean the worker durably abandoned the attempt
and cannot later perform its side effect. An ordinary timeout or transient error
cannot establish that. External workers must enforce abandonment and idempotency
using the stable work ID across attempts. The local attempt token rejects stale
receipts; it is not a distributed execution fence or an execution credential.

Once a lease has expired, a late receipt can record its reported outcome but
cannot clear `Uncertain` or enable another attempt. `Uncertain`, `Exhausted`, and
`Acknowledged` are terminal for automatic delivery. There is no automatic lease
reclamation or human unlock API. Independent service recovery can still be
verified through the existing controller lifecycle without rewriting delivery
history. Human resolution of remaining handoff uncertainty stays external.

The durable `alerts()` list contains deduplicated escalation requests for uncertain
or exhausted work. It sends no notifications itself. The per-target controller
lock stays in place pending independently established recovery or external human
resolution. Other targets are not globally paused by an individual delivery issue.

Receipt IDs bind exact content. Duplicate claims return their original historical
receipt, including its original lease deadline; that receipt cannot establish
current ownership or renew a lease. New events must use a current trusted clock.
`snapshot(now)` checks current health and lease expiry before returning the ledger.
Use current state, safety epoch, and lease deadlines at the worker boundary.

`pending_work()` remains an audit history; `change_work(now)` remains a policy
eligibility view. Neither view acquires ownership or consumes the attempt budget.
Adapters using this delivery profile must use `delivery.apply` to claim and record
handoffs. A returned claim still has `executionAuthorized: false`; real workers
must independently authorize and recheck current safety, identity, Git revision,
target preconditions, and revocation immediately before external effects.

## Verification and remaining integrations

Tests drive the actual controller, watchdog, and SQLite store through competing
connections, retry backoff, crash/restart, lost and late receipts, exhaustion,
holder/attempt substitution, duplicate delivery, clock rollback, immutable policy,
authorization and heartbeat deadlines, convergence before claim, stop/resume
between attempts, and independently reviewed rollback handoffs. CLI examples are
also replayed across process restarts. Container CI includes the retry example;
Docker was not run locally.

This stage provides a local delivery protocol, not exactly-once external effects.
Transport, authenticated worker identities, side-effect fencing, durable external
idempotency, continuous scheduling, paging, and human uncertainty resolution
remain integration work. No timers run without adapter calls or scheduler ticks.

Continue with [local and Kubernetes deployment](20-local-and-kubernetes.md).
