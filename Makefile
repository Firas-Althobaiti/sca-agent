PY ?= python
UV ?= uv

.PHONY: install lint type test cov demo eval seed docs docs-build up down pilot-check docker-build

install:
	$(UV) sync --all-extras
	@echo ""
	@echo "Dependencies installed into .venv."
	@echo "Activate with:"
	@echo "  Windows:  .venv\\Scripts\\Activate.ps1"
	@echo "  Unix:     source .venv/bin/activate"

lint:
	$(PY) -m ruff check .
	$(PY) -m black --check .

type:
	$(PY) -m mypy sca --strict

test:
	$(PY) -m pytest -q

cov:
	$(PY) -m pytest -q --cov=sca --cov-report=term-missing

# The targets below activate as their phases land (see HANDOFF.md):
demo:
	$(PY) scripts/demo.py

eval:
	$(PY) -m sca.eval

seed:
	$(PY) scripts/seed_fixtures.py

docs:
	@echo "Normative docs: docs/blueprint.md, docs/adr/ (open in your editor)"

docs-build:
	$(PY) -m mkdocs build

# --- Deployment / pilot (Phase 5) ---
# Prerequisites for pilot-check:
#   helm:        https://helm.sh/docs/intro/install/
#   kubeconform: go install github.com/yannh/kubeconform/cmd/kubeconform@latest
#                or download a binary from
#                https://github.com/yannh/kubeconform/releases
#   docker:      Docker Desktop / docker engine for docker-build / up / down

pilot-check:
	$(PY) -m pytest tests/integration/test_graceful_shutdown.py -q
	helm lint k8s/helm/sca-agent/
	helm template k8s/helm/sca-agent | kubeconform -strict

docker-build:
	docker build -f docker/Dockerfile -t sca-agent:dev .

up:
	docker compose up -d

down:
	docker compose down -v
