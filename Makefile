.DEFAULT_GOAL := help
PYTHON ?= python3
VENV ?= .venv
VENV_PYTHON := $(VENV)/bin/python
IMAGE ?= ai-incident-copilot:local
K8S_DIR ?= deploy/k8s
KUBE_CONTEXT ?=
EVENTS_STATE ?= /tmp/incident-copilot-session11.sqlite3
CONTROLLER_STATE ?= /tmp/incident-copilot-session16.sqlite3
SAFETY_STATE ?= /tmp/incident-copilot-session17.sqlite3
WATCHDOG_STATE ?= /tmp/incident-copilot-session18.sqlite3
DELIVERY_STATE ?= /tmp/incident-copilot-session19.sqlite3

.PHONY: help install test triage context remediation verify drift rag agent investigate evaluate rollout capability events risk graph graph-rag impact impact-feedback autonomy autonomy-database controller controller-rollback controller-render safety-stop safety-resume watchdog-timeout watchdog-recovery delivery-retry delivery-uncertain docker-build docker-run docker-verify k8s-render k8s-deploy

help:
	@echo "install        Create a virtual environment and install requirements.txt"
	@echo "test           Run unit tests (Python 3.11+)"
	@echo "triage         Evaluate the checkout rollback proposal"
	@echo "context        Normalize incident evidence"
	@echo "remediation    Review the synthetic HPA plan"
	@echo "verify         Verify the synthetic checkout rollback"
	@echo "drift          Review the synthetic emergency drift record"
	@echo "rag            Retrieve grounded platform knowledge for checkout-api"
	@echo "agent          Review the synthetic pricing investigation trace"
	@echo "investigate    Review the multi-hypothesis checkout investigation"
	@echo "evaluate       Compare recorded agent versions against known incidents"
	@echo "rollout        Review promotion to a bounded autonomous canary"
	@echo "capability     Review the preapproved payments HPA capability"
	@echo "events         Replay the event-driven checkout investigation into SQLite"
	@echo "risk           Review the synthetic GitOps change set against operational evidence"
	@echo "graph          Trace database infrastructure impact through the reliability graph"
	@echo "graph-rag      Retrieve policy-filtered knowledge for graph-selected services"
	@echo "impact         Screen growth-adjusted database capacity and restart risk"
	@echo "impact-feedback Compare that prediction with synthetic post-change observations"
	@echo "autonomy       Review the scoped HPA execution-and-verification eligibility"
	@echo "autonomy-database Review preparation-only eligibility for a database change"
	@echo "controller     Replay durable reliability-controller reconciliation"
	@echo "controller-rollback Replay independent rollback review and verification"
	@echo "controller-render Render reference CRDs and status-only RBAC offline"
	@echo "safety-stop    Replay an outage and durably hold pending change work"
	@echo "safety-resume  Independently resume; old change work stays fenced"
	@echo "watchdog-timeout Detect missing health heartbeats and durably pause automation"
	@echo "watchdog-recovery Replay restored health and independent recovery review"
	@echo "delivery-retry Replay a confirmed non-start, bounded retry, and handoff acknowledgment"
	@echo "delivery-uncertain Escalate an expired handoff lease without retrying"
	@echo "docker-build   Build IMAGE (default: ai-incident-copilot:local)"
	@echo "docker-run     Run triage in the container"
	@echo "docker-verify  Run verification in the container"
	@echo "k8s-render     Render Kubernetes manifests without contacting a cluster"
	@echo "k8s-deploy     Apply manifests; requires explicit KUBE_CONTEXT"

install:
	$(PYTHON) -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11+ is required"'
	$(PYTHON) -m venv $(VENV)
	$(VENV_PYTHON) -m pip install -r requirements.txt

test:
	PYTHONPATH=src $(PYTHON) -m unittest discover -s tests -v

triage:
	PYTHONPATH=src $(PYTHON) -m incident_copilot --context examples/checkout_503_context.json --diagnosis examples/checkout_503_diagnosis.json

context:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.context_cli --input examples/checkout_incident_evidence.json

remediation:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.remediation_cli --intent examples/remediation/hpa_intent.json --context examples/remediation/reviewed_hpa_context.json --plan examples/remediation/hpa_plan.json

verify:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.verification_cli --intent examples/verification/checkout_rollback_intent.json --observations examples/verification/checkout_rollback_observations.json

drift:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.drift_cli --record examples/drift/c-emergency-record.json --assessment examples/drift/c-emergency-assessment.json

rag:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.rag_cli --query examples/rag/checkout-memory-query.json --documents examples/rag/checkout-memory-documents.json

agent:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.agent_cli --context examples/agent/pricing-incident-context.json --run examples/agent/pricing-investigation-run.json --plan examples/agent/pricing-terraform-plan.json

investigate:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.investigation_cli --context examples/investigation/checkout-incident-context.json --run examples/investigation/checkout-investigation-run.json

evaluate:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.evaluation_cli --dataset examples/evaluation/incidents.json --candidate examples/evaluation/candidate.json --baseline examples/evaluation/baseline.json --policy examples/evaluation/promotion-policy.json

rollout:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.rollout_cli promotion --context examples/rollout/context.json --request examples/rollout/autonomy-request.json --replay examples/rollout/replay.json

capability:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.rollout_cli capability --platform examples/rollout/capability-platform.json --intent examples/rollout/hpa-intent.json --plan examples/rollout/hpa-plan.json --replay examples/rollout/replay.json

events:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.events_cli --context examples/events/context.json --deliveries examples/events/checkout-deliveries.json --state "$(EVENTS_STATE)"

risk:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.pr_risk_cli --changes examples/pr-risk/review-changes.json --context examples/pr-risk/review-context.json

graph:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.graph_cli --graph examples/graph/platform.json --query examples/graph/database-impact.json

graph-rag:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.graph_cli --graph examples/graph/platform.json --query examples/graph/database-impact.json --documents examples/graph/documents.json --question "What depends on this database?"

impact:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.impact_cli --change examples/impact/headroom-change.json --context examples/impact/headroom-context.json --graph examples/impact/platform.json

impact-feedback:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.impact_cli --change examples/impact/headroom-change.json --context examples/impact/headroom-context.json --graph examples/impact/platform.json --outcome examples/impact/headroom-outcome.json

autonomy:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.autonomy_cli --proposal examples/autonomy/hpa-proposal.json --context examples/autonomy/hpa-context.json --capability-platform examples/rollout/capability-platform.json --replay examples/rollout/replay.json

autonomy-database:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.autonomy_cli --proposal examples/autonomy/database-proposal.json --context examples/autonomy/database-context.json --impact-bundle examples/autonomy/database-impact-bundle.json

controller:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.controller_cli --platform examples/controller/platform.json --review-context examples/autonomy/hpa-context.json --capability-platform examples/rollout/capability-platform.json --replay examples/rollout/replay.json --scenario examples/controller/success-scenario.json --state "$(CONTROLLER_STATE)"

controller-rollback:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.controller_cli --platform examples/controller/platform.json --review-context examples/autonomy/hpa-context.json --capability-platform examples/rollout/capability-platform.json --replay examples/rollout/replay.json --scenario examples/controller/rollback-scenario.json --state :memory:

controller-render:
	kubectl kustomize deploy/reliability

safety-stop:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.controller_cli --platform examples/controller/platform.json --review-context examples/autonomy/hpa-context.json --capability-platform examples/rollout/capability-platform.json --replay examples/rollout/replay.json --scenario examples/automation-safety/interrupted-scenario.json --safety-controls examples/automation-safety/stop-controls.json --state "$(SAFETY_STATE)"

safety-resume:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.controller_cli --platform examples/controller/platform.json --review-context examples/autonomy/hpa-context.json --capability-platform examples/rollout/capability-platform.json --replay examples/rollout/replay.json --scenario examples/automation-safety/interrupted-scenario.json --safety-controls examples/automation-safety/resume-controls.json --state "$(SAFETY_STATE)"

watchdog-timeout:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.watchdog_cli --platform examples/controller/platform.json --scenario examples/watchdog/timeout-scenario.json --state "$(WATCHDOG_STATE)"

watchdog-recovery:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.watchdog_cli --platform examples/controller/platform.json --scenario examples/watchdog/recovery-scenario.json --state "$(WATCHDOG_STATE)"

delivery-retry:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.delivery_cli --platform examples/controller/platform.json --seed examples/automation-safety/interrupted-scenario.json --scenario examples/delivery/retry-scenario.json --review-context examples/autonomy/hpa-context.json --capability-platform examples/rollout/capability-platform.json --replay examples/rollout/replay.json --state "$(DELIVERY_STATE)"

delivery-uncertain:
	PYTHONPATH=src $(PYTHON) -m incident_copilot.delivery_cli --platform examples/controller/platform.json --seed examples/automation-safety/interrupted-scenario.json --scenario examples/delivery/uncertain-scenario.json --review-context examples/autonomy/hpa-context.json --capability-platform examples/rollout/capability-platform.json --replay examples/rollout/replay.json --state :memory:

docker-build:
	docker build -t $(IMAGE) .

docker-run:
	docker run --rm --read-only --network none --cap-drop ALL --security-opt no-new-privileges $(IMAGE)

docker-verify:
	docker run --rm --read-only --network none --cap-drop ALL --security-opt no-new-privileges $(IMAGE) incident_copilot.verification_cli --intent examples/verification/checkout_rollback_intent.json --observations examples/verification/checkout_rollback_observations.json

k8s-render:
	kubectl kustomize $(K8S_DIR)

k8s-deploy:
	@test -n "$(KUBE_CONTEXT)" || { echo "Set KUBE_CONTEXT explicitly, e.g. make k8s-deploy KUBE_CONTEXT=kind-copilot" >&2; exit 2; }
	kubectl --context "$(KUBE_CONTEXT)" apply -k $(K8S_DIR)
