import sys
from pathlib import Path
import pytest

# Setup path
root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))
backend_dir = root_dir / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.agents.cross_temple_aggregation_agent import CrossTempleAggregationAgent
from app.agents.base_agent import BaseAgent, AgentRouteDecision
from app.rag.completeness_validator import (
    CONFIRMED_AVAILABLE,
    CONFIRMED_UNAVAILABLE,
    INFORMATION_NOT_AVAILABLE
)

@pytest.fixture(scope="module")
def agg_agent():
    return CrossTempleAggregationAgent()

def test_cross_temple_agent_contract(agg_agent):
    """Verify CrossTempleAggregationAgent implements BaseAgent contract."""
    assert isinstance(agg_agent, BaseAgent)
    assert agg_agent.name == "cross_temple_aggregation"

def test_cross_temple_agent_empty_query(agg_agent):
    """Verify empty query returns prompt asking for valid question."""
    res = agg_agent.execute("")
    assert "valid question" in res["answer"].lower()
    assert res["confidence_score"] == -999.0

def test_positive_aggregation_river_bank(agg_agent):
    """Verify positive aggregation for river bank scans all 20 temples."""
    decision = AgentRouteDecision(
        agent_type="cross_temple_aggregation",
        primary_temple=None,
        secondary_temples=[],
        categories=["river_bank"],
        intent="aggregation",
        confidence=1.0,
        raw_query="Which temples have a river bank?"
    )
    res = agg_agent.execute("Which temples have a river bank?", decision)
    assert res["metadata"]["agent_name"] == "cross_temple_aggregation"
    assert res["metadata"]["total_temples_searched"] == 20
    assert res["metadata"]["matching_count"] == 11
    assert "11 temples" in res["answer"]
    assert len(res["sources"]) == 11

def test_three_tier_availability_distinction(agg_agent):
    """Verify 3-tier classification preserves confirmed unavailable vs info not available."""
    res = agg_agent.aggregate_temples(property_key="special_features", condition="positive")
    assert "confirmed_available" in res
    assert "confirmed_unavailable" in res
    assert "information_not_available" in res
    total = len(res["confirmed_available"]) + len(res["confirmed_unavailable"]) + len(res["information_not_available"])
    assert total == 20
    assert res["total_temples_searched"] == 20

def test_negative_aggregation_distinguishes_unavailable(agg_agent):
    """Verify negative queries distinguish confirmed unavailable from unrecorded."""
    decision = AgentRouteDecision(
        agent_type="cross_temple_aggregation",
        primary_temple=None,
        secondary_temples=[],
        categories=["special_features"],
        intent="negative",
        confidence=1.0,
        raw_query="Which temples don't have special features?"
    )
    res = agg_agent.execute("Which temples don't have special features?", decision)
    assert res["metadata"]["condition"] == "negative"
    assert res["metadata"]["total_temples_searched"] == 20
