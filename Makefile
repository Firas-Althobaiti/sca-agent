PY ?= python
UV ?= uv

.PHONY: install lint type test cov demo eval seed docs docs-build up down pilot-check

install:
	$(UV) venv .venv
	$(UV) pip install -e ".[dev]"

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
	$(PY) -m sca.cli demo

eval:
	$(PY) -m sca.eval

seed:
	$(PY) scripts/seed_fixtures.py

docs:
	@echo "Normative docs: docs/blueprint.md, docs/adr/ (open in your editor)"

docs-build:
	$(PY) -m mkdocs build   # mkdocs is added with the docs phase

up:
	docker compose up -d    # compose file lands with the live-backend phase

down:
	docker compose down

# Smoke check that works from Phase 0 onward:
pilot-check:
	$(PY) -c "import sca; from sca.schemas.state import SCAState; print('sca-agent', sca.__version__, '- SCAState OK:', sorted(SCAState.__annotations__))"
