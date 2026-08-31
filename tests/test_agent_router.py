import sys
from pathlib import Path
import pytest

# Ensure backend directory is in sys.path
root_dir = Path(__file__).resolve().parent.parent
backend_dir = root_dir / "backend"
if str(backend_dir) not in sys.path:
    sys.path.insert(0, str(backend_dir))

from app.agents.router import AgentRouter, agent_router

@pytest.fixture
def router():
    return AgentRouter()

def test_router_bhadrachalam_timings(router):
    """Test 1: Single temple factual query routes to temple_info."""
    decision = router.route("What are the timings at Bhadrachalam?")
    assert decision.agent_type == "temple_info"
    assert decision.primary_temple == "Badrachalam"
    assert "timings" in decision.categories

def test_router_dharmapuri_abhishekam_price(router):
    """Test 2: Specific seva inquiry routes to temple_info."""
    decision = router.route("What is the price of Abhishekam in Dharmapuri?")
    assert decision.agent_type == "temple_info"
    assert decision.primary_temple == "Dharmapuri"
    assert "sevas" in decision.categories

def test_router_cross_temple_aggregation_river(router):
    """Test 3: Cross-temple query routes to cross_temple_aggregation."""
    decision = router.route("Which temples have a river bank?")
    assert decision.agent_type == "cross_temple_aggregation"
    assert decision.primary_temple is None
    assert "river_bank" in decision.categories

def test_router_compare_basara_and_vemulavada(router):
    """Test 4: Explicit 2-temple query routes to comparison."""
    decision = router.route("Compare Basara and Vemulavada timings")
    assert decision.agent_type == "comparison"
    assert "Basara" in [decision.primary_temple] + decision.secondary_temples
    assert "Vemulavada" in [decision.primary_temple] + decision.secondary_temples
    assert "timings" in decision.categories

def test_router_plan_trip_itinerary(router):
    """Test 5: Trip / itinerary planning query routes to itinerary."""
    decision = router.route("Plan a 2 day trip to Basara and Dharmapuri")
    assert decision.agent_type == "itinerary"
    assert "Basara" in [decision.primary_temple] + decision.secondary_temples
    assert "Dharmapuri" in [decision.primary_temple] + decision.secondary_temples

def test_router_unsupported_query(router):
    """Test 6: Completely out-of-domain query routes to unsupported."""
    decision = router.route("Tell me about the weather on Mars")
    assert decision.agent_type == "unsupported"
    assert decision.primary_temple is None

def test_router_case_variations(router):
    """Test 7: Routing is case-insensitive."""
    decision = router.route("wHaT aRe ThE TiMiNgS oF bHaDrAcHaLaM?")
    assert decision.agent_type == "temple_info"
    assert decision.primary_temple == "Badrachalam"
    assert "timings" in decision.categories

def test_router_multiple_category_comparison(router):
    """Test 8: Comparison across multiple categories."""
    decision = router.route("Compare accommodation, sevas and timings at Basara and Yadadri")
    assert decision.agent_type == "comparison"
    assert "Basara" in [decision.primary_temple] + decision.secondary_temples
    assert "Yadadri" in [decision.primary_temple] + decision.secondary_temples
    assert len(decision.categories) >= 2

def test_router_empty_and_whitespace_query(router):
    """Test 9: Empty/whitespace query handling."""
    decision = router.route("   ")
    assert decision.agent_type == "unsupported"

def test_router_detect_all_temples(router):
    """Test 10: Multi-temple detection accuracy."""
    temples = router.detect_all_temples("Can I visit Vemulavada, Dharmapuri and Kaleshwaram in one weekend?")
    assert "Vemulavada" in temples
    assert "Dharmapuri" in temples
    assert "Kaleshvaram" in temples
