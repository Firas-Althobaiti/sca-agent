# Gold datasets — curation rules

Four gold datasets ship under this directory (JSONL files land with the eval
phase; this README is the binding curation contract, blueprint §9):

| Dataset | File | Purpose | Gate |
|---|---|---|---|
| routing | `routing.jsonl` | Supervisor routing decisions per scenario | C-1: rerun routing + trace suites on any `guardrails/rules.py` change |
| hitl | `hitl.jsonl` | Human approve / reject / modify decisions, incl. idempotency cases | HITL Test C (idempotency) is a hard gate |
| sanctions | `sanctions.jsonl` | Entity screening verdicts: `block` / `clear` / `review` | Any miss on a `block` case fails the suite |
| stockout | `stockout.jsonl` | Inventory scenarios → expected risk score + proposed action set | Proposals must match exactly (SI-1: proposals only, never execution) |

## Curation rules

1. **Format**: one JSON object per line (JSONL), UTF-8, LF endings, sorted by
   `scenario_id`. No trailing whitespace; one blank line max at EOF.
2. **Schema**: every record carries `scenario_id`, `input` (state snapshot),
   `expected` (routing target / decision / verdict / risk+actions), `rationale`,
   `source` (which system/feed it came from), and `fetched_at` (B-1: read-only
   adapters always return `fetched_at`).
3. **Synthetic data only**: no real supplier names, no PII, no secrets, no real
   sanctioned-entity identifiers — use clearly synthetic entities.
4. **Coverage**: ≥50 scenarios per dataset, including edge cases (empty
   inventory, single-supplier 100% concentration, zero signals, duplicate
   signals, conflicting signals).
5. **Dual review**: every record is labeled by one curator and reviewed by a
   second; disputes are resolved in the PR description, not silently.
6. **Labels are executable expectations**: `expected` must be precise enough to
   diff against actual graph output (exact routing node, exact decision, exact
   verdict, exact proposed-action set). No fuzzy labels.
7. **Versioning**: datasets are plain files in git; changes go through the same
   Conventional Commit + one-PR-per-phase rules. Never hand-edit labels without
   a linked review comment.
8. **Pinned samples**: `tests/` pins a small sample of each dataset so schema
   drift fails CI loudly.
9. **Regeneration**: `make seed` regenerates the mock backend fixtures;
   `make eval` scores the agent against all four datasets. Gold files themselves
   are curated by hand, never auto-generated from the agent's own output.
