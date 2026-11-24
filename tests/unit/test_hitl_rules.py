"""Unit: exhaustive branch coverage of ``should_interrupt`` (Phase 3 HITL rules)."""

from __future__ import annotations

from typing import Any

import pytest

from sca.config import Settings
from sca.graphs.subgraphs.plan import ACTION_TYPES
from sca.guardrails.hitl import HITL_ACTION_TYPES, should_interrupt

SETTINGS = Settings()  # default sca_hitl_confidence_floor = 0.75


def _action(action_type: str = "review_report", confidence: float = 0.9) -> dict[str, Any]:
    return {"action_type": action_type, "confidence": confidence}


def test_action_type_vocabulary_mirrors_plan() -> None:
    # HITL_ACTION_TYPES must stay in sync with the plan proposal vocabulary.
    assert HITL_ACTION_TYPES == frozenset(ACTION_TYPES)


@pytest.mark.parametrize("action_type", sorted(HITL_ACTION_TYPES))
def test_side_effecting_action_types_always_interrupt(action_type: str) -> None:
    # action-type trigger fires even with high confidence, ok concentration, low risk
    assert should_interrupt(_action(action_type, confidence=0.99), "low", True, 0.99, SETTINGS)


def test_low_confidence_below_floor_interrupts() -> None:
    assert should_interrupt(_action(), "low", True, 0.74, SETTINGS)


def test_confidence_exactly_at_floor_does_not_interrupt() -> None:
    assert not should_interrupt(_action(), "low", True, 0.75, SETTINGS)


def test_concentration_violation_interrupts() -> None:
    assert should_interrupt(_action(), "low", False, 0.99, SETTINGS)


def test_critical_risk_level_interrupts() -> None:
    assert should_interrupt(_action(), "critical", True, 0.99, SETTINGS)


def test_high_risk_alone_does_not_interrupt() -> None:
    assert not should_interrupt(_action(), "high", True, 0.99, SETTINGS)


def test_clean_proposal_passes_through() -> None:
    assert not should_interrupt(_action(), "medium", True, 0.9, SETTINGS)


def test_custom_confidence_floor_is_respected() -> None:
    strict = Settings(sca_hitl_confidence_floor=0.95)
    assert should_interrupt(_action(), "low", True, 0.9, strict)
    assert not should_interrupt(_action(), "low", True, 0.95, strict)


def test_all_triggers_combined() -> None:
    assert should_interrupt(_action("switch_supplier", 0.1), "critical", False, 0.1, SETTINGS)
