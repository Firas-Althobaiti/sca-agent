"""``make seed`` target: regenerate the mock backend fixtures.

Per ``sca/eval/gold/README.md`` rule 9, the fixtures under
``sca/clients/fixtures/`` are static, hand-curated files — they are never
auto-generated from agent output — so this target only reports their
location instead of rewriting them. Gold datasets are curated by hand and
are never regenerated at all.
"""

from __future__ import annotations

from sca.logging import get_logger

__all__ = ["main"]

logger = get_logger(__name__)


def main() -> int:
    """Report the static fixture location; nothing to regenerate."""
    logger.info(
        "seed_fixtures: fixtures are static in sca/clients/fixtures/; nothing to regenerate"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
