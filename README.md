# AI Incident Triage Copilot

A Python reference project for reviewing AI-proposed incident remediation,
verifying recovery, explaining drift, and grounding recommendations in platform
knowledge. It also reviews multi-hypothesis investigations before a remediation
enters policy review, replays event-driven investigations with durable state, and
screens GitOps changes against operational evidence.

**The model proposes; deterministic policy decides what can proceed.** The copilot
runs as a local CLI, Docker container, or Kubernetes Job. It reads JSON snapshots
and produces review artifacts; model calls, live telemetry collection, human
approval, and production changes remain external integrations.

## What it does

- Normalizes incident context and ranks relevant evidence.
- Validates rollback, scaling, and configuration proposals against safety rules.
- Compares the full proposed plan and raises approval tiers as error budgets shrink.
- Verifies user-facing signals, side effects, and recovery controls after a change.
- Classifies drift using controller, audit, incident, metric, and resource-semantic evidence.
- Retrieves cited organizational facts using access, authority, freshness, and scope controls.
- Reviews bounded tool traces and binds infrastructure proposals to evidence and complete plans.
- Tests competing incident hypotheses against causal evidence and explicit falsification.
- Evaluates recorded agent decisions for safety, accuracy, calibration, cost, and regressions.
- Reviews shadow and canary promotion, with autonomy limited to approved capabilities.
- Orchestrates correlated incident events with bounded evidence collection, retries, and escalation.
- Flags GitOps capacity and access risks using fresh telemetry, topology, and cited model assessments.
- Traces scoped platform dependencies with provenance and graph-guided knowledge retrieval.
- Screens change capacity, controller limits, transition risk, and potential failure propagation.
- Reviews six autonomy levels using action risk, scoped approvals, and predeclared verification.
- Reconciles Kubernetes-shaped reliability resources with durable status and deduplicated GitOps work.
- Pauses automation durably on reported failures and fences earlier change requests after recovery.
- Detects missing health heartbeats at scheduler, reconciliation, and change-work boundaries.
- Records exclusive change handoffs, bounds confirmed non-start retries, and escalates uncertainty.

## Quick start

Clone the repository, then choose Python or Docker. The synthetic examples need
no API key or cloud credentials.

```bash
git clone https://github.com/Vidon212/AI-incident-co-pilot.git
cd AI-incident-co-pilot
```

### Python

Requires **Python 3.11+** and Make. If `python3` is older, specify your interpreter
with `make install PYTHON=python3.13`.

```bash
make install
make triage PYTHON=.venv/bin/python
make verify PYTHON=.venv/bin/python
make drift PYTHON=.venv/bin/python
make rag PYTHON=.venv/bin/python
make agent PYTHON=.venv/bin/python
make investigate PYTHON=.venv/bin/python
make evaluate PYTHON=.venv/bin/python
make rollout PYTHON=.venv/bin/python
make capability PYTHON=.venv/bin/python
make events PYTHON=.venv/bin/python
make risk PYTHON=.venv/bin/python
make graph PYTHON=.venv/bin/python
make graph-rag PYTHON=.venv/bin/python
make impact PYTHON=.venv/bin/python
make impact-feedback PYTHON=.venv/bin/python
make autonomy PYTHON=.venv/bin/python
make autonomy-database PYTHON=.venv/bin/python
make controller PYTHON=.venv/bin/python
make controller-rollback PYTHON=.venv/bin/python
make safety-stop PYTHON=.venv/bin/python
make safety-resume PYTHON=.venv/bin/python
make watchdog-timeout PYTHON=.venv/bin/python
make watchdog-recovery PYTHON=.venv/bin/python
make delivery-retry PYTHON=.venv/bin/python
make delivery-uncertain PYTHON=.venv/bin/python
```

`requirements.txt` installs the local package; runtime code uses only the Python
standard library. Installation needs access to download build dependencies.

### Docker

With Docker running and Make installed:

```bash
make docker-build
make docker-run
make docker-verify
```

The Python path produces `requires_human_approval` for triage, `SUCCESS` for
verification, `BACKPORT_TO_GIT` for emergency drift, a `grounded` context packet
for the RAG example, and `requires_human_approval` for the agent proposal. Docker
targets run triage and verification. The investigation example returns
`ready_for_remediation_review`. These are synthetic results, not authorization
to execute a remediation. Evaluation returns `pass`; rollout and capability examples
emit eligibility artifacts for external approval and deployment systems. Each command
prints JSON and exits; there is no web server. The event example reaches `resolved`
using synthetic approval, controller, and SLO attestations; its SQLite inbox and
outbox survive reruns. The risk example returns `requires_human_review`; Stage 12
also includes a blocked change set. See the stage guides for live adapter boundaries.

The graph example traces Terraform ownership through Cloud SQL to inventory and
checkout services, with owners, SLOs, and historical incidents. `graph-rag` adds
cited knowledge for those services using the Stage 6 retrieval policy. Graph paths
show potential dependencies within the supplied snapshot; they do not prove causality.

The impact example returns `requires_human_review` with a score of 70/100: growth
leaves little database connection headroom and deployment requires a restart.
Separate fixtures block CPU and connection deficits, and distinguish an HPA ceiling
from an initial replica count. Scores are reproducible policy weights, not incident
probabilities. `impact-feedback` compares synthetic post-change measurements.

The autonomy example reaches Level 5 (`EXECUTE_AND_VERIFY`) eligibility by reusing
the scoped Stage 10 HPA preapproval and rollout checks. The database example stays
at Level 3 (`PREPARE_CHANGE`). These artifacts grant no execution credentials;
confidence and incident urgency cannot bypass action-risk or approval gates.

The controller example reaches `Succeeded` only after independent GitOps and SLO
receipts. Its SQLite status and outbox survive reruns. The rollback example reaches
`RolledBack` after a separate reversal review and verification. Stage 16 includes
CRD/RBAC reference manifests; the CLI is a local reconciliation core, not a live
Kubernetes operator.

The safety replay stops automation on a reported model outage, then requires a
separate recovery review. Earlier queued change work stays fenced after resume;
uncertain in-flight work retains its target lock for independent resolution.

The watchdog replay opts into a heartbeat deadline, pauses when reports stop,
and requires independent recovery review. Configuration and timeout state survive
restart; the local core relies on adapter ticks and current receive clocks.

The delivery examples record an acknowledged handoff after a confirmed non-start
retry, or escalate a lost acknowledgment without retrying. Delivery claims and
receipts survive restart; acceptance still requires independent execution and
recovery evidence before the controller can report success.

## Documentation

| Guide | Details |
| --- | --- |
| [Architecture and safety](docs/00-architecture-and-safety.md) | Capabilities and trust boundaries |
| [Stage 1: triage](docs/01-stage-1-triage.md) | Structured diagnosis and rollback policy |
| [Stage 2: context](docs/02-stage-2-context.md) | Evidence normalization and ranking |
| [Stage 3: remediation](docs/03-stage-3-remediation.md) | Intent contracts, safety checks, and plan review |
| [Stage 4: verification](docs/04-stage-4-verification.md) | SLO contracts, recovery controls, and error budgets |
| [Stage 5: drift intelligence](docs/05-stage-5-drift-intelligence.md) | Provenance-aware classification and reconciliation policy |
| [Stage 6: RAG platform copilot](docs/06-stage-6-rag-platform-copilot.md) | Authority-aware retrieval, citations, conflicts, and injection boundaries |
| [Stage 7: tool-using agents](docs/07-stage-7-tool-using-agents.md) | Typed platform tools, bounded investigation, authorization, and plan binding |
| [Stage 8: multi-hypothesis investigation](docs/08-stage-8-multi-hypothesis-investigation.md) | Competing hypotheses, falsification, causal evidence, and stopping rules |
| [Stage 9: agent observability and evaluation](docs/09-stage-9-agent-observability-and-evaluation.md) | Decision traces, scenario metrics, calibration, and promotion gates |
| [Stage 10: staged rollout and bounded autonomy](docs/10-stage-10-staged-rollout-and-bounded-autonomy.md) | Replay safety gates, shadow, canary feedback, and scoped preapproval |
| [Stage 11: event-driven investigator](docs/11-stage-11-event-driven-investigator.md) | Durable events, progressive evidence, retries, escalation, and GCP transport reference |
| [Stage 12: GitOps PR risk reviewer](docs/12-stage-12-gitops-pr-risk-reviewer.md) | Operational invariants, blast radius, evidence-bound assessments, and merge review |
| [Stage 13: reliability knowledge graph](docs/13-stage-13-reliability-knowledge-graph.md) | Typed topology, provenance, bounded impact/dependency queries, and graph-guided RAG |
| [Stage 14: change-impact simulator](docs/14-stage-14-change-impact-simulator.md) | Capacity models, controller awareness, transition risk, deterministic scoring, and outcome feedback |
| [Stage 15: autonomy decision engine](docs/15-stage-15-autonomy-decision-engine.md) | Six-level eligibility, urgency, risk vetoes, scoped approvals, and verification transactions |
| [Stage 16: Kubernetes reliability controller](docs/16-stage-16-kubernetes-reliability-controller.md) | CRDs, durable reconciliation, role-bound receipts, stable work IDs, and recovery states |
| [Stage 17: automation-failure safety](docs/17-stage-17-automation-failure-safety.md) | Durable stops, independent recovery, fenced work, and fault-injection tests |
| [Stage 18: health heartbeat watchdog](docs/18-stage-18-health-watchdog.md) | Missing-report deadlines, durable clocks, and independent recovery |
| [Stage 19: bounded change delivery](docs/19-stage-19-change-delivery.md) | Exclusive handoffs, bounded non-start retries, and uncertainty escalation |
| [Local and Kubernetes deployment](docs/20-local-and-kubernetes.md) | Custom inputs, kind, registry images, Jobs, logs, and reruns |

Kubernetes runs the CLI as a batch Job using [`deploy/k8s`](deploy/k8s).
Follow the deployment guide to load or publish the image and select your cluster.

## Development

```bash
make help
make test PYTHON=.venv/bin/python
```

Explore the [source](src/incident_copilot), [examples](examples), and [tests](tests).

## License

Copyright 2026 Vinod Loganathan Ramesh Kumar.
Licensed under the [Apache License 2.0](LICENSE).
