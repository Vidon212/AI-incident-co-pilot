# Architecture and safety

[Back to README](../README.md)

The project is a local reference implementation for reviewing AI-proposed incident
remediation. It consumes structured JSON; it does not call an LLM, query live
observability systems, or execute production changes.

```mermaid
flowchart TD
    Evidence[Trusted collector snapshots] --> Context[Normalize and rank context]
    Context -. external model integration .-> Intent[Diagnosis or remediation intent]
    Intent --> Policy[Deterministic validation and policy]
    Plan[Trusted normalized Git/IaC plan] --> Policy
    Policy --> Review[Local review artifact]
    Review -. external .-> Approval[Human approval and GitOps execution]
    Approval -. collected observations .-> Verify[Deterministic SLO verification]
    Verify --> Result[Success / Failed / Inconclusive]
    Desired[Git / Terraform / Crossplane] --> Drift[Deterministic drift detection]
    Observed[Kubernetes / cloud APIs] --> Drift
    Provenance[Audit logs / incidents / metrics] --> DriftPolicy[Drift policy]
    Drift --> DriftPolicy
    DriftPolicy --> DriftReview[Ignore / investigate / reviewed Git change]
    Knowledge[Standards / runbooks / ADRs / implementations] --> Retrieval[Authorized retrieval]
    Retrieval --> Grounding[Cited reviewed facts]
    Grounding -. external model integration .-> Intent
    Context --> Agent[Bounded agent trace]
    Grounding --> Agent
    Tools[Purpose-built platform tools] --> Agent
    Agent --> Hypothesis[Evidence-bound hypothesis]
    Hypothesis --> AgentPolicy[Tool and proposal policy]
    Plan --> AgentPolicy
    AgentPolicy --> Review
    Context --> Investigation[Multi-hypothesis investigation]
    Tools --> Investigation
    Investigation --> Falsification[Confidence updates and falsification]
    Falsification --> Stop[Deterministic stopping policy]
    Stop --> Review
    Agent --> Traces[Structured decision traces]
    Investigation --> Traces
    Verify --> Outcomes[Collected incident outcomes]
    Traces --> Evaluation[Offline evaluation and regression gates]
    Outcomes --> Evaluation
    Truth[Reviewed historical incidents and baseline runs] --> Evaluation
    Evaluation --> Promotion[Pass / block candidate promotion review]
    Promotion --> Shadow[Shadow observations]
    Shadow --> Canary[Recommend-only canary and engineer feedback]
    Canary --> Prepare[Reviewed Git change preparation]
    Prepare --> Limited[Scoped autonomous canary eligibility]
    Grant[Independent capability preapproval] --> Limited
    Limited --> Production[Production eligibility at the same capability scope]
    Production -. external execution .-> Verify
    Alert[Normalized incident event] --> Inbox[Durable inbox and incident state]
    Inbox --> Outbox[Transactional outbox]
    Outbox -. external collectors and investigator .-> Evidence
    Outbox -. independent policy and approval .-> Approval
    Verify -. correlated attestation .-> Inbox
    Inbox --> Escalation[Bounded retries and independent notification requests]
    Candidate[Normalized GitOps candidate snapshots] --> PRDiff[Compute exact supported field changes]
    PRDiff --> Risk[Operational invariants and topology deltas]
    Facts[Fresh telemetry and trusted ownership catalog] --> Risk
    Risk --> PRReview[Block / investigate / human review]
    ModelRisk[Optional bound model assessment] --> PRReview
    Topology[Normalized platform topology assertions] --> Graph[Scoped reliability graph traversal]
    Graph --> Neighborhood[Bounded paths and provenance]
    Neighborhood --> Retrieval
    Neighborhood -. external integration .-> Risk
    Neighborhood --> Impact[Capacity and transition screens]
    ChangeModel[Normalized candidate and fresh telemetry] --> Impact
    Impact --> ChangeReview[Deterministic score and hypothetical failure paths]
    ChangeReview --> Feedback[Independent post-change comparison]
    ChangeReview --> Autonomy[ActionRisk and autonomy ladder]
    Grant --> Autonomy
    Autonomy --> Transaction[Bound verification and recovery contract]
    InvestigationCR[Investigation CR snapshot] --> Reconciler[Durable reconciliation core]
    ProposalCR[RemediationProposal and RemediationPolicy] --> Reconciler
    Transaction --> Reconciler
    Reconciler --> Work[Stable work requests and controller-owned status]
    Receipts[Independent collector / reviewer / GitOps / verifier receipts] --> Reconciler
```

## Implemented capabilities

| Stage | Capability | Guide |
| --- | --- | --- |
| 1 | Structured diagnosis validation and rollback policy | [Triage](01-stage-1-triage.md) |
| 2 | Read-only context normalization and evidence ranking | [Context](02-stage-2-context.md) |
| 3 | Remediation intents, risk checks, plan comparison, and review artifacts | [Remediation](03-stage-3-remediation.md) |
| 4 | Contract-based SLO verification and error-budget approval tiers | [Verification](04-stage-4-verification.md) |
| 5 | Provenance-aware configuration and infrastructure drift intelligence | [Drift intelligence](05-stage-5-drift-intelligence.md) |
| 6 | Authority-aware retrieval with citations and contradiction detection | [RAG platform copilot](06-stage-6-rag-platform-copilot.md) |
| 7 | Typed, bounded tool traces with authorization and intent-to-plan validation | [Tool-using agents](07-stage-7-tool-using-agents.md) |
| 8 | Competing hypotheses, causal evidence, falsification, and stopping rules | [Multi-hypothesis investigation](08-stage-8-multi-hypothesis-investigation.md) |
| 9 | Structured decision traces, segmented metrics, calibration, and regression gates | [Agent observability and evaluation](09-stage-9-agent-observability-and-evaluation.md) |
| 10 | Sequential rollout gates, shadow permissions, canary feedback, and bounded preapproval | [Staged rollout and bounded autonomy](10-stage-10-staged-rollout-and-bounded-autonomy.md) |
| 11 | Durable correlated events, progressive evidence, bounded retries, and escalation | [Event-driven investigator](11-stage-11-event-driven-investigator.md) |
| 12 | Operational GitOps risk checks, selector blast radius, and evidence-bound model commentary | [GitOps PR risk reviewer](12-stage-12-gitops-pr-risk-reviewer.md) |
| 13 | Typed topology, evidence filtering, bounded traversal, and graph-guided retrieval | [Reliability knowledge graph](13-stage-13-reliability-knowledge-graph.md) |
| 14 | Capacity models, controller awareness, transition risk, scoring, and outcome comparison | [Change-impact simulator](14-stage-14-change-impact-simulator.md) |
| 15 | Risk-aware autonomy levels, independent approvals, urgency, and verification transactions | [Autonomy decision engine](15-stage-15-autonomy-decision-engine.md) |
| 16 | Reliability CRDs, durable reconciliation, independent receipts, GitOps idempotence, and recovery states | [Kubernetes reliability controller](16-stage-16-kubernetes-reliability-controller.md) |

## Safety model

- Collector input is read-only and normalized before it reaches a reasoning layer.
- Diagnoses are schema-validated before policy evaluation.
- Confidence below `0.80` is routed to investigation.
- Rollbacks require human approval and result in a GitOps change proposal, never a direct production action.
- Actions outside the permitted policy default to no change.

The application has no Kubernetes credentials, `kubectl` integration, or production
mutation capability. All supported change proposals require human approval.
Stage 10 can review an independently preapproved HPA capability after all existing
remediation checks pass. Its result is eligibility for an external workflow, not a
change to the Stage 3 policy or an execution credential.
Verification never initiates a rollback.
Drift review never reconciles a live resource or edits desired state. It emits a
review artifact, and all proposed Git changes require external human approval.
Retrieval emits cited facts rather than executable instructions. Raw document text
remains untrusted, and grounded recommendations still pass through existing policy.
Agent review accepts only purpose-built tools with exact schemas. It rejects raw
shell and infrastructure primitives, enforces service and environment scope, binds
results to calls, and emits proposals rather than executing them.
Investigation review requires competing hypotheses, continuous confidence updates,
independent causal evidence, and a falsification test before a recommendation can
enter remediation review. Budget expiry produces an inconclusive result.

## Integration boundaries

Collectors must supply fresh, authenticated facts independently of model output.
The local CLIs cannot authenticate the provenance of files. An external approval
service must bind approval to the exact intent, context, plan, repository revision,
and verification contract, then submit changes through the owning controller.

Model invocation, live metrics queries, raw Terraform/Kubernetes plan adapters,
RBAC, authenticated approvals, PR creation, and controller execution are external
integration work. The architecture diagram shows where those systems would connect;
it does not imply those integrations are implemented.

Drift collectors must also authenticate audit actors, controller ownership,
incident linkage, and resource semantics. A model cannot declare its own evidence
trusted, mark a destructive reversal safe, or grant approval.

RAG metadata, access scopes, document review state, and extracted facts must be
provided by authenticated ingestion and identity systems. The local retriever can
validate their shape but cannot establish their provenance or authenticate a user.

The Stage 7 evaluator reviews a supplied trace; it does not invoke the tools. A real
platform tool API must authenticate the principal, enforce ownership and data-access
policy, redact secrets, cap queries and results, and produce immutable audit records.
PR creation, plan generation, approval binding, and controller execution remain
external. The full plan must be trusted and complete before policy can compare it
with the agent's single proposed change.

The Stage 8 evaluator also reviews a supplied trace rather than invoking tools. Its
confidence values are untrusted model output; deterministic checks independently
verify the narrow evidence pattern. Real collectors must authenticate every result,
and the resulting recommendation still passes remediation policy, plan comparison,
human approval, controller execution, and SLO verification.

Stage 9 compares externally recorded traces on an identical reviewed incident cohort.
It retains decision provenance and measures quality, safety, operational outcomes,
speed, cost, and calibration. Unsafe recommendations block promotion even if the
remediation policy blocked them. Scenario and critical-case regressions cannot be
offset by aggregate gains. A passing evaluation is an offline review artifact;
it does not deploy an agent or approve a remediation. Runtime instrumentation,
OpenTelemetry export, model replay, incident storage, and independent ground-truth
and outcome verification remain integration work.

Stage 10 recomputes offline evaluation, binds it to immutable release and replay
fingerprints, and checks all previous rollout stages against platform-owned scope,
incident-volume, safety, and engineer-feedback limits. Shadow output stays invisible
to engineers; shadow and recommendation stages cannot create PRs or affect production.
Autonomy is restricted to a named capability and an exact, independently approved
plan and SLO contract. Runtime authorization, actual agent deployment, PR creation,
merge, controller execution, verification-triggered revert, and immutable evidence
storage remain external. Collectors must authenticate stage state, incident IDs,
safety audits, feedback, and preapprovals independently of the model.

See the [trust and integration contract](03-stage-3-remediation.md#trust-and-integration-contract)
for plan completeness and approval requirements. Successful mitigation is separate
from root-cause resolution and from meeting the service's long-term SLO; see the
[memory example](04-stage-4-verification.md).

Stage 11 adds a local SQLite inbox/state/outbox transaction. It queues collector,
investigator, policy, execution, verification, evaluation, and notification work;
it does not perform those integrations. Fixture principal strings are test inputs,
not authenticated identities. Live adapters must bind provenance to isolated
producer channels or signed events and supply a trusted clock. Model confidence
and a falsification flag do not replace Stage 8 causal review or Stage 3 plan
policy. Only independent approval, controller, and verifier identities can attest
to the corresponding transitions. The GCP reference provisions transport only;
existing monitoring and paging must operate independently of every AI component.

Stage 12 reviews normalized resource updates against fresh operational evidence
and an authoritative controller catalog. It computes capacity and selector changes,
enforces known invariants, and preserves cited model commentary separately from
deterministic findings. Model prose cannot lower a risk finding, satisfy missing
checks, or authorize merge. Candidate, context, and assessment fingerprints bind
the report to its inputs. Rendering Helm/Kustomize, producing complete Terraform
plans and projections, authenticating evidence/check results, invoking a model,
posting GitHub reviews, branch protection, merge, and apply remain external.

Stage 13 queries a normalized topology snapshot with typed relationships, separate
configured/observed provenance, confidence, observation count, and freshness. Node
and edge scopes constrain traversal. Historical incident links are context, not
causal proof or traversal bridges. Bounded results report truncation; absence of a
path cannot establish safety. Graph-selected services can feed the existing Stage 6
retriever without bypassing its authority or access policy. Live ingestion, source
authentication, telemetry correlation, graph persistence, model reasoning, and
feeding graph-derived context into Stage 12 remain external integrations.

Stage 14 consumes one exact normalized capacity change, a graph snapshot, and a
bound platform context. It calculates CPU, connection, or serving-capacity screens;
separates steady-state from transition risk; and traces hypothetical first/second
order service effects using Stage 13 paths. HPA capacity remains conditional on
independently verified scaling prerequisites. Versioned scoring is deterministic;
rollback/canary credits and model commentary cannot cancel a capacity policy block.
Outcome comparison consumes independent evidence rather than observing deployments.
Complete plan generation, live collection, source authentication, scheduler and
performance simulation, model invocation, approval, and execution stay external.

Stage 15 reviews eligibility on a six-level autonomy ladder. Risk dimensions and
urgency are separate; high confidence or SLO burn cannot authorize destructive
actions. Execution-level eligibility requires the existing complete-plan Stage 3
review and an exact independent approval, or the scoped Stage 10 HPA catalog and
rollout/preapproval review. Database capacity risk is recomputed from Stage 14
source inputs. Every execution-level artifact includes predeclared verification
and recovery behavior. The local evaluator grants no credentials and performs no
PR, merge, apply, verification, or revert. Runtime authorization and execution
remain external, including authorization for any recovery action.

Stage 16 adds Kubernetes CRD reference manifests and a local SQLite reconciliation
core for Investigation, RemediationProposal, and RemediationPolicy. It persists
immutable specs, controller-owned status, revision conflicts, independent receipts,
and stable outbox requests. It never patches HPAs or executes Git work. Separate
receipts establish convergence and verified user recovery; rollback requires a new
independent safety/approval receipt and then verification. The reference RBAC can
write investigation/proposal status only. Kubernetes watch/status CAS, admission,
authentication, work dispatch, runtime preconditions, execution, revocation, and
distributed durable-state coordination remain integrations.

Stage 17 adds a durable stop latch with independent recovery review. Reported
dependency failures and operator stops pause new forward/reversal work. Safety
epochs invalidate earlier authorizations and queued work, while in-flight target
ownership and independent recovery receipts remain intact. The historical outbox
is not a dispatch queue; change-work selection filters current phase, epoch, and
expiry. Live dependency probes, heartbeat watchdogs, authenticated worker fencing,
independent monitoring/paging, and resolution of uncertain external effects remain
integrations. Clearing a stop cannot establish that a prior operation did not run.

Stage 18 adds an independently configured, immutable heartbeat deadline. Missing
health reports trip the durable Stage 17 latch at scheduler ticks and controller,
health-control, and change-selection boundaries. Detection commits before rejected
operations so their rollback cannot erase the stop. Observed health time, safety
epochs, and a durable receive-clock watermark prevent replay from renewing health
or releasing earlier queued work. Independent recovery receipts remain necessary.
Live probing, scheduling, trusted clocks, and worker fencing remain integrations.

Stage 19 adds an optional delivery ledger for forward Git workflows and reviewed
reverts. Local claims atomically recheck safety and eligibility; independent worker
receipts bind the holder and attempt. Only a timely confirmed non-start permits
bounded redelivery. Lease expiry and unknown outcomes create durable human review
requests and preserve target ownership. Delivery acknowledgment cannot establish
execution or SLO recovery. Authentication, transport, external idempotency, paging,
and distributed side-effect fencing remain integrations.
