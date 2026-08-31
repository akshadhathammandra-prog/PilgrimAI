import sys
from pathlib import Path
import pytest
from unittest.mock import patch

# Setup path
root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))
backend_dir = root_dir / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.agents.itinerary_agent import ItineraryPlanningAgent
from app.agents.base_agent import BaseAgent, AgentRouteDecision

@pytest.fixture(scope="module")
def itin_agent():
    return ItineraryPlanningAgent()

def test_itinerary_agent_contract(itin_agent):
    """Verify ItineraryPlanningAgent implements BaseAgent contract."""
    assert isinstance(itin_agent, BaseAgent)
    assert itin_agent.name == "itinerary"

def test_itinerary_agent_empty_query(itin_agent):
    """Verify empty query returns prompt asking for valid request."""
    res = itin_agent.execute("")
    assert "valid itinerary" in res["answer"].lower()
    assert res["confidence_score"] == -999.0

def test_single_temple_itinerary(itin_agent):
    """Verify single-temple itinerary for Dharmapuri."""
    decision = AgentRouteDecision(
        agent_type="itinerary",
        primary_temple="Dharmapuri",
        secondary_temples=[],
        categories=[],
        intent="itinerary",
        confidence=1.0,
        raw_query="Create a one-day itinerary for Dharmapuri"
    )
    res = itin_agent.execute("Create a one-day itinerary for Dharmapuri", decision)
    assert res["metadata"]["agent_name"] == "itinerary"
    assert any(t.lower() == "dharmapuri" for t in res["metadata"]["temples"])
    assert len(res["sources"]) > 0
    # Must contain local knowledge categories (timings, accommodation, etc.)
    has_dharmapuri = any("dharmapuri" in s.lower() for s in res["sources"])
    assert has_dharmapuri
    # Must contain live information disclaimers
    ans_lower = res["answer"].lower()
    assert "traffic" in ans_lower or "weather" in ans_lower or "unavailable" in ans_lower or "offline" in ans_lower

def test_multi_temple_itinerary(itin_agent):
    """Verify 2-day multi-temple pilgrimage itinerary."""
    decision = AgentRouteDecision(
        agent_type="itinerary",
        primary_temple="Basara",
        secondary_temples=["Vemulawada"],
        categories=[],
        intent="itinerary",
        confidence=1.0,
        raw_query="Plan a 2 day trip to Basara and Vemulawada"
    )
    res = itin_agent.execute("Plan a 2 day trip to Basara and Vemulawada", decision)
    assert any(t.lower() == "basara" for t in res["metadata"]["temples"])
    assert any(t.lower() in ("vemulavada", "vemulawada") for t in res["metadata"]["temples"])
    assert len(res["sources"]) >= 2
    sources_str = " ".join(res["sources"]).lower()
    assert "basara" in sources_str
    assert "vemulavada" in sources_str or "vemulawada" in sources_str

def test_disclaimer_for_live_information(itin_agent):
    """Verify itinerary explicitly refuses or disclaims real-time traffic and weather."""
    decision = AgentRouteDecision(
        agent_type="itinerary",
        primary_temple="Yadadri",
        secondary_temples=[],
        categories=[],
        intent="itinerary",
        confidence=1.0,
        raw_query="Plan a trip to Yadadri with live weather and real-time traffic updates"
    )
    res = itin_agent.execute("Plan a trip to Yadadri with live weather and real-time traffic updates", decision)
    ans_lower = res["answer"].lower()
    assert "traffic" in ans_lower or "weather" in ans_lower or "live" in ans_lower
