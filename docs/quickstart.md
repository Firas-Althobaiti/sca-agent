# Quickstart

```bash
python -m pip install -e ".[dev]"

make test    # pytest (unit + integration; Postgres test skips without DATABASE_URL)
make demo    # offline end-to-end demo — mock backend, no API keys, no Postgres
make eval    # score the agent against the four gold datasets (python -m sca.eval)
make seed    # report the static fixture location (fixtures are hand-curated)
```

Quality gates (all must be green before committing):

```bash
python -m ruff check .
python -m black --check .
python -m mypy sca --strict
```

Docs site: `python -m pip install -e ".[docs]"` then `python -m mkdocs build --strict`.
